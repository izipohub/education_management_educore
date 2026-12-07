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
"""

import hashlib
import html
import re
from urllib.parse import urlparse

import frappe
from frappe import _
from frappe.utils import escape_html, get_fullname, now_datetime, strip_html_tags

DOCTYPE = "EduCore Notification"
WAITING = "Waiting"


def _user(recipient: str | None) -> str | None:
	if not recipient:
		return None
	if frappe.db.exists("User", recipient):
		return recipient
	return frappe.db.get_value("User", {"email": recipient})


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


def email(user: str, subject: str, paragraphs: list[str], page: str, record, signed: str | None = None):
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
	_deliver(user, subject, body, record)


# --- the inbox --------------------------------------------------------------------------------------------


def inbox(user: str | None = None, limit: int = 30) -> dict:
	user = user or frappe.session.user
	rows = frappe.get_all(
		DOCTYPE,
		filters={"user": user},
		fields=["name", "subject", "message", "link", "read", "creation", "kind"],
		order_by="creation desc",
		limit=limit,
	)
	return {
		"rows": [{**r, "creation": str(r.creation), "read": bool(r.read)} for r in rows],
		"unread": frappe.db.count(DOCTYPE, {"user": user, "read": 0}),
	}


def mark_read(name: str | None = None, user: str | None = None):
	user = user or frappe.session.user
	filters = {"user": user, "read": 0}
	if name:
		filters["name"] = name
	for n in frappe.get_all(DOCTYPE, filters=filters, pluck="name"):
		frappe.db.set_value(DOCTYPE, n, {"read": 1, "read_on": now_datetime()}, update_modified=False)


# --- the morning summary of what waits ----------------------------------------------------------------------


def morning_summary():
	"""Working mornings: what waits for each member of staff, as on their home page (a long job)"""
	frappe.enqueue("educore.notifications._summaries", queue="long", timeout=1800)


def _summaries():
	staff = frappe.get_all("Has Role", filters={"role": "University Staff", "parenttype": "User"}, pluck="parent", distinct=True)
	for user in staff:
		if frappe.db.get_value("User", user, "enabled"):
			try:
				summarise(user)
			except Exception:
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
	frappe.cache.set_value(key, signature)
	lines = [f"{i['label']}: {i['count']}" for i in items]
	subject = _("Waiting for you in EduCore: {0}").format(sum(i["count"] for i in items))
	# the previous unread summary is replaced, not piled up
	for old in frappe.get_all(DOCTYPE, filters={"user": user, "kind": WAITING, "read": 0}, pluck="name"):
		frappe.db.set_value(DOCTYPE, old, {"read": 1, "read_on": now_datetime()}, update_modified=False)
	from educore.admissions.notify import can_send

	doc = post(user, subject, "\n".join(lines), "/", None, emailed=can_send(), kind=WAITING)
	if can_send() and doc:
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
