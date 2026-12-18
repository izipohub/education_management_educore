"""Read access EduCore's roles need on upstream DocTypes, added after install and every migrate.

Added as Custom DocPerms (Frappe's Role Permission Manager mechanism), so upstream DocTypes stay unmodified.
What each user then sees is still narrowed by their User Permissions (campus, faculty, department).
"""

import frappe
from frappe.permissions import add_permission, update_permission_property

#: (DocType, role): read only
READ_ACCESS = (
	# every staff member can see the university's structure: faculties, schools, departments, divisions
	("Department", "University Staff"),
	# and its programmes and courses
	("Program", "University Staff"),
	("Course", "University Staff"),
	# academic leaders see the students and enrolments of their faculty / department / campus
	("Student", "Dean"),
	("Student", "Head of Department"),
	("Student", "Campus Director"),
	("Student", "Executive Management"),
	("Program Enrollment", "Dean"),
	("Program Enrollment", "Head of Department"),
	("Program Enrollment", "Campus Director"),
	("Program Enrollment", "Executive Management"),
	# student support and sponsored students: the Students screen, read only (educore.api.v1.student_records)
	("Student", "Student Affairs Officer"),
	("Student", "Financial Aid Officer"),
	("Student", "Accommodation Officer"),
	("Program Enrollment", "Student Affairs Officer"),
	("Program Enrollment", "Financial Aid Officer"),
	("Program Enrollment", "Accommodation Officer"),
	("Student", "Librarian"),
	("Program Enrollment", "Librarian"),
)

#: (DocType, role): upstream grants write, a university does not. Education lets Instructor (every
#: Lecturer) edit programmes and courses; the catalogue belongs to faculties and the registry.
READ_ONLY = (
	("Program", "Instructor"),
	("Course", "Instructor"),
	# Education's own roles, which EduCore's officers hold, would let them change programmes and courses through
	# the REST API: qualification and NQF levels are Quality Assurance's, the curriculum and course credits change
	# through an approved curriculum version (educore.api.v1.accreditation, educore.api.v1.curriculum)
	("Program", "Academics User"),
	("Course", "Academics User"),
	("Program", "Education Manager"),
	("Course", "Education Manager"),
)


#: Education's Academics User and Education Manager may create, change, submit and delete students, enrolments,
#: attendance, results and fees. EduCore gives Academics User to every academic officer (admissions, faculty,
#: examinations, timetabling), and every signed-in user can call Frappe's REST API, so a timetable officer could
#: change a student's record or delete a result. They read these; the work itself goes through EduCore's screens,
#: and the few roles that write with their own permissions get that back below (WRITE_ACCESS).
for _doctype in (
	"Student",
	"Program Enrollment",
	"Course Enrollment",
	"Student Attendance",
	"Student Leave Application",
	"Assessment Result",
	"Assessment Plan",
	"Fees",
	"Fee Schedule",
	"Guardian",
	"Student Log",
):
	READ_ONLY += ((_doctype, "Academics User"), (_doctype, "Education Manager"))

#: (DocType, role, rights): writing with the user's own permissions, for the roles whose work it is. The Registry
#: enrols (educore.api.v1.registry.enrol makes the Student and submits the enrolment with the officer's rights).
_ENROL = ("read", "write", "create", "submit", "cancel", "report")
WRITE_ACCESS = (
	("Student", "Registrar", ("read", "write", "create", "report")),
	("Student", "Registry Officer", ("read", "write", "create", "report")),
	("Program Enrollment", "Registrar", _ENROL),
	("Program Enrollment", "Registry Officer", _ENROL),
	("Course Enrollment", "Registrar", ("read", "write", "create", "report")),
	("Course Enrollment", "Registry Officer", ("read", "write", "create", "report")),
	("Guardian", "Registrar", ("read", "write", "create", "report")),
	("Guardian", "Registry Officer", ("read", "write", "create", "report")),
	("Assessment Result", "Examinations Officer", ("read", "write", "create", "submit", "cancel", "report")),
)

#: (DocType, permlevel, role, rights): fields kept from those who can open the record
#: (educore.setup.custom_fields.CONFIDENTIAL_STUDENT_FIELDS); the Students screen shows them by the same roles
#: (educore.api.v1.student_records.PARTS, particulars and support)
PERMLEVEL = (
	("Student", 1, "Registrar", ("read", "write")),
	("Student", 1, "Registry Officer", ("read", "write")),
	("Student", 1, "Faculty Officer", ("read",)),
	("Student", 1, "Student Affairs Officer", ("read",)),
	("Student", 1, "Financial Aid Officer", ("read",)),
	("Student", 1, "Accommodation Officer", ("read",)),
	# their own record (Education lets a student read only their own)
	("Student", 1, "Student", ("read",)),
	# approved accommodations (educore_accommodations): set by Student Affairs, read by those who provide them.
	# Lecturers read them only for the students they teach (educore.academics.student_access.lecturer_has_permission)
	("Student", 2, "Student Affairs Officer", ("read", "write")),
	("Student", 2, "Registrar", ("read",)),
	("Student", 2, "Registry Officer", ("read",)),
	("Student", 2, "Examinations Officer", ("read",)),
	("Student", 2, "Instructor", ("read",)),
	("Student", 2, "Student", ("read",)),
)

#: (DocType, role): read the records the user created themselves, nothing else and no writing. Applicants read
#: their own application (Frappe's workflow checks read access before a Submit); every change goes through
#: educore.api.v1.apply, which takes only the fields it lists.
OWN_RECORDS_READ = (("Student Applicant", "Applicant"),)


def _ensure_row(doctype, role, permlevel=0):
	if not frappe.db.exists("Custom DocPerm", {"parent": doctype, "role": role, "permlevel": permlevel}):
		add_permission(doctype, role, permlevel)


def sync():
	for doctype, role in READ_ACCESS:
		_ensure_row(doctype, role)
		update_permission_property(doctype, role, 0, "read", 1, validate=False)
		update_permission_property(doctype, role, 0, "report", 1, validate=False)
	for doctype, role in READ_ONLY:
		_ensure_row(doctype, role)
		update_permission_property(doctype, role, 0, "read", 1, validate=False)
		for right in ("write", "create", "delete", "submit", "cancel", "amend"):
			update_permission_property(doctype, role, 0, right, 0, validate=False)
	for doctype, role, rights in WRITE_ACCESS:
		_ensure_row(doctype, role)
		for right in rights:
			update_permission_property(doctype, role, 0, right, 1, validate=False)
	for doctype, level, role, rights in PERMLEVEL:
		_ensure_row(doctype, role, level)
		for right in rights:
			update_permission_property(doctype, role, level, right, 1, validate=False)
	for doctype, role in OWN_RECORDS_READ:
		_ensure_row(doctype, role)
		update_permission_property(doctype, role, 0, "read", 1, validate=False)
		update_permission_property(doctype, role, 0, "if_owner", 1, validate=False)
		for right in ("write", "create", "delete", "submit", "cancel", "amend", "report", "export", "print", "email", "share"):
			update_permission_property(doctype, role, 0, right, 0, validate=False)
