"""The signed-in user, for the Vue app: who they are, which positions they hold, where they work."""

import frappe
from frappe.sessions import get_csrf_token

from educore import assistant
from educore.access import approvals
from educore.institution import framework, money
from educore.staff import attendance, leave


@frappe.whitelist(methods=["GET"])
def me() -> dict:
	"""Guests get Frappe's 403; the app then shows its login page.

	csrf_token: Frappe checks it on every POST/PUT/DELETE of a signed-in session and hands it only to pages
	it renders itself. The Vue app is not one of those, so it reads the token here and sends it back as the
	X-Frappe-CSRF-Token header. Only the same origin can read this response.
	"""
	user = frappe.get_cached_doc("User", frappe.session.user)
	permissions = frappe.get_all(
		"User Permission",
		filters={"user": user.name, "allow": ("in", ("Campus", "Department"))},
		fields=["allow", "for_value"],
	)
	return {
		"user": user.name,
		"full_name": user.full_name,
		"first_name": user.first_name,
		"user_image": user.user_image,
		"positions": [row.role_profile for row in user.role_profiles],
		"roles": frappe.get_roles(user.name),
		# empty: the whole university
		"campuses": sorted(p.for_value for p in permissions if p.allow == "Campus"),
		"units": sorted(p.for_value for p in permissions if p.allow == "Department"),
		"student": frappe.db.get_value("Student", {"user": user.name}),
		# the approvals this user holds (educore.access.approvals): screens follow them as well as roles
		"approvals": approvals.mine(user.name),
		# staff self-service (educore.staff): a staff record, and staff whose leave they decide
		"staff_record": bool(leave.employee_of(user.name)),
		"manages_staff": leave.manages(user.name),
		# staff check-in (educore.staff.attendance): administrative staff check in and out
		"checks_in": attendance.checks_in(leave.employee_of(user.name)),
		# the AI assistant (educore.assistant): "ask" for applicants and students, "draft" for staff, or None
		"assistant": assistant.serves(user.name),
		# View as (educore.access.view_as): ICT seeing this person's EduCore, read-only
		"viewing_by": _viewer(),
		# the university's time zone: "today" and deadlines in the app follow it, not the browser's
		"time_zone": frappe.utils.get_system_timezone(),
		# the university's currency, for amounts in the app (educore.institution.money)
		"currency": {"code": money.currency(), "symbol": money.symbol()},
		# the qualifications framework's name (NQF, NCQF, ZQF) and highest level
		"framework": framework.as_dict(),
		"csrf_token": get_csrf_token(),
	}


def _viewer() -> dict | None:
	from educore.access.view_as import viewing_by

	by = viewing_by()
	return {"user": by, "full_name": frappe.utils.get_fullname(by)} if by else None
