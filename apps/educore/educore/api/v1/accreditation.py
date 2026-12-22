"""Programme accreditation, for Quality Assurance: each programme's accreditation records (body, status, period,
conditions, letter), its qualification (type, NQF level, total credits) and its courses' NQF levels and credits.

Quality Assurance keeps them; the Registrar's office, the faculties, admissions and leadership read them. A programme
not accredited for an intake takes no new students there (educore.academics.accreditation). Programmes are read
through frappe.get_list, so a faculty user sees their faculty's only.
"""

import os

import frappe
from frappe import _
from frappe.utils import cint, getdate, nowdate

from educore.academics import accreditation as acc
from educore.registration import rules
from educore.setup.custom_fields import QUALIFICATION_TYPES

EDIT_ROLES = ("Quality Assurance Officer",)
READ_ROLES = (
	*EDIT_ROLES, "Registrar", "Dean", "Head of Department", "Faculty Officer", "Admissions Officer", "Registry Officer",
	"Campus Director", "Executive Management",
)
LETTER_TYPES = (".pdf", ".jpg", ".jpeg", ".png")
MAX_LETTER_MB = 10


def _has(roles) -> bool:
	return bool(set(frappe.get_roles()) & set(roles))


def _require(roles=READ_ROLES):
	if not _has(roles):
		frappe.throw(_("Programme accreditation is kept by Quality Assurance"), frappe.PermissionError)


def _program(name: str):
	doc = frappe.get_doc("Program", name)
	doc.check_permission("read")  # faculty scope
	return doc


def _faculty(department: str | None) -> str:
	return (department or "").rsplit(" - ", 1)[0]


def _until(program: str) -> str | None:
	"""The earliest end date of the records in force today"""
	ends = [r.valid_until for r in acc.standing(program).values() if r and r.valid_until and acc.in_force(r, getdate())]
	return str(min(ends)) if ends else None


@frappe.whitelist(methods=["GET"])
def programmes() -> dict:
	_require()
	rows = frappe.get_list(
		"Program",
		filters={"educore_programme_code": ("is", "set")},
		fields=["name", "educore_programme_code as code", "educore_qualification_type as qualification", "educore_nqf_level as nqf_level", "department"],
		order_by="program_name asc",
		limit=0,
	)
	for row in rows:
		row["faculty"] = _faculty(row.pop("department"))
		row["state"] = acc.state(row.name)
		row["bodies"] = sorted(acc.standing(row.name))
		row["until"] = _until(row.name)
	return {
		"rows": rows,
		"counts": {s: sum(1 for r in rows if r["state"] == s) for s in (acc.CURRENT, acc.ENDING, acc.LAPSED, acc.NONE)},
		"can_edit": _has(EDIT_ROLES),
	}


def _record(r) -> dict:
	return {
		**{k: r.get(k) for k in ("name", "body", "status", "reference", "nqf_level", "conditions")},
		**{k: str(r.get(k)) if r.get(k) else None for k in ("accredited_on", "valid_from", "valid_until")},
		"has_letter": bool(r.get("letter")),
		"in_force": acc.in_force(r, getdate()),
	}


@frappe.whitelist(methods=["GET"])
def programme(name: str) -> dict:
	_require()
	doc = _program(name)
	from educore.academics import curriculum_versions

	version = curriculum_versions.current(name)
	courses = curriculum_versions.courses(version) if version else rules.curriculum(name)
	# the latest intakes: whether the programme may take students in each
	years = sorted({str(y) for y in frappe.get_all("Student Admission", pluck="academic_year", distinct=True) if y})
	return {
		"name": doc.name,
		"code": doc.get("educore_programme_code"),
		"faculty": _faculty(doc.department),
		"qualification": doc.get("educore_qualification_type"),
		"nqf_level": doc.get("educore_nqf_level"),
		"credits": cint(doc.get("educore_credits")) or None,
		"duration": cint(doc.get("educore_duration_years")) or None,
		"qualification_types": list(QUALIFICATION_TYPES),
		"state": acc.state(name),
		"gaps": acc.gaps(name),
		# each intake's academic year: whether the programme may take students then
		"intakes": [{"academic_year": y, "blockers": acc.intake_blockers(name, y)} for y in years[-2:]],
		"records": [_record(r) for r in acc.records(name)],
		# the courses' credits and NQF levels come from the curriculum version for new intakes: a change to them is a
		# new version (the faculty prepares it, the Dean recommends it, the Senate approves it)
		"version": curriculum_versions.label(version) if version else None,
		"courses": [
			{
				"course": c["course"],
				"course_name": c["course_name"],
				"code": c["code"],
				"year": c["year"],
				"nqf_level": c.get("nqf_level") or frappe.get_cached_value("Course", c["course"], "educore_nqf_level"),
				"credits": c["credits"],
			}
			for c in sorted(courses, key=lambda c: (c["year"], c["code"] or c["course"]))
		],
		"can_edit": _has(EDIT_ROLES),
	}


def _level(value) -> int | None:
	from educore.institution import framework

	level = cint(value)
	if level and not 1 <= level <= framework.top():
		frappe.throw(_("The {0} level is between 1 and {1}").format(framework.name(), framework.top()))
	return level or None


