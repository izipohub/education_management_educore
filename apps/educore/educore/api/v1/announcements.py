"""Announcements to groups of students within the sender's reach (educore.institution.announcements): what the
student has received, and what a sender wrote with how many have read it"""

import frappe

from educore.institution import announcements as a


@frappe.whitelist(methods=["GET"])
def overview() -> dict:
	sender = a.can_send()
	return {
		"received": a.for_student(),
		"can_send": sender,
		"sent": a.sent() if sender or "Internal Auditor" in frappe.get_roles() else [],
		"options": a.options() if sender else None,
	}


@frappe.whitelist(methods=["POST"])
def save(data: dict | str, name: str | None = None) -> dict:
	data = frappe.parse_json(data) if isinstance(data, str) else data
	return a.describe(a.save_draft(data, name), counts=True)


@frappe.whitelist(methods=["POST"])
def publish(name: str) -> dict:
	return a.describe(a.publish(name), counts=True)


@frappe.whitelist(methods=["POST"])
def withdraw(name: str) -> dict:
	return a.describe(a.withdraw(name), counts=True)


@frappe.whitelist(methods=["POST"])
def discard(name: str) -> dict:
	a.discard(name)
	return {"ok": True}
