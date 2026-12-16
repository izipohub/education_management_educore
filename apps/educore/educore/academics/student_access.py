"""Students and guardians see only their own (their wards') records, and a guardian sees an adult student's only with
the student's consent.

Education restricts Student this way (education.education.doctype.student.student), but not the records
that point to a student: a student or guardian with read access to Program Enrollment, Sales Invoice, Student
Attendance, Student Leave Application or Assessment Result saw every record their campus User Permission allowed
(Education gives Student and Guardian read on attendance and results, and every signed-in user can call Frappe's
REST API). These hooks apply the same rule to those DocTypes, and to Guardian: a student or guardian sees only
their own guardians.

University students are mostly adults, whose records are their own: a guardian sees a student's record (the Student,
results, attendance, enrolments, fees) only while the student is under 18 or has chosen to share it with that guardian
(Student Guardian.educore_shares_records, which the student sets in the app: educore.api.v1.student.share_with_guardian).
A student with no date of birth on record counts as an adult. Guardians stay reachable as next of kin either way.

Who is restricted is decided per DocType: a user holding Student or Guardian and no other role that can
read *this* DocType. (Education's own test looks at read access to Student, which would wrongly restrict
staff such as the Bursar, who read invoices but not student records.) Everyone else is unaffected.
"""

import frappe
from frappe.permissions import get_valid_perms
from frappe.utils import add_years, getdate, nowdate

PORTAL_ROLES = ("Student", "Guardian")
#: the age of majority (Namibia's Child Care and Protection Act 3 of 2015, s 9): from 18 a student decides who sees
#: their records
ADULT_AGE = 18


def is_minor(date_of_birth, on=None) -> bool:
	"""Under 18 on the day; without a date of birth a student counts as an adult"""
	if not date_of_birth:
		return False
	return getdate(add_years(getdate(date_of_birth), ADULT_AGE)) > getdate(on or nowdate())


def guardian_sees(student: str, guardian: str) -> bool:
	"""May this guardian see this student's records: the student is a minor or shares them with the guardian"""
	if is_minor(frappe.db.get_value("Student", student, "date_of_birth")):
		return True
	return bool(
		frappe.db.get_value(
			"Student Guardian", {"parenttype": "Student", "parent": student, "guardian": guardian}, "educore_shares_records"
		)
	)


def _restricted(user: str, doctype: str) -> bool:
	if user == "Administrator" or not set(frappe.get_roles(user)) & set(PORTAL_ROLES):
		return False
	return not any(perm.read and perm.role not in PORTAL_ROLES for perm in get_valid_perms(doctype, user))


def _own_students(user: str) -> list[str]:
	from education.education.api import get_guardians_for_user

	students = frappe.get_all("Student", filters={"user": user}, pluck="name")
	guardians = get_guardians_for_user(user)
	if guardians:
		rows = frappe.get_all(
			"Student Guardian",
			filters={"parenttype": "Student", "guardian": ("in", guardians)},
			fields=["parent", "educore_shares_records"],
		)
		births = dict(
			frappe.get_all("Student", filters={"name": ("in", [r.parent for r in rows] or [""])}, fields=["name", "date_of_birth"], as_list=True)
		)
		# a ward under 18, or an adult who shares their records with this guardian
		students += sorted({r.parent for r in rows if r.educore_shares_records or is_minor(births.get(r.parent))})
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


# --- the Student itself, for guardians ------------------------------------------------------------------
# Education lets a Guardian read their wards' Student records; an adult ward's only with the student's consent.


def student_query_conditions(user=None, doctype="Student"):
	user = user or frappe.session.user
	if not _restricted(user, "Student"):
		return ""
	students = _own_students(user)
	if not students:
		return "1=0"
	return "`tabStudent`.`name` in ({0})".format(", ".join(frappe.db.escape(s) for s in students))


def student_has_permission(doc, ptype=None, user=None, debug=False):
	user = user or frappe.session.user
	if not _restricted(user, "Student"):
		return True
	return doc.name in _own_students(user)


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
