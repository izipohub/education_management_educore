"""The signed-in person's inbox: the bell in the app (educore.notifications)"""

import frappe

from educore import notifications


@frappe.whitelist(methods=["GET"])
def inbox() -> dict:
	return notifications.inbox()


@frappe.whitelist(methods=["GET"])
def unread() -> dict:
	return {"unread": frappe.db.count(notifications.DOCTYPE, {"user": frappe.session.user, "read": 0})}


@frappe.whitelist(methods=["POST"])
def mark_read(name: str | None = None) -> dict:
	"""One notice read (name), or all of them"""
	notifications.mark_read(name or None)
	return notifications.inbox()
