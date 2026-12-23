"""Signed events between EduCore and the systems connected to it: KodeBook, a learning platform, a finance system.

Out: what happens in EduCore (a student admitted, enrolled, leaving; results published) is written once per connected
system that wants it (an Integration Event) and sent after the change is saved, as JSON:

    {"event": "student.created", "version": "1", "event_id": "...", "occurred_at": "2026-12-22T20:30:00+00:00", "data": {...}}

with the headers X-EduCore-Event, X-EduCore-Event-Id and X-EduCore-Signature: "t=<unix time>,v1=<hex HMAC-SHA256 of
'<t>.<body>' with the endpoint's signing secret>". A system that does not answer 2xx gets it again after growing waits
(RETRY_MINUTES); after the last try it stays Failed, listed for ICT to send again. The event_id lets the other side drop
a repeat.

In: a connected system that sends marks signs in with its own API key (api_user) and signs the body the same way.
An "assessment.completed" event becomes an External Result once, whatever the number of repeats; the lecturer brings
it into the gradebook for an assessment linked to that activity, where it is checked and moderated like any score
(AGENT.md 6.4: only approved results enter the record). See docs/integrations/events.md.
"""

import hashlib
import hmac
import json
import time

import frappe
from frappe import _
from frappe.utils import add_to_date, get_datetime, now_datetime

VERSION = "1"
#: the events EduCore sends, with what each says
EVENTS = {
	"student.created": "A student record was made (admission)",
	"student.left": "A student's studies ended: the last day attending is set",
	"enrolment.created": "A student was enrolled on a programme for a year",
	"enrolment.cancelled": "A programme enrolment was cancelled",
	"course_enrolment.created": "A student was enrolled on a course (module)",
	"course_enrolment.deleted": "A student's course enrolment was removed",
	"results.published": "A class's results were published to the students",
}
#: the events EduCore takes in
INBOUND = ("assessment.completed",)
#: minutes before each try after the first; then the event stays Failed
RETRY_MINUTES = (1, 5, 30, 120, 720)
TIMEOUT = 15
#: a signature older than this is refused, so a captured request cannot be sent again later
TOLERANCE_SECONDS = 300


# --- signing ------------------------------------------------------------------------------------------


def sign(secret: str, body: str, at: int | None = None) -> str:
	at = int(at if at is not None else time.time())
	digest = hmac.new(secret.encode(), f"{at}.{body}".encode(), hashlib.sha256).hexdigest()
	return f"t={at},v1={digest}"


def verify(secret: str, body: str, header: str | None, now: int | None = None) -> bool:
	parts = dict(p.split("=", 1) for p in (header or "").split(",") if "=" in p)
	try:
		at = int(parts.get("t", ""))
	except ValueError:
		return False
	if abs(int(now if now is not None else time.time()) - at) > TOLERANCE_SECONDS:
		return False
	expected = sign(secret, body, at).split("v1=", 1)[1]
	return hmac.compare_digest(expected, parts.get("v1", ""))


# --- out ----------------------------------------------------------------------------------------------


def wants(endpoint: dict, event: str) -> bool:
	listed = [e.strip() for e in (endpoint.get("events") or "").splitlines() if e.strip()]
	return not listed or event in listed


def emit(event: str, data: dict) -> list[str]:
	"""The event written for each connected system that wants it, and sent once the change is saved"""
	if event not in EVENTS:
		raise ValueError(f"Unknown event {event}")
	endpoints = [
		e for e in frappe.get_all("Integration Endpoint", filters={"enabled": 1}, fields=["name", "events", "url"]) if e.url and wants(e, event)
	]
	if not endpoints:
		return []
	event_id = frappe.generate_hash(length=20)
	occurred = now_datetime()
	payload = json.dumps(
		{"event": event, "version": VERSION, "event_id": event_id, "occurred_at": get_datetime(occurred).astimezone().isoformat(), "data": data},
		default=str,
		separators=(",", ":"),
	)
	names = []
	for e in endpoints:
		doc = frappe.get_doc(
			{
				"doctype": "Integration Event",
				"event_id": event_id,
				"endpoint": e.name,
				"event": event,
				"version": VERSION,
				"occurred_at": occurred,
				"payload": payload,
				"status": "Pending",
				"next_try_on": occurred,
			}
		).insert(ignore_permissions=True)
		names.append(doc.name)
	if not frappe.flags.in_test:
		frappe.enqueue("educore.learning.events.deliver_many", names=names, enqueue_after_commit=True, queue="short")
	return names


def deliver_many(names: list[str]):
	for name in names:
		deliver(name)


