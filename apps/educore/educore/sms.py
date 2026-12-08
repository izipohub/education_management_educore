"""Formal notices also by SMS, through Twilio.

Only formal notices (decisions about the person and legal deadlines: offers, results, leave decisions, discipline,
carried leave about to lapse, unpaid leave), as the university chose; nobody opts in or out, the university switches
texts on or off (Text Message Settings, on Integrations). A text says only what the notice is about and where to read
it in EduCore: it may be read by anyone holding the phone.

The number: the student's or applicant's mobile, the staff member's cell number (HR), else their login's mobile.
Numbers written locally (081 123 4567) get the university's country code. A text that fails is logged, never retried
by hand: the email and the inbox notice have gone anyway.
"""

import re

import frappe
import requests
from frappe import _

SETTINGS = "Text Message Settings"
TWILIO = "https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json"
E164 = re.compile(r"^\+[1-9]\d{7,14}$")
#: two SMS segments at most
LONGEST = 300


def settings():
	return frappe.get_cached_doc(SETTINGS)


def enabled() -> bool:
	s = settings()
	return bool(s.enabled and s.account_sid and s.sender and s.get_password("auth_token", raise_exception=False))


def normalise(number: str | None, country: str | None = None) -> str | None:
	"""+264811234567 from "081 123 4567", "00264 81 123 4567" or "+264-81-123-4567"; None if it is not a number"""
	if not number:
		return None
	digits = re.sub(r"[^\d+]", "", number)
	if digits.startswith("00"):
		digits = "+" + digits[2:]
	elif digits.startswith("0"):
		digits = f"+{(country or settings().country_code or '264').lstrip('+')}{digits[1:]}"
	elif not digits.startswith("+"):
		digits = "+" + digits
	return digits if E164.match(digits) else None


def number_for(recipient: str) -> str | None:
	"""The mobile number EduCore holds for this login or email address"""
	from educore.notifications import _user

	user = _user(recipient)
	email = frappe.db.get_value("User", user, "email") if user else recipient
	found = (
		(user and frappe.db.get_value("Student", {"user": user}, "student_mobile_number"))
		or frappe.db.get_value("Student", {"student_email_id": email}, "student_mobile_number")
		or (user and frappe.db.get_value("Student Applicant", {"educore_applicant_user": user}, "student_mobile_number"))
		or frappe.db.get_value("Student Applicant", {"student_email_id": email}, "student_mobile_number")
		or (user and frappe.db.get_value("Employee", {"user_id": user, "status": "Active"}, "cell_number"))
		or (user and frappe.db.get_value("User", user, "mobile_no"))
	)
	return normalise(found)


def text_for(subject: str, link: str | None) -> str:
	from educore.academics.notify import app_url
	from educore.admissions.notify import university

	where = app_url(link.lstrip("/")) if link else app_url("")
	text = _("{0}: {1}. Read it in EduCore: {2}").format(university(), subject, where)
	return text if len(text) <= LONGEST else text[: LONGEST - 1] + "…"


def formal(recipient: str, subject: str, link: str | None = None):
	"""A formal notice's text to the person's mobile, once the request commits (nothing without texts on or a number)"""
	if not enabled():
		return
	to = number_for(recipient)
	if not to:
		return
	frappe.enqueue("educore.sms.send", to=to, body=text_for(subject, link), queue="short", enqueue_after_commit=True)


def send(to: str, body: str, raise_errors: bool = False) -> str | None:
	"""One text through Twilio: its message SID, or None when Twilio refused it (logged)"""
	s = settings()
	data = {"To": to, "Body": body}
	data["MessagingServiceSid" if (s.sender or "").startswith("MG") else "From"] = s.sender
	try:
		response = requests.post(
			TWILIO.format(sid=s.account_sid),
			data=data,
			auth=(s.account_sid, s.get_password("auth_token", raise_exception=False) or ""),
			timeout=20,
		)
		reply = response.json() if response.content else {}
	except (requests.RequestException, ValueError) as e:
		if raise_errors:
			raise
		frappe.log_error(title="EduCore SMS", message=f"to {to[:-4]}****: {type(e).__name__}")
		return None
	if response.status_code >= 400:
		message = f"Twilio {reply.get('code')}: {reply.get('message')}"
		if raise_errors:
			frappe.throw(message)
		frappe.log_error(title="EduCore SMS", message=f"to {to[:-4]}****: {message}")
		return None
	return reply.get("sid")
