"""KodeBook: marks from coding and IT practicals, taken from KodeBook's own integration API (KodeBook docs/integration-api.md).

KodeBook gives a student's final percentage in a course, split by category (Practical, Test, Assignment, Quiz,
Exam, Project), and only once the lecturer has released the results, the same marks students see. EduCore keeps
each as an External Result: activity "final" or the category's name, out of 100, for the course whose code is the
KodeBook course's code and the student whose number is the KodeBook student number. The lecturer links a gradebook
assessment to one of them (educore.learning.events.scores_for) and brings the marks in to check and save; KodeBook's
marks are evidence and become results only through the gradebook's moderation and approval (AGENT.md 6.2, 6.4).

When results are released KodeBook tells EduCore (its "results.released" webhook, signed with the webhook's secret)
and EduCore fetches that course's grades; once a day every grade is fetched again, in case a webhook was missed.
A later release updates the marks already taken.
"""

import hashlib
import hmac
import json

import frappe
from frappe import _
from frappe.utils import now_datetime

KIND = "KodeBook"
PAGE_SIZE = 200
MAX_PAGES = 200
TIMEOUT = 30
FINAL = "final"


def verify(secret: str, body: str, header: str | None) -> bool:
	"""X-KodeBook-Signature: sha256=<hex HMAC-SHA256 of the raw body>"""
	expected = "sha256=" + hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest()
	return bool(header) and hmac.compare_digest(expected, header.strip().lower())


def _endpoint(name: str):
	doc = frappe.get_doc("Integration Endpoint", name)
	if doc.kind != KIND:
		frappe.throw(_("{0} is not a KodeBook connection").format(name))
	return doc


def webhook(name: str, body: str, signature: str | None) -> dict:
	"""KodeBook's webhook: "results.released" fetches the course's grades; "ping" is its Send test"""
	doc = frappe.db.get_value("Integration Endpoint", {"name": name, "kind": KIND, "enabled": 1}, "name")
	secret = frappe.get_doc("Integration Endpoint", doc).get_password("webhook_secret", raise_exception=False) if doc else None
	if not secret or not verify(secret, body, signature):
		frappe.throw(_("The signature does not match"), frappe.AuthenticationError)
	try:
		event = json.loads(body)
	except ValueError:
		frappe.throw(_("The body is not JSON"))
	if event.get("event") == "results.released" and event.get("courseId"):
		frappe.enqueue("educore.learning.kodebook.fetch", name=doc, course_id=str(event["courseId"]), queue="short", enqueue_after_commit=True)
	return {"ok": True}


def _get(doc, path: str, params: dict) -> dict:
	import requests

	key = doc.get_password("kodebook_key", raise_exception=False)
	if not (doc.kodebook_url and key):
		frappe.throw(_("Give KodeBook's address and an API key with the grades:read scope"))
	r = requests.get(
		doc.kodebook_url.rstrip("/") + path, params=params, headers={"Authorization": f"Bearer {key}", "User-Agent": "EduCore/1"}, timeout=TIMEOUT
	)
	if r.status_code in (401, 403):
		frappe.throw(_("KodeBook refused the API key ({0}): it needs the grades:read scope").format(r.status_code))
	r.raise_for_status()
	return r.json()


def fetch(name: str, course_id: str | None = None) -> dict:
	"""KodeBook's released grades (one course, or all) kept as External Results; returns how many were new or changed"""
	doc = _endpoint(name)
	taken = changed = skipped = 0
	courses, students = {}, {}
	for page in range(1, MAX_PAGES + 1):
		params = {"page": page, "pageSize": PAGE_SIZE, **({"courseId": course_id} if course_id else {})}
		got = _get(doc, "/api/v1/grades", params)
		rows = got.get("data") or []
		for g in rows:
			outcome = _keep(doc.name, g, courses, students)
			taken += outcome == "new"
			changed += outcome == "changed"
			skipped += outcome == "skipped"
		if not rows or page * PAGE_SIZE >= (got.get("total") or 0):
			break
	frappe.db.set_value("Integration Endpoint", doc.name, {"last_sent_on": now_datetime(), "last_error": None}, update_modified=False)
	return {"new": taken, "changed": changed, "skipped": skipped}


def _keep(endpoint: str, g: dict, courses: dict, students: dict) -> str:
	code, number = g.get("courseCode"), g.get("studentNumber")
	if code not in courses:
		courses[code] = code if code and frappe.db.exists("Course", code) else None
	if number not in students:
		students[number] = bool(number and frappe.db.exists("Student", number))
	if not courses[code] or not students[number]:
		return "skipped"
	marks = {FINAL: g.get("final")} | {str(c.get("category")): c.get("percent") for c in g.get("categories") or []}
	outcome = "same"
	for activity, percent in marks.items():
		if percent is None:
			continue
		event_id = f"kodebook:{g.get('courseId')}:{g.get('studentId')}:{activity}"
		existing = frappe.db.get_value("External Result", {"event_id": event_id}, ["name", "score"], as_dict=True)
		if existing:
			if float(existing.score) != float(percent):
				frappe.db.set_value("External Result", existing.name, {"score": float(percent), "received_on": now_datetime()})
				outcome = "changed" if outcome != "new" else outcome
			continue
		frappe.get_doc(
			{
				"doctype": "External Result",
				"event_id": event_id,
				"endpoint": endpoint,
				"student": number,
				"course": code,
				"activity": activity,
				"activity_title": _("{0} in KodeBook ({1})").format(_("Final mark") if activity == FINAL else activity, g.get("termName") or code),
				"score": float(percent),
				"maximum_score": 100,
				"received_on": now_datetime(),
			}
		).insert(ignore_permissions=True)
		outcome = "new"
	return outcome


def fetch_all():
	"""Once a day: every KodeBook connection's released grades, in case a webhook was missed (scheduler)"""
	for name in frappe.get_all("Integration Endpoint", filters={"kind": KIND, "enabled": 1, "receives": 1}, pluck="name"):
		try:
			fetch(name)
			frappe.db.commit()
		except Exception as e:
			frappe.db.rollback()
			frappe.db.set_value("Integration Endpoint", name, "last_error", str(e)[:500], update_modified=False)
			frappe.db.commit()
