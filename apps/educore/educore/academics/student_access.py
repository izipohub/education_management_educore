"""Students and guardians see only their own (their wards') records.

Education restricts Student this way (education.education.doctype.student.student), but not the records
that point to a student: a student or guardian with read access to Program Enrollment, Sales Invoice, Student
Attendance, Student Leave Application or Assessment Result saw every record their campus User Permission allowed
(Education gives Student and Guardian read on attendance and results, and every signed-in user can call Frappe's
REST API). These hooks apply the same rule to those DocTypes, and to Guardian: a student or guardian sees only
their own guardians.

Who is restricted is decided per DocType: a user holding Student or Guardian and no other role that can
read *this* DocType. (Education's own test looks at read access to Student, which would wrongly restrict
staff such as the Bursar, who read invoices but not student records.) Everyone else is unaffected.
"""

import frappe
from frappe.permissions import get_valid_perms

PORTAL_ROLES = ("Student", "Guardian")


def _restricted(user: str, doctype: str) -> bool:
	if user == "Administrator" or not set(frappe.get_roles(user)) & set(PORTAL_ROLES):
		return False
	return not any(perm.read and perm.role not in PORTAL_ROLES for perm in get_valid_perms(doctype, user))


def _own_students(user: str) -> list[str]:
	from education.education.api import get_guardians_for_user

	students = frappe.get_all("Student", filters={"user": user}, pluck="name")
	guardians = get_guardians_for_user(user)
	if guardians:
		students += frappe.get_all(
			"Student Guardian",
			filters={"parenttype": "Student", "guardian": ("in", guardians)},
			pluck="parent",
		)
	return students


def _own_guardians(user: str) -> list[str]:
	from education.education.api import get_guardians_for_user

	students = frappe.get_all("Student", filters={"user": user}, pluck="name")
	guardians = set(get_guardians_for_user(user) or [])
	if students:
		guardians |= set(
			frappe.get_all("Student Guardian", filters={"parenttype": "Student", "parent": ("in", students)}, pluck="guardian")
		)
	return sorted(guardians)


def guardian_query_conditions(user=None, doctype="Guardian"):
	user = user or frappe.session.user
	if not _restricted(user, "Guardian"):
		return ""
	guardians = _own_guardians(user)
	if not guardians:
		return "1=0"
	return "`tabGuardian`.`name` in ({0})".format(", ".join(frappe.db.escape(g) for g in guardians))


def guardian_has_permission(doc, ptype=None, user=None, debug=False):
	user = user or frappe.session.user
	if not _restricted(user, "Guardian"):
		return True
	return doc.name in _own_guardians(user)


def query_conditions(user=None, doctype=None):
	user = user or frappe.session.user
	if not _restricted(user, doctype):
		return ""
	students = _own_students(user)
	if not students:
		return "1=0"
	names = ", ".join(frappe.db.escape(s) for s in students)
	return f"`tab{doctype}`.`student` in ({names})"


def has_permission(doc, ptype=None, user=None, debug=False):
	user = user or frappe.session.user
	if not _restricted(user, doc.doctype):
		return True
	return doc.get("student") in _own_students(user)


# --- lecturers -------------------------------------------------------------------------------------------
# Education gives Instructor (every Lecturer) read on every student its campus User Permission allows. A lecturer
# needs the students they teach; a head of department, dean or officer reads students through their own role.


def _teaching_only(user: str) -> bool:
	if user == "Administrator":
		return False
	readers = {p.role for p in get_valid_perms("Student", user) if p.read and not p.permlevel}
	return bool(readers) and readers <= {"Instructor"}


def _taught(user: str) -> list[str]:
	from educore.academics.lecturers import instructors_of

	instructors = instructors_of(user)
	if not instructors:
		return []
	return frappe.get_all(
		"Student Group Student",
		filters={"parenttype": "Student Group", "parent": ("in", frappe.get_all("Student Group Instructor", filters={"instructor": ("in", instructors)}, pluck="parent"))},
		pluck="student",
		distinct=True,
	)


def lecturer_query_conditions(user=None, doctype="Student"):
	user = user or frappe.session.user
	if not _teaching_only(user):
		return ""
	students = _taught(user)
	if not students:
		return "1=0"
	return "`tabStudent`.`name` in ({0})".format(", ".join(frappe.db.escape(s) for s in students))


def lecturer_has_permission(doc, ptype=None, user=None, debug=False):
	user = user or frappe.session.user
	if not _teaching_only(user):
		return True
	return doc.name in _taught(user)
