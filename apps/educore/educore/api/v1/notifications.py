"""The signed-in person's inbox: the bell in the app (educore.notifications)"""

import json

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit

from educore import notifications


@frappe.whitelist(methods=["GET"])
def inbox(start: int = 0, view: str = "all", limit: int = 30) -> dict:
	"""The signed-in person's notices, newest first; at most 100 a page"""
	return notifications.inbox(start=max(int(start), 0), view=view, limit=min(max(int(limit), 1), 100))


@frappe.whitelist(methods=["GET"])
def unread() -> dict:
	return {"unread": frappe.db.count(notifications.DOCTYPE, {"user": frappe.session.user, "read": 0})}


@frappe.whitelist(methods=["POST"])
def mark_read(name: str | None = None) -> dict:
	"""One notice read (name), or all of them"""
	notifications.mark_read(name or None)
	return notifications.inbox()


# --- what comes by email and as push notices (Profile → Notifications) ----------------------------------


def _signed_in() -> str:
	if frappe.session.user == "Guest":
		frappe.throw(_("Sign in"), frappe.PermissionError)
	return frappe.session.user


@frappe.whitelist(methods=["GET"])
def settings() -> dict:
	from educore import push

	user = _signed_in()
	return {
		"chooses": bool(notifications.audience(user)),
		"topics": notifications.topics_for(user),
		"devices": push.devices(user),
		"push_key": push.public_key(),
	}


@frappe.whitelist(methods=["POST"])
def save_settings(email_off: str | list, push_off: str | list) -> dict:
	user = _signed_in()
	if not notifications.audience(user):
		frappe.throw(_("Your notices are set by the university"), frappe.PermissionError)
	parse = lambda v: json.loads(v) if isinstance(v, str) else (v or [])  # noqa: E731
	notifications.save_preferences(user, parse(email_off), parse(push_off))
	return settings()


@frappe.whitelist(methods=["POST"])
def subscribe(subscription: str | dict, device: str | None = None) -> dict:
	from educore import push

	user = _signed_in()
	push.subscribe(user, json.loads(subscription) if isinstance(subscription, str) else subscription, device)
	return settings()


@frappe.whitelist(methods=["POST"])
def unsubscribe(endpoint: str | None = None, name: str | None = None) -> dict:
	from educore import push

	push.unsubscribe(_signed_in(), endpoint=endpoint, name=name)
	return settings()


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=5, seconds=60 * 60)
def test_push() -> dict:
	"""A notice to this person's devices now, to see push work"""
	from educore import push

	user = _signed_in()
	if not push.has_devices(user):
		frappe.throw(_("Switch push on for this device first"))
	sent = push.send(user, {"title": _("EduCore notices are on"), "body": _("This is how a notice arrives on this device."), "url": "/profile", "tag": "test"})
	return {"sent": sent}
