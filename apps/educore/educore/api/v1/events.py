"""Events from connected systems (educore.learning.events): KodeBook or a learning platform sends marks here.

The system signs in with its own API key (Authorization: token <key>:<secret>, issued by ICT on the Integrations
screen) and signs the body with its signing secret (X-EduCore-Signature). docs/integrations/events.md has the contract.
"""

import frappe
from frappe import _

from educore.learning import events


@frappe.whitelist(methods=["POST"])
def receive() -> dict:
	body = frappe.request.get_data(as_text=True) if frappe.request else ""
	signature = frappe.get_request_header("X-EduCore-Signature")
	return events.receive(body, signature, frappe.session.user)


@frappe.whitelist(methods=["GET"])
def catalogue() -> dict:
	"""The events EduCore sends and takes in, for the other system's developers"""
	if not events.endpoint_of_user(frappe.session.user) and "System Manager" not in frappe.get_roles():
		frappe.throw(_("Only connected systems and ICT see this"), frappe.PermissionError)
	return {"version": events.VERSION, "sends": events.EVENTS, "takes": list(events.INBOUND)}


@frappe.whitelist(allow_guest=True, methods=["POST"])
def kodebook(system: str) -> dict:
	"""KodeBook's webhook (results released): checked against the webhook's signing secret before anything is done
	(educore.learning.kodebook)"""
	from educore.learning import kodebook as kb

	body = frappe.request.get_data(as_text=True) if frappe.request else ""
	return kb.webhook(system, body, frappe.get_request_header("X-KodeBook-Signature"))
