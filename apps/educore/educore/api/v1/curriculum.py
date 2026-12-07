"""The curriculum, laid out by the academic side (faculty officer, head of department, dean) and read by the
Registrar's office: which courses each programme has, in which year of study, and when they run (Semester 1,
Semester 2 or the full year).

The curriculum is kept in versions (educore.academics.curriculum_versions): the faculty drafts a new version for an
intake onwards and the Dean approves it; students already registered keep the version of their intake. Registration
reads the student's version (educore.registration.rules.curriculum). Programmes are read through frappe.get_list, so a
faculty officer, head of department or dean sees their faculty's programmes only.
"""

import frappe
from frappe import _
from frappe.utils import cint

from educore.access import approvals
from educore.academics import curriculum_versions as versions
from educore.registration import rules

#: who reads the curriculum: the faculties, and the Registrar's office, which publishes it (yearbook, proof of
#: registration)
CURRICULUM_ROLES = (
	"Registrar",
	"Faculty Officer",
	"Head of Department",
	"Dean",
	# the timetable and examinations are built on it; quality assurance reviews it
	"Timetable Officer",
	"Examinations Officer",
	"Quality Assurance Officer",
	# read only: the registry registers students on it; campus and university leadership oversee it
	"Registry Officer",
	"Campus Director",
	"Executive Management",
	"System Manager",
)
#: who lays it out: the academic side, each in their own faculty (the Registrar reads it, does not change it)
EDIT_ROLES = ("Faculty Officer", "Head of Department", "Dean", "System Manager")
#: who approves a new version (never their own draft) and who records the approving body's (Senate's)
#: resolution: the approval matrix's "curriculum_version" and "curriculum_senate" (educore.access.approvals;
#: the Dean of the faculty and the Registrar by default)
#: who puts one student on a newer version and sets how a version is approved: the Registrar
MOVE_ROLES = ("Registrar", "System Manager")
SEMESTERS = ("Semester 1", "Semester 2", "Year")


def _require_role():
	if not set(frappe.get_roles()) & set((*CURRICULUM_ROLES, *approvals.holders_of("curriculum_version", "curriculum_senate"))):
		frappe.throw(_("The curriculum is set by the faculty and the Registrar"), frappe.PermissionError)


def can_edit() -> bool:
	return bool(set(frappe.get_roles()) & set(EDIT_ROLES))


def can_approve() -> bool:
	return approvals.can("curriculum_version")


def can_record_senate() -> bool:
	return approvals.can("curriculum_senate")


def _faculty(department: str | None) -> str:
	return (department or "").rsplit(" - ", 1)[0]


@frappe.whitelist(methods=["GET"])
def programmes() -> list[dict]:
	"""The programmes this user may see, with how much of each is laid out"""
	_require_role()
	rows = frappe.get_list(
		"Program",
		filters={"educore_programme_code": ("is", "set")},
		fields=["name", "educore_programme_code as code", "educore_qualification_type as qualification", "educore_nqf_level as nqf_level",
			"educore_duration_years as duration", "department", "educore_study_level as level"],
		order_by="program_name asc",
		limit=0,
	)
	for row in rows:
		courses = rules.curriculum(row.name)
		row["faculty"] = _faculty(row.pop("department"))
		row["courses"] = len(courses)
		row["credits"] = sum(c["credits"] for c in courses)
		row["years_laid_out"] = len({c["year"] for c in courses})
		row["duration"] = cint(row.duration) or None
		current = versions.current(row.name)
		row["version"] = frappe.db.get_value("Curriculum Version", current, "version_no") if current else None
		draft = versions.open_draft(row.name)
		row["draft_status"] = frappe.db.get_value("Curriculum Version", draft, "status") if draft else None
	return rows


def _program(name: str):
	doc = frappe.get_doc("Program", name)
	doc.check_permission("read")  # faculty scope
	return doc


def _version_row(v, counts: dict) -> dict:
	return {
		"name": v.name,
		"number": v.version_no,
		"first_intake": v.first_intake,
		"status": v.status,
		"students": counts.get(v.name, 0),
		"changes": v.changes,
		"review_note": v.review_note,
		"prepared_by": frappe.db.get_value("User", v.prepared_by, "full_name") if v.prepared_by else None,
		"submitted_on": str(v.submitted_on) if v.submitted_on else None,
		"recommended_by": frappe.db.get_value("User", v.recommended_by, "full_name") if v.recommended_by else None,
		"recommended_on": str(v.recommended_on) if v.recommended_on else None,
		"senate_reference": v.senate_reference,
		"senate_date": str(v.senate_date) if v.senate_date else None,
		"approved_by": frappe.db.get_value("User", v.approved_by, "full_name") if v.approved_by else None,
		"approved_on": str(v.approved_on) if v.approved_on else None,
	}


