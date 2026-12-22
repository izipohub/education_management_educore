"""The AI assistant (educore.assistant): applicants' and students' questions, staff's draft replies. It suggests;
people decide. Limited per person per hour: each answer costs the university's model time."""

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit

from educore import assistant


def _serves(kind: str):
	if assistant.serves() != kind:
		frappe.throw(_("The assistant is not available to you"), frappe.PermissionError)


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=40, seconds=60 * 60, ip_based=False, user_based=True)
def ask(conversation: str | list) -> dict:
	"""An applicant's or student's question, with the conversation so far: [{role, content}], the question last"""
	_serves("ask")
	try:
		return {"answer": assistant.ask(frappe.session.user, frappe.parse_json(conversation) if isinstance(conversation, str) else conversation)}
	except assistant.AssistantError as e:
		frappe.throw(str(e))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=60, seconds=60 * 60, ip_based=False, user_based=True)
def draft(on_screen: str, wanted: str | None = None) -> dict:
	"""A draft reply for staff, from the text on their screen; they change and send it themselves"""
	_serves("draft")
	try:
		return {"draft": assistant.draft(on_screen, wanted)}
	except assistant.AssistantError as e:
		frappe.throw(str(e))


@frappe.whitelist(methods=["GET"])
def about() -> dict:
	"""What the chat tells the person: whether their own record is used, and who runs the AI service"""
	_serves("ask")
	s = assistant.settings()
	return {"own_record": bool(s.get("include_own_record")), "processor": s.get("processor_name") or None}
