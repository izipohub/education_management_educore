"""Logins for people outside the staff (guardians, sponsors): a User with one portal position, made from their email,
who sets their own password from Frappe's welcome email. Nobody else ever sees or sets it."""

import frappe
from frappe import _

from educore.access.roles import all_positions

#: roles of the university's own people: their logins are not portal logins
INTERNAL_ROLES = ("University Staff", "Student", "Applicant", "System Manager", "Employee")


def give(email: str, full_name: str, position: str) -> str:
	"""Gives the person the position, making their login first if they have none; returns the login"""
	email = (email or "").strip().lower()
	if not email:
		frappe.throw(_("An email address is needed for a login"))
	if not frappe.db.exists("User", email):
		first, _sep, last = (full_name or email).strip().partition(" ")
		frappe.get_doc(
			{"doctype": "User", "email": email, "first_name": first or email, "last_name": last or None, "send_welcome_email": 1}
		).insert(ignore_permissions=True)
	login = frappe.get_doc("User", email)
	# a login of the university's own (staff, a student, an applicant) is never given a portal position, nor opened
	# again by one: a guardian or sponsor email that matches a leaver's closed login must not bring it back
	internal = {r.role for r in login.roles} & set(INTERNAL_ROLES)
	if internal:
		frappe.throw(
			_("{0} is a login of a member of staff, a student or an applicant here: use another email address for this {1}").format(
				email, _(position).lower()
			)
		)
	if position not in [r.role_profile for r in login.role_profiles]:
		login.append("role_profiles", {"role_profile": position})
	login.enabled = 1
	login.save(ignore_permissions=True)
	return email


def take(user: str, position: str):
	"""Takes the position off the login, with the roles only it gave; a login left with nothing is closed"""
	if not user or not frappe.db.exists("User", user):
		return
	login = frappe.get_doc("User", user)
	login.role_profiles = [r for r in login.role_profiles if r.role_profile != position]
	kept = {role for r in login.role_profiles for role in all_positions().get(r.role_profile, ())}
	gone = set(all_positions().get(position, ())) - kept
	login.roles = [r for r in login.roles if r.role not in gone]
	if not login.role_profiles and not [r for r in login.roles if r.role not in ("All", "Guest")]:
		login.enabled = 0
	login.save(ignore_permissions=True)