@frappe.whitelist(methods=["GET"])
def programme(name: str, version: str | None = None) -> dict:
	"""One programme's curriculum: a version of it (the version for new intakes, or the one asked for), its other
	versions, and the courses that can be added to a draft"""
	_require_role()
	doc = _program(name)
	all_versions = frappe.get_all(
		"Curriculum Version",
		filters={"programme": name, "status": ("!=", versions.DISCARDED)},
		fields=["name", "version_no", "first_intake", "status", "changes", "review_note", "prepared_by", "submitted_on", "recommended_by", "recommended_on", "senate_reference", "senate_date", "approved_by", "approved_on"],
		order_by="version_no desc",
	)
	counts = versions.followers(name)
	chosen = version or versions.current(name) or versions.open_draft(name)
	if chosen and not any(v.name == chosen for v in all_versions):
		frappe.throw(_("{0} is not a version of {1}").format(chosen, name))
	selected = next((v for v in all_versions if v.name == chosen), None)
	draft = selected and selected.status in (versions.DRAFT, versions.RETURNED)
	newest = versions.approved(name)
	return {
		"name": doc.name,
		"code": doc.get("educore_programme_code"),
		"qualification": doc.get("educore_qualification_type"),
		"nqf_level": doc.get("educore_nqf_level"),
		"duration": cint(doc.get("educore_duration_years")) or None,
		"faculty": _faculty(doc.department),
		"level": doc.get("educore_study_level"),
		"version": _version_row(selected, counts) if selected else None,
		"versions": [_version_row(v, counts) for v in all_versions],
		"courses": versions.courses(chosen) if chosen else [{**c, "nqf_level": None} for c in rules.curriculum(name)],
		"catalogue": frappe.get_all(
			"Course",
			fields=["name as course", "educore_course_code as code", "educore_credits as credits", "educore_nqf_level as nqf_level"],
			order_by="educore_course_code asc, name asc",
			limit=0,
		),
		"semesters": list(SEMESTERS),
		# the academic years a new version may start from: none before the newest version's, none whose students
		# have started already
		"intakes": [
			y for y in frappe.get_all("Academic Year", pluck="name", order_by="year_start_date asc")
			if (not (newest and newest[-1].first_intake) or str(y) >= str(newest[-1].first_intake))
			and not versions.registered_from(name, y)
		],
		"can_edit": bool(draft) and can_edit(),
		"can_draft": can_edit() and not versions.open_draft(name),
		"can_approve": bool(selected and selected.status == versions.SUBMITTED and can_approve() and selected.prepared_by != frappe.session.user),
		"can_submit": bool(draft) and can_edit(),
		# the approving body's resolution, recorded by the Registrar once the Dean recommended the version
		"can_record_senate": bool(selected and selected.status == versions.RECOMMENDED and can_record_senate()),
		"approving_body": versions.approving_body(),
		"needs_senate": versions.needs_senate(),
	}


def _require_edit():
	if not can_edit():
		frappe.throw(_("The curriculum is laid out by the faculty"), frappe.PermissionError)


def _version(version: str):
	"""The version, of a programme this user may see"""
	doc = frappe.get_doc("Curriculum Version", version)
	_program(doc.programme)
	return doc


@frappe.whitelist(methods=["POST"])
def new_version(name: str, first_intake: str, changes: str | None = None) -> dict:
	"""A draft of the next version, from an intake onwards, copied from the current one"""
	_require_edit()
	_program(name)
	draft = versions.new_draft(name, first_intake, changes)
	return programme(name, draft)


@frappe.whitelist(methods=["POST"])
def save(version: str, courses: list | str, first_intake: str | None = None, changes: str | None = None) -> dict:
	"""A draft's courses, each with its year of study, semester, whether it is required and the courses to pass
	first"""
	_require_edit()
	doc = _version(version)
	versions.set_courses(version, frappe.parse_json(courses), first_intake, changes)
	return programme(doc.programme, version)


@frappe.whitelist(methods=["POST"])
def submit(version: str) -> dict:
	"""The draft to the Dean for approval"""
	_require_edit()
	doc = _version(version)
	versions.submit(version)
	return programme(doc.programme, version)


def _require_approve():
	if not can_approve():
		frappe.throw(_("You may not approve curriculum versions"), frappe.PermissionError)


@frappe.whitelist(methods=["POST"])
def approve(version: str) -> dict:
	_require_approve()
	doc = _version(version)
	versions.approve(version)
	return programme(doc.programme, version)


def _require_senate():
	if not can_record_senate():
		frappe.throw(_("You may not record the {0}'s resolution").format(versions.approving_body()), frappe.PermissionError)


def _require_rules():
	if not set(frappe.get_roles()) & set(MOVE_ROLES):
		frappe.throw(_("How a curriculum version is approved is set by the Registrar"), frappe.PermissionError)


@frappe.whitelist(methods=["POST"])
def record_senate(version: str, reference: str, on: str) -> dict:
	"""The approving body approved the version the Dean recommended: it takes effect"""
	_require_senate()
	doc = _version(version)
	versions.record_senate(version, reference, on)
	return programme(doc.programme, version)


