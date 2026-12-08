"""View as: ICT sees EduCore exactly as one person sees it, to help them, and changes nothing.

ICT (System Manager) holds no academic, finance or HR rights of its own (educore.access.approvals). To follow a
problem a person reports, ICT gives a reason and opens a session as that person (Frappe's impersonation). That
session is read-only: every change is refused while it lasts (block_changes, a before_request hook), so ICT
cannot approve, mark or pay as someone else. The person is told who viewed as them and why, in their inbox, and
the Activity Log keeps the record. Signing out ends it.

Not viewable: the built-in Administrator and other ICT staff (System Managers).
"""

import frappe
from frappe import _
from frappe.utils import get_fullname

ICT_ROLES = ("System Manager",)
#: what a read-only session may still send: signing out
ALLOWED = ("/api/method/logout",)
MIN_REASON = 10


def viewing_by() -> str | None:
	"""The ICT login viewing as the signed-in person, or None"""
	session = getattr(frappe.local, "session", None)
	data = getattr(session, "data", None) if session else None
	return (data or {}).get("impersonated_by") if data else None


def block_changes():
	"""before_request: a View as session reads only"""
	if not viewing_by():
		return
	request = getattr(frappe.local, "request", None)
	if not request or request.method in ("GET", "HEAD", "OPTIONS"):
		return
	if request.path in ALLOWED:
		return
	frappe.throw(_("You are viewing as {0}: nothing can be changed. Sign out to end it.").format(get_fullname(frappe.session.user)), frappe.PermissionError)


def _ict():
	if viewing_by() or not set(frappe.get_roles()) & set(ICT_ROLES):
		frappe.throw(_("View as is for ICT"), frappe.PermissionError)


def _viewable(user: str) -> bool:
	return (
		user not in ("Administrator", "Guest")
		and bool(frappe.db.get_value("User", user, "enabled"))
		and not set(frappe.get_roles(user)) & set(ICT_ROLES)
	)


def people(text: str = "", limit: int = 20) -> list[dict]:
	"""The people ICT may view as, by name or login"""
	_ict()
	text = (text or "").strip()
	filters = {"enabled": 1, "user_type": ("in", ("System User", "Website User")), "name": ("not in", ("Administrator", "Guest"))}
	or_filters = {"full_name": ("like", f"%{text}%"), "name": ("like", f"%{text}%")} if text else None
	found = []
	for row in frappe.get_all("User", filters=filters, or_filters=or_filters, fields=["name", "full_name"], order_by="full_name", limit=limit * 3):
		if not _viewable(row.name):
			continue
		positions = frappe.get_all("User Role Profile", filters={"parent": row.name}, pluck="role_profile")
		found.append({"user": row.name, "full_name": row.full_name, "positions": positions})
		if len(found) >= limit:
			break
	return found


def start(user: str, reason: str):
	_ict()
	reason = (reason or "").strip()
	if not frappe.db.exists("User", user) or not _viewable(user):
		frappe.throw(_("You cannot view as {0}").format(user), frappe.PermissionError)
	if len(reason) < MIN_REASON:
		frappe.throw(_("Say why you are viewing as them: they are told"))
	viewer = frappe.session.user
	frappe.get_doc(
		{
			"doctype": "Activity Log",
			"user": user,
			"status": "Success",
			"subject": _("{0} viewed EduCore as {1}: {2}").format(viewer, user, reason)[:140],
			"operation": "Impersonate",
		}
	).insert(ignore_permissions=True, ignore_links=True)
	from educore import notifications

	notifications.post(
		user,
		_("{0} of ICT viewed EduCore as you").format(get_fullname(viewer)),
		_("They saw what you see, and could not change anything. The reason they gave: {0}").format(reason),
	)
	frappe.local.login_manager.impersonate(user)