def deliver(name: str) -> bool:
	"""One try at sending the event; on failure the next try is set, or it stays Failed after the last"""
	import requests

	ev = frappe.get_doc("Integration Event", name)
	if ev.status == "Sent":
		return True
	endpoint = frappe.get_doc("Integration Endpoint", ev.endpoint)
	secret = endpoint.get_password("secret", raise_exception=False) or ""
	ok, code, error = False, None, None
	if not endpoint.enabled or not endpoint.url:
		error = _("The connection is off")
	else:
		try:
			r = requests.post(
				endpoint.url,
				data=ev.payload.encode(),
				headers={
					"Content-Type": "application/json",
					"User-Agent": "EduCore-Events/1",
					"X-EduCore-Event": ev.event,
					"X-EduCore-Event-Id": ev.event_id,
					"X-EduCore-Signature": sign(secret, ev.payload),
				},
				timeout=TIMEOUT,
				allow_redirects=False,
			)
			code = r.status_code
			ok = 200 <= r.status_code < 300
			if not ok:
				error = _("Answered {0}").format(r.status_code)
		except requests.RequestException as e:
			error = str(e)[:500]
	_record(ev, endpoint, ok, code, error)
	return ok


def _record(ev, endpoint, ok: bool, code, error):
	attempts = (ev.attempts or 0) + 1
	values = {"attempts": attempts, "response_code": code, "last_error": None if ok else error}
	if ok:
		values.update(status="Sent", sent_on=now_datetime(), next_try_on=None)
	elif attempts > len(RETRY_MINUTES):
		values.update(status="Failed", next_try_on=None)
	else:
		values.update(status="Pending", next_try_on=add_to_date(now_datetime(), minutes=RETRY_MINUTES[attempts - 1]))
	frappe.db.set_value("Integration Event", ev.name, values)
	frappe.db.set_value(
		"Integration Endpoint", endpoint.name, {"last_sent_on": now_datetime()} if ok else {"last_error": error}, update_modified=False
	)
	if ok and endpoint.last_error:
		frappe.db.set_value("Integration Endpoint", endpoint.name, "last_error", None, update_modified=False)


def retry_due():
	"""Every few minutes: the events whose next try has come (scheduler)"""
	for name in frappe.get_all(
		"Integration Event", filters={"status": "Pending", "next_try_on": ["<=", now_datetime()]}, pluck="name", order_by="next_try_on asc", limit=200
	):
		deliver(name)
		frappe.db.commit()


def clear_old(days: int = 90):
	"""Once a day: events received long ago are cleared, so the log stays small (failed ones stay for ICT)"""
	frappe.db.delete("Integration Event", {"status": "Sent", "sent_on": ["<", add_to_date(now_datetime(), days=-days)]})


def send_again(name: str):
	"""A failed event tried again from the start (ICT)"""
	frappe.db.set_value("Integration Event", name, {"status": "Pending", "attempts": 0, "next_try_on": now_datetime(), "last_error": None})
	return deliver(name)


# --- what EduCore sends (doc events) ------------------------------------------------------------------


def _quietly(event: str, data: dict):
	"""An event never stops the change that causes it: a fault is logged for ICT"""
	try:
		emit(event, data)
	except Exception:
		frappe.log_error(title=f"EduCore event {event}")


def on_student_insert(doc, method=None):
	_quietly("student.created", _student(doc))


def on_student_update(doc, method=None):
	if doc.get("educore_left_on") and doc.has_value_changed("educore_left_on"):
		_quietly("student.left", {**_student(doc), "left_on": doc.educore_left_on})


def _student(doc) -> dict:
	return {
		"student": doc.name,
		"first_name": doc.first_name,
		"last_name": doc.last_name,
		"full_name": doc.student_name,
		"email": doc.student_email_id,
		"user": doc.get("user"),
	}


def on_enrolment_submit(doc, method=None):
	_quietly("enrolment.created", _enrolment(doc))


def on_enrolment_cancel(doc, method=None):
	_quietly("enrolment.cancelled", _enrolment(doc))


def _enrolment(doc) -> dict:
	return {
		"enrolment": doc.name,
		"student": doc.student,
		"program": doc.program,
		"academic_year": doc.academic_year,
		"offering": doc.get("educore_programme_offering"),
		"enrolled_on": doc.enrollment_date,
	}


def on_course_enrolment_insert(doc, method=None):
	_quietly("course_enrolment.created", _course_enrolment(doc))


def on_course_enrolment_trash(doc, method=None):
	_quietly("course_enrolment.deleted", _course_enrolment(doc))


