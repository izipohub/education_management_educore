"""The guardian's page: each ward's results, timetable, attendance, fees and notices, under the rule in
educore.academics.student_access (a guardian sees a student's records while the student is under 18, or once the
student shares them).

Guardians are invited from the student's next-of-kin record, by the student themselves or by the registry, and
only once that rule lets the guardian see something: the invitation makes a login from the guardian's email and
links it to the Guardian. The university can turn guardian logins and guardians' view of fees off (Institution
Settings, educore.institution.rules).
"""

import frappe
from frappe import _

from educore.academics.student_access import guardian_sees, is_minor
from educore.institution import rules

POSITION = "Guardian"
#: the registry and student affairs invite a guardian from the student's record
INVITE_ROLES = ("Registrar", "Registry Officer", "Student Affairs Officer")


def guardians_of(user: str | None = None) -> list[str]:
	return frappe.get_all("Guardian", filters={"user": user or frappe.session.user}, pluck="name")


def wards(user: str | None = None) -> list[dict]:
	"""The students whose records this guardian may see now"""
	out = []
	for guardian in guardians_of(user):
		for row in frappe.get_all(
			"Student Guardian", filters={"parenttype": "Student", "guardian": guardian}, fields=["parent", "relation"], order_by="parent asc"
		):
			student = frappe.db.get_value("Student", row.parent, ["name", "student_name", "enabled", "campus"], as_dict=True)
			if student and student.enabled and guardian_sees(student.name, guardian):
				out.append({"student": student.name, "name": student.student_name, "campus": student.campus, "relation": row.relation, "guardian": guardian})
	return out


def _ward(student: str) -> str:
	"""The signed-in guardian's Guardian record for this student, or a PermissionError"""
	for ward in wards():
		if ward["student"] == student:
			return ward["guardian"]
	frappe.throw(_("This student's records are not shared with you"), frappe.PermissionError)


def ward(student: str) -> dict:
	"""One ward: programme, this year's modules and published results, the days ahead, attendance, fees and holds"""
	from educore.academics import gradebook
	from educore.api.v1.student import _ahead, _attendance, _enrolments, _fee_statement, _holds

	_ward(student)
	doc = frappe.db.get_value("Student", student, ["name", "student_name", "campus", "date_of_birth"], as_dict=True)
	fees = None
	if rules.on("guardians_see_fees"):
		st = _fee_statement(student)
		fees = {k: st[k] for k in ("billed", "paid", "owing", "overdue", "next_due", "next_amount", "entries", "how_to_pay")}
	return {
		"student": {"number": doc.name, "name": doc.student_name, "campus": doc.campus, "minor": is_minor(doc.date_of_birth)},
		"enrolments": _enrolments(student),
		"results": gradebook.of_student(student),
		"ahead": _ahead(student),
		"attendance": _attendance(student),
		"holds": _holds(student),
		"fees": fees,
		"notices": notices(student),
	}


def notices(student: str) -> list[dict]:
	"""Announcements meant for the student's guardians (educore.institution.announcements), newest first"""
	try:
		from educore.institution import announcements
	except ImportError:
		return []
	return announcements.for_guardians_of(student)


def may_invite(student: str) -> bool:
	if frappe.db.get_value("Student", student, "user") == frappe.session.user:
		return True
	if not set(frappe.get_roles()) & set(INVITE_ROLES):
		return False
	return frappe.has_permission("Student", "read", doc=student)


def invite(student: str, guardian: str) -> dict:
	"""Gives the guardian a login to see this student's records, once the rule allows them to see anything"""
	if not rules.on("guardian_logins"):
		frappe.throw(_("The university does not give guardians a login"))
	if not may_invite(student):
		frappe.throw(_("Only the student or the registry invites a guardian"), frappe.PermissionError)
	if not frappe.db.exists("Student Guardian", {"parenttype": "Student", "parent": student, "guardian": guardian}):
		frappe.throw(_("This guardian is not on the student's record"))
	if not guardian_sees(student, guardian):
		frappe.throw(_("The student is an adult and has not shared their records with this guardian: they choose that themselves first"))
	g = frappe.db.get_value("Guardian", guardian, ["guardian_name", "email_address", "user"], as_dict=True)
	if g.user and frappe.db.get_value("User", g.user, "enabled") and POSITION in frappe.get_roles(g.user):
		return {"guardian": guardian, "user": g.user, "already": True}
	if not g.email_address:
		frappe.throw(_("{0} has no email address on the record: add it first").format(g.guardian_name))
	user = portal_give(g.email_address, g.guardian_name)
	frappe.db.set_value("Guardian", guardian, "user", user)
	frappe.get_doc(
		{
			"doctype": "Comment",
			"comment_type": "Info",
			"reference_doctype": "Student",
			"reference_name": student,
			"comment_email": frappe.session.user,
			"content": _("{0} was invited to sign in as a guardian").format(g.guardian_name),
		}
	).insert(ignore_permissions=True)
	return {"guardian": guardian, "user": user, "already": False}


def portal_give(email: str, name: str) -> str:
	from educore.access import portal_logins

	return portal_logins.give(email, name, POSITION)
