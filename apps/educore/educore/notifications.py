"""Notifications: each person's inbox in the app (the bell), and email where it is needed.

- Every email EduCore sends a person with a login (admissions.notify._deliver) is also a notice in their inbox,
  opening the page the email links to. With no outgoing email account set up, the notice still arrives.
- Email goes where a decision is made about someone, or they must act by a date: decisions on their studies,
  leave, pay and requests; a returned plan or marks sheet; their examination timetable or invigilation; a
  committee meeting they sit on; carried leave about to lapse. Students only when the university emails students
  (Registration Settings).
- What waits for someone in their queues (applications, approvals, marks to moderate, ...) is not one email per
  item: each working morning a single summary, in the inbox and by email, and only when it has changed since the
  last one. The counts are the ones on their home page, so they follow the same campus and faculty scope.
- Each notice has a topic (TOPICS: requests to decide, my leave and pay, my studies, ...). Staff and students
  choose, per topic, whether it also comes by email and as a push notice (educore.push) on the devices where they
  switched push on. Formal notices, decisions about the person and legal deadlines, are always emailed; the inbox
  always gets everything. Applicants have no choices: their emails are all formal.
"""

import hashlib
import html
import re
from urllib.parse import urlparse

import frappe
from frappe import _
from frappe.utils import escape_html, get_fullname, getdate, now_datetime, nowdate, strip_html_tags

DOCTYPE = "EduCore Notification"
WAITING = "Waiting"
PREFERENCES = "Notification Preference"
STAFF, STUDENT = "staff", "student"

#: topic: (label, what it covers, who chooses it)
TOPICS = {
	"waiting": ("Work waiting for you", "The morning summary of what waits in your queues", (STAFF,)),
	"approvals": ("Requests pending your decision", "Leave, purchases, bookings, payroll and other requests waiting for your decision", (STAFF,)),
	"leave_pay": ("My leave, pay and attendance", "Your leave, your details and your check-in days", (STAFF,)),
	"teaching": ("Teaching and examinations", "Assessment plans, marks, invigilation and curriculum", (STAFF,)),
	"studies": ("My studies", "Registration, enquiries, changes to studies, transcripts and fees", (STUDENT,)),
	"results": ("Results and examinations", "Results published and your examination timetable", (STUDENT,)),
	"campus": ("Bookings and maintenance", "Your bookings, and faults you reported or are fixing", (STAFF, STUDENT)),
	"purchasing": ("Purchases and assets", "Your purchase requests and the assets in your custody", (STAFF,)),
	"institution": ("Committees and policies", "Meetings of the committees you sit on, and policies", (STAFF,)),
}
#: a record about the person themself goes under the first topic; to anyone else (who decides it), "approvals"
PERSONAL = {
	"Leave Application": ("leave_pay", "employee"),
	"Leave Allocation": ("leave_pay", "employee"),
	"Staff Detail Change": ("leave_pay", "employee"),
	"Staff Attendance Note": ("leave_pay", "employee"),
	"Employee": ("leave_pay", "name"),
	"Purchase Request": ("purchasing", "requester"),
	"Asset Disposal": ("purchasing", "requested_by"),
	"Facility Booking": ("campus", "booked_by"),
}
FIXED = {
	"Payroll Run": "approvals",
	"Student Applicant": "approvals",
	"Maintenance Request": "campus",
	"Asset": "purchasing",
	"Asset Verification": "purchasing",
	"Curriculum Version": "teaching",
	"Student Group": "teaching",
	"Committee": "institution",
	"Committee Meeting": "institution",
	"Committee Resolution": "institution",
	"Institutional Policy": "institution",
	"Policy Version": "institution",
	"Calendar Event": "institution",
}
#: for a student these are results; for staff, teaching
EXAMS = ("Mark Sheet", "Examination Paper", "Examination Session", "Examination Invigilator")


def _user(recipient: str | None) -> str | None:
	if not recipient:
		return None
	if frappe.db.exists("User", recipient):
		return recipient
	return frappe.db.get_value("User", {"email": recipient})