def _course_enrolment(doc) -> dict:
	return {"course_enrolment": doc.name, "student": doc.student, "course": doc.course, "enrolment": doc.program_enrollment}


def on_mark_sheet_update(doc, method=None):
	first = doc.status == "Published" and doc.has_value_changed("status")
	supp = doc.get("supp_status") == "Published" and doc.has_value_changed("supp_status")
	if not (first or supp):
		return
	_quietly(
		"results.published",
		{
			"mark_sheet": doc.name,
			"class": doc.student_group,
			"course": doc.course,
			"academic_year": doc.academic_year,
			"sitting": "supplementary" if supp and not first else "first",
			"results": [
				{"student": e.student, "final_mark": e.final_mark, "grade": e.grade, "result": e.result}
				for e in doc.entries
				if not e.get("withdrawn")
			],
		},
	)


# --- in -----------------------------------------------------------------------------------------------


def endpoint_of_user(user: str) -> dict | None:
	return frappe.db.get_value("Integration Endpoint", {"api_user": user, "enabled": 1}, ["name", "receives"], as_dict=True)


def receive(body: str, signature: str | None, user: str) -> dict:
	"""An event from a connected system, signed with its secret; a repeat of an event already taken is acknowledged"""
	endpoint = endpoint_of_user(user)
	if not endpoint:
		frappe.throw(_("This account is not a connected system"), frappe.PermissionError)
	secret = frappe.get_doc("Integration Endpoint", endpoint.name).get_password("secret", raise_exception=False) or ""
	if not secret or not verify(secret, body, signature):
		frappe.throw(_("The signature does not match"), frappe.AuthenticationError)
	try:
		event = json.loads(body)
	except ValueError:
		frappe.throw(_("The body is not JSON"))
	name, event_id, data = event.get("event"), event.get("event_id"), event.get("data") or {}
	if name not in INBOUND:
		frappe.throw(_("EduCore does not take {0} events").format(name))
	if not event_id:
		frappe.throw(_("Each event needs an event_id"))
	if not endpoint.receives:
		frappe.throw(_("This connected system is not set to send marks"), frappe.PermissionError)
	if frappe.db.exists("External Result", {"event_id": event_id}):
		return {"ok": True, "duplicate": True}
	return {"ok": True, "result": _take_result(endpoint.name, event_id, data)}


def _take_result(endpoint: str, event_id: str, data: dict) -> str:
	student, course, activity = data.get("student_id"), data.get("course_id"), data.get("assessment_id")
	try:
		score, maximum = float(data.get("score")), float(data.get("maximum_score"))
	except (TypeError, ValueError):
		frappe.throw(_("score and maximum_score are numbers"))
	if not (student and course and activity):
		frappe.throw(_("student_id, course_id and assessment_id are needed"))
	if not frappe.db.exists("Student", student):
		frappe.throw(_("No student {0}").format(student))
	if not frappe.db.exists("Course", course):
		frappe.throw(_("No course {0}").format(course))
	if maximum <= 0 or score < 0 or score > maximum:
		frappe.throw(_("The score is between 0 and maximum_score"))
	completed = data.get("completed_at") or data.get("occurred_at")
	return (
		frappe.get_doc(
			{
				"doctype": "External Result",
				"event_id": event_id,
				"endpoint": endpoint,
				"student": student,
				"course": course,
				"activity": str(activity)[:140],
				"activity_title": (data.get("assessment_title") or "")[:140] or None,
				"attempt": str(data.get("attempt_id") or "")[:140] or None,
				"score": score,
				"maximum_score": maximum,
				"completed_on": get_datetime(completed).replace(tzinfo=None) if completed else None,
				"received_on": now_datetime(),
			}
		)
		.insert(ignore_permissions=True)
		.name
	)


def scores_for(group: str, activity: str, out_of: float) -> dict:
	"""The class's latest marks for an activity in a connected system, scaled to what the assessment is marked out of"""
	course = frappe.db.get_value("Student Group", group, "course")
	students = set(frappe.get_all("Student Group Student", filters={"parent": group, "active": 1}, pluck="student"))
	scores: dict[str, float] = {}
	for r in frappe.get_all(
		"External Result",
		filters={"course": course, "activity": activity, "student": ["in", list(students) or [""]]},
		fields=["student", "score", "maximum_score"],
		order_by="completed_on asc, received_on asc",
	):
		scores[r.student] = round(r.score / r.maximum_score * float(out_of), 1)
	return {"scores": scores, "not_graded": len(students - set(scores))}