@frappe.whitelist(methods=["POST"])
def save_qualification(name: str, qualification: str | None = None, nqf_level: int | str | None = None, credits: int | str | None = None) -> dict:
	"""The programme's qualification type, NQF level and total credits"""
	_require(EDIT_ROLES)
	doc = _program(name)
	if qualification and qualification not in QUALIFICATION_TYPES:
		frappe.throw(_("Choose the qualification type from the list"))
	if cint(credits) < 0:
		frappe.throw(_("The credits cannot be negative"))
	doc.educore_qualification_type = qualification or None
	doc.educore_nqf_level = _level(nqf_level)
	doc.educore_credits = cint(credits) or None
	doc.flags.ignore_permissions = True  # the role and the faculty scope are checked above
	doc.save()
	return programme(name)


def _upload() -> tuple[bytes, str] | None:
	upload = frappe.request.files.get("file") if frappe.request and frappe.request.files else None
	return (upload.stream.read(), upload.filename) if upload and upload.filename else None


def _store_letter(record: str, upload: tuple[bytes, str]) -> str:
	content, filename = upload
	extension = os.path.splitext(filename or "")[1].lower()
	if extension not in LETTER_TYPES:
		frappe.throw(_("Upload a PDF, JPG or PNG file"))
	if not content:
		frappe.throw(_("The file is empty"))
	if len(content) > MAX_LETTER_MB * 1024 * 1024:
		frappe.throw(_("The file is larger than {0} MB").format(MAX_LETTER_MB))
	file = frappe.get_doc(
		{
			"doctype": "File",
			"file_name": f"{record}-{frappe.generate_hash(length=6)}{extension}",
			"attached_to_doctype": "Programme Accreditation",
			"attached_to_name": record,
			"attached_to_field": "letter",
			"is_private": 1,
			"content": content,
		}
	).insert(ignore_permissions=True)
	return file.file_url


FIELDS = ("body", "status", "reference", "nqf_level", "accredited_on", "valid_from", "valid_until", "conditions")


@frappe.whitelist(methods=["POST"])
def save_record(programme_name: str, record: str | None = None, **values) -> dict:
	"""A new accreditation record for the programme, or one corrected (multipart, with an optional "file": the
	letter)"""
	_require(EDIT_ROLES)
	_program(programme_name)
	if record:
		doc = frappe.get_doc("Programme Accreditation", record)
		if doc.programme != programme_name:
			frappe.throw(_("{0} is not a record of {1}").format(record, programme_name))
	else:
		doc = frappe.new_doc("Programme Accreditation")
		doc.programme = programme_name
		doc.recorded_by = frappe.session.user
	for field in FIELDS:
		if field in values:
			value = values[field]
			doc.set(field, (value.strip() if isinstance(value, str) else value) or None)
	doc.nqf_level = _level(doc.nqf_level)
	doc.flags.ignore_permissions = True
	doc.save()
	upload = _upload()
	if upload:
		doc.db_set("letter", _store_letter(doc.name, upload))
	return programme(programme_name)


@frappe.whitelist(methods=["POST"])
def void_record(record: str, reason: str) -> dict:
	"""A record entered by mistake: kept, marked as entered in error, and no longer counted (a decision that was
	made stays, and a renewal is a new record)"""
	_require(EDIT_ROLES)
	doc = frappe.get_doc("Programme Accreditation", record)
	_program(doc.programme)
	if not (reason or "").strip():
		frappe.throw(_("Say what was wrong with it"))
	doc.db_set({"entered_in_error": 1, "error_note": reason.strip(), "error_marked_by": frappe.session.user, "error_marked_on": nowdate()})
	return programme(doc.programme)


@frappe.whitelist(methods=["GET"])
def letter(record: str):
	_require()
	doc = frappe.get_doc("Programme Accreditation", record)
	_program(doc.programme)
	if not doc.letter:
		frappe.throw(_("No letter"), frappe.DoesNotExistError)
	file = frappe.get_doc("File", {"file_url": doc.letter})
	frappe.local.response.filename = file.file_name
	frappe.local.response.filecontent = file.get_content()
	frappe.local.response.type = "download"


# --- the university's rules ----------------------------------------------------------------------------------


@frappe.whitelist(methods=["GET"])
def get_settings() -> dict:
	_require()
	s = acc.settings()
	return {"intakes_need_accreditation": bool(s.intakes_need_accreditation), "notice_months": cint(s.notice_months), "can_edit": _has(EDIT_ROLES)}


@frappe.whitelist(methods=["POST"])
def save_settings(intakes_need_accreditation: bool | int | str, notice_months: int | str) -> dict:
	_require(EDIT_ROLES)
	months = cint(notice_months)
	if not 0 <= months <= 36:
		frappe.throw(_("Give between 0 and 36 months of notice"))
	frappe.db.set_single_value(
		"Accreditation Settings",
		{"intakes_need_accreditation": 1 if frappe.parse_json(intakes_need_accreditation) else 0, "notice_months": months},
	)
	frappe.clear_document_cache("Accreditation Settings", "Accreditation Settings")
	return get_settings()