# --- topics and each person's choices -------------------------------------------------------------------


def is_student(user: str) -> bool:
	return bool(frappe.db.exists("Student", {"user": user}))


def audience(user: str) -> str | None:
	"""Who chooses: staff or a student (applicants, sponsors and guardians do not)"""
	if is_student(user):
		return STUDENT
	if "University Staff" in frappe.get_roles(user):
		return STAFF
	return None


def topic_of(user: str, doctype: str | None, name: str | None = None, kind: str | None = None) -> str | None:
	"""The topic of a notice to this person; None: no topic (always delivered)"""
	if kind == WAITING:
		return "waiting"
	if not doctype:
		return None
	student = is_student(user)
	if doctype in EXAMS:
		return "results" if student else "teaching"
	if student:
		return "campus" if doctype in ("Maintenance Request", "Facility Booking") else "studies"
	if doctype in FIXED:
		return FIXED[doctype]
	if doctype in PERSONAL:
		topic, field = PERSONAL[doctype]
		owner = frappe.db.get_value(doctype, name, field) if name and frappe.db.exists(doctype, name) else None
		if field in ("employee", "name") and owner:
			owner = frappe.db.get_value("Employee", owner, "user_id")
		return topic if owner == user else "approvals"
	if doctype in ("Fee Waiver", "Studies Request", "Course Change", "Program Enrollment", "Service Request", "Transcript Request", "Disciplinary Case"):
		return "approvals"
	return None


def _lines(value: str | None) -> set[str]:
	return {t.strip() for t in (value or "").splitlines() if t.strip()}


def preferences(user: str) -> dict:
	"""{"email_off": set, "push_off": set}: the topics this person turned off"""
	cache = getattr(frappe.local, "educore_notification_prefs", None)
	if cache is None:
		cache = frappe.local.educore_notification_prefs = {}
	if user not in cache:
		row = frappe.db.get_value(PREFERENCES, {"user": user}, ["email_off", "push_off"], as_dict=True) or {}
		cache[user] = {"email_off": _lines(row.get("email_off")), "push_off": _lines(row.get("push_off"))}
	return cache[user]


def wants(user: str, topic: str | None, channel: str) -> bool:
	"""Whether this person wants a notice of this topic by "email" or "push" (no topic, no choice: yes)"""
	if not topic or topic not in TOPICS or not audience(user):
		return True
	return topic not in preferences(user)[f"{channel}_off"]


def save_preferences(user: str, email_off: list[str], push_off: list[str]):
	valid = set(TOPICS)
	doc = frappe.get_doc(PREFERENCES, {"user": user}) if frappe.db.exists(PREFERENCES, {"user": user}) else frappe.new_doc(PREFERENCES)
	doc.user = user
	doc.email_off = "\n".join(sorted(set(email_off) & valid))
	doc.push_off = "\n".join(sorted(set(push_off) & valid))
	doc.save(ignore_permissions=True)
	(getattr(frappe.local, "educore_notification_prefs", None) or {}).pop(user, None)


def topics_for(user: str) -> list[dict]:
	who = audience(user)
	prefs = preferences(user)
	return [
		{"key": k, "label": _(label), "description": _(about), "email": k not in prefs["email_off"], "push": k not in prefs["push_off"]}
		for k, (label, about, audiences) in TOPICS.items()
		if who in audiences
	]


def post(user: str, subject: str, message: str = "", link: str | None = None, record=None, emailed: bool = False, kind: str = "Message"):
	"""A notice in the person's inbox (nothing for an unknown or disabled login)"""
	user = _user(user)
	if not user or user in ("Administrator", "Guest") or not frappe.db.get_value("User", user, "enabled"):
		return None
	doc = frappe.get_doc(
		{
			"doctype": DOCTYPE,
			"user": user,
			"subject": subject[:240],
			"message": message,
			"link": link,
			"reference_doctype": record.doctype if record else None,
			"reference_name": record.name if record else None,
			"emailed": 1 if emailed else 0,
			"kind": kind,
		}
	).insert(ignore_permissions=True)
	frappe.publish_realtime("educore_notification", {"subject": doc.subject}, user=user, after_commit=True)
	if wants(user, topic_of(user, doc.reference_doctype, doc.reference_name, kind), "push"):
		from educore import push

		push.notify(user, doc.subject, message.split("\n")[0] if message else "", link, tag=doc.name)
	return doc


