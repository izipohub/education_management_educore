"""Logins for people outside the staff (guardians, sponsors): a User with one portal position, made from their email,
who sets their own password from Frappe's welcome email. Nobody else ever sees or sets it.

A portal login is never a staff, student or applicant login: an email that already signs in as one, or that belongs
to a staff record (even a leaver's, whose login HR closed), is refused, so a portal position cannot switch a closed
login back on with everything it held. The person gives another email for the portal."""

import frappe
from frappe import _

from educore.access.roles import all_positions

#: roles that mark a login as the university's own (staff, students, applicants, administrators)
INTERNAL_ROLES = ("University Staff", "Employee", "Employee Self Service", "Student", "Applicant", "System Manager", "Administrator")


def internal(email: str) -> bool:
	"""The login is a member of staff's (a leaver's included), a student's, an applicant's or an administrator's"""
	if email in ("Administrator", "Guest") or frappe.db.exists("Employee", {"user_id": email}):
		return True
	if frappe.db.exists("Student", {"user": email}) or frappe.db.exists("Student Applicant", {"student_email_id": email}):
		return True
	return bool(set(frappe.get_roles(email)) & set(INTERNAL_ROLES))


def give(email: str, full_name: str, position: str) -> str:
	"""Gives the person the position, making their login first if they have none; returns the login"""
	email = (email or "").strip().lower()
	if not email:
		frappe.throw(_("An email address is needed for a login"))
	if not frappe.utils.validate_email_address(email):
		frappe.throw(_("{0} is not an email address").format(email))
	if internal(email):
		frappe.throw(
			_("{0} already signs in here as staff, a student or an applicant. A portal login needs another email address").format(email)
		)
	if not frappe.db.exists("User", email):
		first, _sep, last = (full_name or email).strip().partition(" ")
		frappe.get_doc(
			{"doctype": "User", "email": email, "first_name": first or email, "last_name": last or None, "send_welcome_email": 1}
		).insert(ignore_permissions=True)
	login = frappe.get_doc("User", email)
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