@frappe.whitelist(methods=["POST"])
def return_version(version: str, reason: str) -> dict:
	"""Back to the faculty, with what should change: by the Dean, or by the Registrar when the approving body
	referred it back"""
	doc = _version(version)
	if doc.status == versions.RECOMMENDED:
		_require_senate()
	else:
		_require_approve()
	versions.return_draft(version, reason)
	return programme(doc.programme, version)


@frappe.whitelist(methods=["POST"])
def discard(version: str) -> dict:
	_require_edit()
	doc = _version(version)
	versions.discard(version)
	return programme(doc.programme)


@frappe.whitelist(methods=["GET"])
def to_approve() -> list[dict]:
	"""Versions waiting for this Dean: submitted, in their faculty, not their own"""
	if not can_approve():
		return []
	visible = set(frappe.get_list("Program", pluck="name", limit=0))
	return [
		{"name": v.name, "programme": v.programme, "number": v.version_no, "first_intake": v.first_intake}
		for v in frappe.get_all(
			"Curriculum Version",
			filters={"status": versions.SUBMITTED, "prepared_by": ("!=", frappe.session.user)},
			fields=["name", "programme", "version_no", "first_intake"],
		)
		if v.programme in visible
	]


@frappe.whitelist(methods=["GET"])
def for_senate() -> list[dict]:
	"""Versions the Deans recommended, waiting for the approving body's resolution (the Registrar)"""
	if not can_record_senate():
		return []
	return [
		{"name": v.name, "programme": v.programme, "number": v.version_no, "first_intake": v.first_intake}
		for v in frappe.get_all("Curriculum Version", filters={"status": versions.RECOMMENDED}, fields=["name", "programme", "version_no", "first_intake"])
	]


@frappe.whitelist(methods=["GET"])
def get_settings() -> dict:
	_require_role()
	return {
		"needs_senate_approval": versions.needs_senate(),
		"approving_body": versions.approving_body(),
		"can_edit": bool(set(frappe.get_roles()) & set(MOVE_ROLES)),
	}


@frappe.whitelist(methods=["POST"])
def save_settings(needs_senate_approval: bool | int | str, approving_body: str) -> dict:
	"""How a new version is approved (the Registrar)"""
	_require_rules()
	if not (approving_body or "").strip():
		frappe.throw(_("Name the approving body, e.g. Senate or Academic Board"))
	if not frappe.db.exists("Committee", approving_body.strip()):
		frappe.throw(_("Choose the committee from the list; the Registrar adds committees under Committees"))
	frappe.db.set_single_value(
		"Curriculum Settings",
		{"needs_senate_approval": 1 if frappe.parse_json(needs_senate_approval) else 0, "approving_body": approving_body.strip()},
	)
	return get_settings()


@frappe.whitelist(methods=["GET"])
def returned() -> list[dict]:
	"""Drafts the Dean returned, for the faculty"""
	if not can_edit():
		return []
	visible = set(frappe.get_list("Program", pluck="name", limit=0))
	return [
		{"name": v.name, "programme": v.programme}
		for v in frappe.get_all("Curriculum Version", filters={"status": versions.RETURNED}, fields=["name", "programme"])
		if v.programme in visible
	]


# --- one student's version ---------------------------------------------------------------------------------


@frappe.whitelist(methods=["GET"])
def student_version(student: str) -> dict | None:
	"""The version the student follows in their programme, and the newer ones the Registrar may move them to"""
	from educore.api.v1.student_records import RECORD_ROLES

	if not set(frappe.get_roles()) & set(RECORD_ROLES):
		frappe.throw(_("Not permitted"), frappe.PermissionError)
	frappe.get_doc("Student", student).check_permission("read")
	latest = rules.enrolments(student)
	if not latest:
		return None
	program = latest[0].program
	now = versions.for_student(student, program)
	if not now:
		return None
	first = str(frappe.db.get_value("Curriculum Version", now, "first_intake") or "")
	moved = frappe.db.get_value(
		"Curriculum Version Move", {"student": student, "programme": program}, ["reason", "moved_on"], as_dict=True, order_by="moved_on desc"
	)
	return {
		"programme": program,
		"version": now,
		"label": versions.label(now),
		"intake": versions.intake(student, program),
		"moved": {"reason": moved.reason, "on": str(moved.moved_on)} if moved else None,
		"newer": [
			{"name": v.name, "label": versions.label(v.name)}
			for v in versions.approved(program)
			if str(v.first_intake or "") > first
		] if set(frappe.get_roles()) & set(MOVE_ROLES) else [],
	}


@frappe.whitelist(methods=["POST"])
def move_student(student: str, version: str, reason: str) -> dict | None:
	"""The Registrar puts one student on a newer version of their programme"""
	if not set(frappe.get_roles()) & set(MOVE_ROLES):
		frappe.throw(_("A student's curriculum version is changed by the Registrar"), frappe.PermissionError)
	frappe.get_doc("Student", student).check_permission("read")
	latest = rules.enrolments(student)
	if not latest:
		frappe.throw(_("The student is not registered"))
	versions.move(student, latest[0].program, version, reason)
	return student_version(student)