def from_email(recipient: str, subject: str, body: str, record, emailed: bool):
	"""The inbox copy of an email: its paragraphs without the greeting, the link and the signature; it opens the
	page the email's link points to"""
	paragraphs = [p for p in re.findall(r"<p>(.*?)</p>", body or "", flags=re.S)]
	link = None
	text = []
	for p in paragraphs:
		href = re.search(r'href="([^"]+)"', p)
		if href:
			link = link or urlparse(html.unescape(href.group(1))).path or "/"
			continue
		if "<br>" in p:  # the office and university signing
			continue
		plain = html.unescape(strip_html_tags(p)).strip()
		if plain and not plain.startswith(("Dear ", _("Dear {0},").split("{")[0])):
			text.append(plain)
	post(recipient, subject, "\n\n".join(text), link, record, emailed)


def email(user: str, subject: str, paragraphs: list[str], page: str, record, signed: str | None = None, formal: bool = False):
	"""An email to a member of staff (also in their inbox): a greeting, the paragraphs, the link, the signing"""
	from educore.academics.notify import app_url
	from educore.admissions.notify import _deliver, university

	user = _user(user)
	if not user or not frappe.db.get_value("User", user, "enabled"):
		return
	first = frappe.db.get_value("User", user, "first_name") or get_fullname(user)
	body = f"<p>{escape_html(_('Dear {0},').format(first))}</p>"
	body += "".join(f"<p>{escape_html(p)}</p>" for p in paragraphs)
	body += f'<p><a href="{app_url(page)}">{_("Open EduCore")}</a></p>'
	body += f"<p>{escape_html(signed or _('EduCore'))}<br>{escape_html(university())}</p>"
	_deliver(user, subject, body, record, formal=formal)


# --- the inbox --------------------------------------------------------------------------------------------


#: the inbox's views: everything, what is not yet read, what waits on the person
INBOX_VIEWS = {"all": {}, "unread": {"read": 0}, "waiting": {"kind": "Waiting"}}


def inbox(user: str | None = None, limit: int = 30, start: int = 0, view: str = "all") -> dict:
	"""The newest notices first, a page at a time (the bell shows the first page; the Notifications page the rest)"""
	user = user or frappe.session.user
	if view not in INBOX_VIEWS:
		frappe.throw(_("Unknown view {0}").format(view))
	rows = frappe.get_all(
		DOCTYPE,
		filters={"user": user, **INBOX_VIEWS[view]},
		fields=["name", "subject", "message", "link", "read", "creation", "kind"],
		order_by="creation desc",
		limit_start=start,
		limit=limit,
	)
	return {
		"rows": [{**r, "creation": str(r.creation), "read": bool(r.read)} for r in rows],
		"unread": frappe.db.count(DOCTYPE, {"user": user, "read": 0}),
		"waiting": frappe.db.count(DOCTYPE, {"user": user, "read": 0, "kind": "Waiting"}),
	}


def mark_read(name: str | None = None, user: str | None = None):
	user = user or frappe.session.user
	filters = {"user": user, "read": 0}
	if name:
		filters["name"] = name
	for n in frappe.get_all(DOCTYPE, filters=filters, pluck="name"):
		frappe.db.set_value(DOCTYPE, n, {"read": 1, "read_on": now_datetime()}, update_modified=False)


# --- the morning summary of what waits ----------------------------------------------------------------------


#: staff in one background job; each person's summary is committed on its own
BATCH = 50


def working_day(day=None) -> bool:
	"""A working day for the university: not a day off on the staff holiday list (its working week and holidays)"""
	from educore.institution import working_time

	day = getdate(day or nowdate())
	return day not in working_time.off_days(day, day)


