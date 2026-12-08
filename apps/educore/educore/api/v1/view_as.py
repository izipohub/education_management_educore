"""View as, for ICT (educore.access.view_as): see EduCore as one person sees it, read-only, the person told"""

import frappe

from educore.access import view_as


@frappe.whitelist(methods=["GET"])
def people(text: str = "") -> list[dict]:
	return view_as.people(text)


@frappe.whitelist(methods=["POST"])
def start(user: str, reason: str) -> dict:
	view_as.start(user, reason)
	return {"user": user}
