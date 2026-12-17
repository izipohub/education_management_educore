"""What the university teaches, set up by its own academic staff rather than ICT: new courses and programmes, where
and how each programme is offered, and the faculties, schools, departments and campuses.

- A new course or programme is proposed by the faculty (a Faculty Officer, Head of Department or Dean) for one of
  their units, and approved by the holder of the "catalogue" approval (the Dean by default), never by the person who
  proposed it. Approval creates the Course or Program; a new programme's courses and years then come through a
  curriculum version for the Senate as before (educore.academics.curriculum_versions), and its accreditation through
  Quality Assurance. A proposal can be returned with a note, changed and proposed again, or withdrawn.
- Programme offerings (a programme on a campus in a mode of study, with its intake capacity) are opened, changed and
  closed by the Registrar and Faculty Officers. A closed offering takes no new applications; it is never deleted,
  because applicants and students point to it.
- Faculties, schools, departments and campuses are the Registrar's to add, change and close.

Every list is read through frappe.get_list, so a faculty officer, head or dean works on their own faculty's units.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt, now_datetime

from educore.access import approvals

DOCTYPE = "Catalogue Proposal"
APPROVAL = "catalogue"
COURSE, PROGRAMME = "Course", "Programme"
PROPOSED, APPROVED, RETURNED, WITHDRAWN = "Proposed", "Approved", "Returned", "Withdrawn"
#: who proposes new courses and programmes, each for their own faculty
PROPOSE_ROLES = ("Faculty Officer", "Head of Department", "Dean")
#: who opens, changes and closes programme offerings
OFFERING_ROLES = ("Registrar", "Faculty Officer")
#: who keeps the faculties, departments and campuses
STRUCTURE_ROLES = ("Registrar",)
MODES = ("Full-time", "Part-time", "Distance", "Blended")


def _has(roles) -> bool:
	return bool(set(frappe.get_roles()) & set(roles))


def my_units() -> list[str]:
	"""The academic units this user works on (their User Permissions on Department)"""
	from educore.setup.custom_fields import ACADEMIC_UNIT_TYPES

	return frappe.get_list("Department", filters={"educore_unit_type": ("in", ACADEMIC_UNIT_TYPES)}, pluck="name", limit=0)


def _clean(kind: str, data: dict) -> dict:
	from educore.setup.custom_fields import QUALIFICATION_TYPES

	if kind not in (COURSE, PROGRAMME):
		frappe.throw(_("Choose a course or a programme"))
	out = {
		"title": (data.get("title") or "").strip(),
		"code": (data.get("code") or "").strip().upper(),
		"credits": cint(data.get("credits")),
		"nqf_level": cint(data.get("nqf_level")),
		"department": data.get("department"),
		"rationale": (data.get("rationale") or "").strip(),
	}
	if not out["title"]:
		frappe.throw(_("Give the title"))
	if not out["code"] or len(out["code"]) > 12:
		frappe.throw(_("Give a code of up to 12 characters"))
	if out["credits"] <= 0:
		frappe.throw(_("Give the credits"))
	if not 1 <= out["nqf_level"] <= 10:
		frappe.throw(_("The NQF level is from 1 to 10"))
	if not out["rationale"]:
		frappe.throw(_("Say why the university should teach it"))
	if out["department"] not in my_units():
		frappe.throw(_("Choose one of your faculty's units"))
	if kind == PROGRAMME:
		out["qualification_type"] = data.get("qualification_type")
		out["duration_years"] = flt(data.get("duration_years"), 1)
		out["study_level"] = data.get("study_level") or "Undergraduate"
		if out["qualification_type"] not in QUALIFICATION_TYPES:
			frappe.throw(_("Choose the qualification type"))
		if out["duration_years"] <= 0:
			frappe.throw(_("Give the minimum duration in years"))
		if out["study_level"] not in ("Undergraduate", "Postgraduate"):
			frappe.throw(_("Choose undergraduate or postgraduate"))
	_check_code_free(kind, out["code"], out["title"], data.get("name"))
	return out


def _check_code_free(kind: str, code: str, title: str, own: str | None = None):
	doctype, code_field = ("Course", "educore_course_code") if kind == COURSE else ("Program", "educore_programme_code")
	if frappe.db.exists(doctype, {code_field: code}):
		frappe.throw(_("{0} {1} already exists").format(kind, code))
	if frappe.db.exists(doctype, title):
		frappe.throw(_("A {0} called {1} already exists").format(kind.lower(), title))
	if frappe.db.exists(DOCTYPE, {"kind": kind, "code": code, "status": ("in", (PROPOSED, RETURNED)), "name": ("!=", own or "")}):
		frappe.throw(_("{0} {1} is already proposed").format(kind, code))


def propose(kind: str, data: dict, name: str | None = None):
	"""A new proposal, or a returned one changed and proposed again"""
	if not _has(PROPOSE_ROLES):
		frappe.throw(_("New courses and programmes are proposed by the faculty"), frappe.PermissionError)
	values = _clean(kind, {**data, "name": name})
	if name:
		doc = frappe.get_doc(DOCTYPE, name)
		if doc.proposed_by != frappe.session.user or doc.status != RETURNED:
			frappe.throw(_("Only a returned proposal of yours can be changed"))
	else:
		doc = frappe.new_doc(DOCTYPE)
		doc.kind = kind
		doc.proposed_by = frappe.session.user
	doc.update(values)
	doc.update({"status": PROPOSED, "proposed_on": now_datetime(), "note": None})
	doc.flags.educore_write = True
	doc.save(ignore_permissions=True)
	from educore import notifications

	for user in approvals.users_holding(APPROVAL):
		if user != frappe.session.user:
			notifications.post(user, _("New {0} proposed: {1} {2}").format(kind.lower(), doc.code, doc.title), doc.rationale, "/catalogue", doc)
	return doc


def _decidable(name: str):
	approvals.require(APPROVAL, _("You may not approve new courses and programmes"))
	doc = frappe.get_doc(DOCTYPE, name)
	if doc.department not in frappe.get_list("Department", pluck="name", limit=0):
		frappe.throw(_("{0} is not one of your units").format(doc.department), frappe.PermissionError)
	if doc.status != PROPOSED:
		frappe.throw(_("This proposal is not waiting for a decision"))
	if doc.proposed_by == frappe.session.user:
		frappe.throw(_("You proposed this yourself; another approver decides it"), frappe.PermissionError)
	return doc


def approve(name: str):
	doc = _decidable(name)
	_check_code_free(doc.kind, doc.code, doc.title, doc.name)
	if doc.kind == COURSE:
		made = frappe.get_doc(
			{
				"doctype": "Course",
				"course_name": doc.title,
				"educore_course_code": doc.code,
				"department": doc.department,
				"educore_credits": doc.credits,
				"educore_nqf_level": doc.nqf_level,
			}
		)
	else:
		made = frappe.get_doc(
			{
				"doctype": "Program",
				"program_name": doc.title,
				"program_abbreviation": doc.code,
				"educore_programme_code": doc.code,
				"department": doc.department,
				"educore_credits": doc.credits,
				"educore_nqf_level": doc.nqf_level,
				"educore_qualification_type": doc.qualification_type,
				"educore_duration_years": doc.duration_years,
				"educore_study_level": doc.study_level,
			}
		)
	# the approval is the decision; Course and Program are read only to the officers themselves (setup.permissions)
	made.insert(ignore_permissions=True)
	doc.flags.educore_write = True
	doc.update({"status": APPROVED, "decided_by": frappe.session.user, "decided_on": now_datetime(), "created_doctype": made.doctype, "created_name": made.name})
	doc.save(ignore_permissions=True)
	_tell(doc, _("approved"), _("It is now in the catalogue."))
	return doc


def return_proposal(name: str, note: str):
	note = (note or "").strip()
	if not note:
		frappe.throw(_("Say what should change"))
	doc = _decidable(name)
	doc.flags.educore_write = True
	doc.update({"status": RETURNED, "decided_by": frappe.session.user, "decided_on": now_datetime(), "note": note})
	doc.save(ignore_permissions=True)
	_tell(doc, _("returned"), note)
	return doc


def withdraw(name: str):
	doc = frappe.get_doc(DOCTYPE, name)
	if doc.proposed_by != frappe.session.user or doc.status not in (PROPOSED, RETURNED):
		frappe.throw(_("Only your own proposal, while it waits, can be withdrawn"))
	doc.flags.educore_write = True
	doc.status = WITHDRAWN
	doc.save(ignore_permissions=True)
	return doc


def _tell(doc, outcome: str, detail: str):
	from educore import notifications

	notifications.post(doc.proposed_by, _("Your proposed {0} {1} is {2}").format(doc.kind.lower(), doc.code, outcome), detail, "/catalogue", doc)


def proposals() -> list[dict]:
	units = my_units()
	rows = frappe.get_all(
		DOCTYPE,
		filters={"department": ("in", units or [""])},
		fields=[
			"name", "kind", "title", "code", "credits", "nqf_level", "department", "status", "proposed_by", "proposed_on",
			"decided_by", "decided_on", "note", "rationale", "qualification_type", "duration_years", "study_level", "created_name",
		],
		order_by="proposed_on desc",
		limit=500,
	)
	me = frappe.session.user
	may_decide = approvals.can(APPROVAL)
	for r in rows:
		r["proposed_by_name"] = frappe.utils.get_fullname(r.proposed_by)
		r["mine"] = r.proposed_by == me
		r["can_decide"] = may_decide and r.status == PROPOSED and r.proposed_by != me
	return rows


def waiting() -> int:
	"""Proposals this user may decide (Home)"""
	return sum(1 for r in proposals() if r["can_decide"])


# --- programme offerings ----------------------------------------------------------------------------------


def offerings() -> list[dict]:
	rows = frappe.get_list(
		"Programme Offering",
		fields=["name", "program", "campus", "mode_of_study", "department", "is_active", "intake_capacity", "notes"],
		order_by="program asc, campus asc",
		limit=0,
	)
	codes = dict(frappe.get_all("Program", fields=["name", "educore_programme_code"], as_list=True))
	for r in rows:
		r["code"] = codes.get(r.program)
	return rows


def save_offering(data: dict, name: str | None = None):
	if not _has(OFFERING_ROLES):
		frappe.throw(_("Programme offerings are opened by the Registrar and the faculty officers"), frappe.PermissionError)
	capacity = cint(data.get("intake_capacity"))
	if capacity < 0:
		frappe.throw(_("The intake capacity cannot be negative"))
	notes = (data.get("notes") or "").strip() or None
	if name:
		doc = frappe.get_doc("Programme Offering", name)
		doc.check_permission("write")
		doc.update({"intake_capacity": capacity, "is_active": cint(data.get("is_active", doc.is_active)), "notes": notes})
		doc.save()
		return doc
	program = data.get("program")
	if program not in frappe.get_list("Program", pluck="name", limit=0):
		frappe.throw(_("Choose one of your programmes"))
	if data.get("mode_of_study") not in MODES:
		frappe.throw(_("Choose the mode of study"))
	doc = frappe.get_doc(
		{
			"doctype": "Programme Offering",
			"program": program,
			"campus": data.get("campus"),
			"mode_of_study": data.get("mode_of_study"),
			"department": frappe.db.get_value("Program", program, "department"),
			"programme_code": frappe.db.get_value("Program", program, "educore_programme_code"),
			"intake_capacity": capacity,
			"is_active": 1,
			"notes": notes,
		}
	)
	doc.insert()  # the officer's own create right, and their campus and faculty scope
	return doc


# --- faculties, departments and campuses ------------------------------------------------------------------


def units() -> list[dict]:
	rows = frappe.get_list(
		"Department",
		filters={"educore_unit_type": ("is", "set")},
		fields=["name", "department_name", "educore_unit_type as unit_type", "educore_unit_code as code", "parent_department", "disabled"],
		order_by="lft asc",
		limit=0,
	)
	for r in rows:
		r["campuses"] = frappe.get_all("Unit Campus", filters={"parent": r.name, "parenttype": "Department"}, pluck="campus")
	return rows


def _require_structure():
	if not _has(STRUCTURE_ROLES):
		frappe.throw(_("The university's structure is kept by the Registrar"), frappe.PermissionError)


def _company() -> str | None:
	return frappe.defaults.get_global_default("company") or frappe.db.get_value("Company", {}, "name")


def save_unit(data: dict, name: str | None = None):
	"""A faculty, school or department; a unit is closed (disabled), never deleted"""
	from educore.setup.custom_fields import GROUP_UNIT_TYPES, UNIT_TYPES

	_require_structure()
	unit_type = data.get("unit_type")
	if unit_type not in UNIT_TYPES:
		frappe.throw(_("Choose the type of unit"))
	title = (data.get("department_name") or "").strip()
	code = (data.get("code") or "").strip().upper()
	if not title or not code:
		frappe.throw(_("Give the unit's name and code"))
	if frappe.db.exists("Department", {"educore_unit_code": code, "name": ("!=", name or "")}):
		frappe.throw(_("The code {0} is already used").format(code))
	parent = data.get("parent_department")
	if parent and not frappe.db.get_value("Department", parent, "is_group"):
		frappe.throw(_("{0} cannot hold other units").format(parent))
	doc = frappe.get_doc("Department", name) if name else frappe.new_doc("Department")
	doc.update(
		{
			"department_name": title,
			"educore_unit_type": unit_type,
			"educore_unit_code": code,
			"parent_department": parent or doc.get("parent_department") or "All Departments",
			"is_group": 1 if unit_type in GROUP_UNIT_TYPES else cint(doc.get("is_group")),
			"company": doc.get("company") or _company(),
			"disabled": cint(data.get("disabled")),
		}
	)
	doc.set("educore_campuses", [{"campus": c} for c in (data.get("campuses") or [])])
	doc.save(ignore_permissions=True)  # the Registrar keeps the structure; Department has no EduCore-wide write
	return doc


def save_campus(data: dict, name: str | None = None):
	_require_structure()
	doc = frappe.get_doc("Campus", name) if name else frappe.new_doc("Campus")
	title = (data.get("campus_name") or "").strip()
	code = (data.get("campus_code") or "").strip().upper()
	if not name and not title:
		frappe.throw(_("Give the campus's name"))
	if not code:
		frappe.throw(_("Give the campus's code"))
	if not name:
		doc.campus_name = title
		doc.company = _company()
	doc.update({"campus_code": code, "city": (data.get("city") or "").strip() or None, "region": (data.get("region") or "").strip() or None, "disabled": cint(data.get("disabled"))})
	doc.save()  # the Registrar's own rights on Campus
	return doc


def campuses() -> list[dict]:
	return frappe.get_list("Campus", fields=["name", "campus_name", "campus_code", "city", "region", "disabled"], order_by="campus_name asc", limit=0)