def morning_summary():
	"""Each morning: on the university's working days, what waits for each member of staff, as on their home page, in
	batches so that one slow or failed batch does not lose the rest"""
	if not working_day():
		return
	staff = sorted(set(frappe.get_all("Has Role", filters={"role": "University Staff", "parenttype": "User"}, pluck="parent")))
	for i in range(0, len(staff), BATCH):
		frappe.enqueue("educore.notifications._summaries", queue="long", timeout=900, users=staff[i : i + BATCH])


def _summaries(users: list[str] | None = None):
	if users is None:
		users = frappe.get_all("Has Role", filters={"role": "University Staff", "parenttype": "User"}, pluck="parent", distinct=True)
	for user in users:
		if frappe.db.get_value("User", user, "enabled"):
			try:
				summarise(user)
				frappe.db.commit()  # each person's summary kept, whatever happens to the next
			except Exception:
				frappe.db.rollback()
				frappe.log_error(title=f"EduCore morning summary: {user}")
	frappe.set_user("Administrator")


def summarise(user: str) -> dict | None:
	"""The summary for one person; nothing when nothing waits or nothing changed since the last one"""
	from educore.api.v1.dashboard import _work

	frappe.set_user(user)
	try:
		items = _work()
	finally:
		frappe.set_user("Administrator")
	key = f"educore_summary:{user}"
	signature = hashlib.sha1(repr([(i["label"], i["count"]) for i in items]).encode()).hexdigest()
	if not items:
		frappe.cache.delete_value(key)
		return None
	if frappe.cache.get_value(key) == signature:
		return None
	# forgotten if the summary is rolled back: a summary lost to an error is sent again next time
	frappe.cache.set_value(key, signature)
	frappe.db.after_rollback.add(lambda: frappe.cache.delete_value(key))
	lines = [f"{i['label']}: {i['count']}" for i in items]
	subject = _("Waiting for you in EduCore: {0}").format(sum(i["count"] for i in items))
	# the previous unread summary is replaced, not piled up
	for old in frappe.get_all(DOCTYPE, filters={"user": user, "kind": WAITING, "read": 0}, pluck="name"):
		frappe.db.set_value(DOCTYPE, old, {"read": 1, "read_on": now_datetime()}, update_modified=False)
	from educore.admissions.notify import can_send

	by_email = can_send() and wants(user, "waiting", "email")
	doc = post(user, subject, "\n".join(lines), "/", None, emailed=by_email, kind=WAITING)
	if by_email and doc:
		from educore.academics.notify import app_url
		from educore.admissions.notify import university

		first = frappe.db.get_value("User", user, "first_name") or get_fullname(user)
		body = f"<p>{escape_html(_('Dear {0},').format(first))}</p><p>{escape_html(_('This is what waits for you this morning:'))}</p>"
		body += "<ul>" + "".join(f"<li>{escape_html(line)}</li>" for line in lines) + "</ul>"
		body += f'<p><a href="{app_url("")}">{_("Open EduCore")}</a></p><p>EduCore<br>{escape_html(university())}</p>'
		frappe.sendmail(recipients=[user], subject=subject, message=body, reference_doctype=DOCTYPE, reference_name=doc.name)
	return {"subject": subject, "lines": lines}


def class_lecturers(group: str) -> list[str]:
	"""The logins of the lecturers of a class"""
	from educore.academics.lecturers import user_of

	instructors = frappe.get_all("Student Group Instructor", filters={"parent": group, "parenttype": "Student Group"}, pluck="instructor")
	return sorted({u for u in (user_of(i) for i in instructors) if u})


def to_lecturers(group: str, subject: str, paragraphs: list[str], record, by_email: bool = True, page: str = "marks"):
	"""To the lecturers of a class (not the person acting): by email, or only in their inbox. page: the class's
	"marks" or "gradebook" in My modules"""
	page = f"my-modules/{group}/{page}"
	for user in class_lecturers(group):
		if user == frappe.session.user:
			continue
		if by_email:
			email(user, subject, paragraphs, page, record)
		else:
			post(user, subject, "\n\n".join(paragraphs), f"/{page}", record)
