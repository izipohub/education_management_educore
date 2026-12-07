"""Examinations: marks, moderation, approval and published results (educore.academics.results).

- The lecturer enters a class's marks (only the classes they teach: User → Employee → Instructor on the class)
  and submits them.
- The head of department or the dean moderates (own department or faculty): adjusts a mark with a note, or
  returns the sheet to the lecturer; marks it moderated.
- The examinations officer (own campus) records the examination board's approval, or returns the sheet to the
  department, and publishes approved results; publishing sets academic standing.
- The Registrar sets the rules and, with the faculty officer, reads everything.
- A student sees their own published results only.
"""

import frappe
from frappe import _
from frappe.utils import flt, now_datetime

from educore import notifications
from educore.access import approvals
from educore.academics import gradebook, notify, results
from educore.api.v1.teaching import _instructors
from educore.api.v1.teaching_allocation import _courses

MODERATE_ROLES = ("Head of Department", "Dean", "System Manager")
EXAM_ROLES = ("Examinations Officer", "System Manager")
RULES_ROLES = ("Registrar", "System Manager")
#: Campus Director, Quality Assurance and Executive Management follow results; they decide nothing here
READ_ROLES = (*MODERATE_ROLES, *EXAM_ROLES, "Registrar", "Faculty Officer", "Campus Director", "Quality Assurance Officer", "Executive Management")
#: the steps of the approval matrix (educore.access.approvals): who approves an assessment plan, moderates,
#: approves marks and publishes results. By default the head of department or dean for the first two, the
#: examinations officer for the rest.
PLAN, MODERATION, MARKS, RESULTS = "assessment_plan", "moderation", "marks", "results"


def _readers() -> tuple[str, ...]:
	return (*READ_ROLES, *approvals.holders_of(PLAN, MODERATION, MARKS, RESULTS))
RULE_FIELDS = (
	"ca_weight", "exam_admission_ca", "min_attendance", "pass_mark", "supplementary_from", "supplementary_cap", "probation_share", "grading_scale",
	"students_see_scores",
)


def _has(roles) -> bool:
	return bool(set(frappe.get_roles()) & set(roles))


def _require(roles, message=None):
	if not _has(roles):
		frappe.throw(message or _("Not permitted"), frappe.PermissionError)


def _rules() -> dict:
	s = results.settings()
	return {**{f: s.get(f) for f in RULE_FIELDS}, "bands": [{"grade": g, "from": t} for g, t in results.grade_bands()]}


def _teaches(group: str) -> bool:
	mine = set(_instructors())
	return bool(mine) and bool(frappe.get_all("Student Group Instructor", filters={"parent": group, "instructor": ("in", list(mine))}, limit=1))


def _campus_scope() -> set[str]:
	from educore.access.scope import campuses

	return campuses()


def _in_scope(group: str) -> bool:
	"""A staff member's scope: the class's course in their department or faculty, and its campus theirs"""
	course, campus = frappe.db.get_value("Student Group", group, ["course", "campus"]) or (None, None)
	if course not in _courses():
		return False
	from educore.access.scope import campuses

	return not campus or campus in campuses()


def _sheet(group: str, create: bool = False):
	name = frappe.db.get_value("Mark Sheet", {"student_group": group})
	if name:
		return frappe.get_doc("Mark Sheet", name)
	if not create:
		return None
	g = frappe.get_doc("Student Group", group)
	doc = frappe.get_doc(
		{
			"doctype": "Mark Sheet",
			"student_group": group,
			"course": g.course,
			"campus": g.get("campus"),
			"academic_year": g.academic_year,
			"status": "Draft",
			"entries": [{"student": s.student, "student_name": s.student_name} for s in g.students if s.active],
		}
	)
	doc.insert(ignore_permissions=True)
	return doc


def _out(doc, group: str) -> dict:
	g = frappe.db.get_value("Student Group", group, ["course", "campus", "academic_year"], as_dict=True)
	code = frappe.db.get_value("Course", g.course, "educore_course_code")
	return {
		"group": group,
		"course": g.course,
		"code": code,
		"campus": g.campus,
		"academic_year": g.academic_year,
		"lecturers": frappe.get_all("Student Group Instructor", filters={"parent": group}, pluck="instructor_name"),
		"status": doc.status if doc else "Not started",
		"return_note": doc.return_note if doc else None,
		"entries": [
			{
				**{f: e.get(f) for f in ("student", "student_name", "absent", "grade", "result", "moderation_note", "first_result")},
				# marks as numbers, empty when not entered; the final mark only once there is a result
				"ca_mark": results.mark(e.ca_mark),
				"exam_mark": results.mark(e.exam_mark),
				"supp_exam_mark": results.mark(e.supp_exam_mark),
				"final_mark": e.final_mark if e.result and e.final_mark is not None and e.result not in (results.NOT_ADMITTED, results.ABSENT) else None,
				"first_final_mark": e.first_final_mark if e.first_result else None,
				"writes_supplementary": bool(results.second_sitting(e)),
				# "Supplementary" or "Special": the examination this student writes at the supplementary sitting
				"sitting": results.second_sitting(e),
				"special_reason": e.special_reason,
			}
			for e in (doc.entries if doc else [])
		],
		# the supplementary sitting, once the results are published and someone has a supplementary result
		"supp_status": (doc.supp_status or ("Open" if any(results.second_sitting(e) for e in doc.entries) and doc.status == "Published" else None)) if doc else None,
		"supp_board_reference": doc.supp_board_reference if doc else None,
		"summary": results.summary(doc) if doc else None,
		"trail": {f: (str(doc.get(f)) if doc and doc.get(f) else None) for f in (
			"submitted_by", "submitted_on", "moderated_by", "moderated_on", "approved_by", "approved_on", "board_reference", "published_on")},
		"rules": _rules(),
		# the lecturer's assessments and scores, from which the CA is worked out (educore.academics.gradebook)
		**(
			gradebook.out(doc)
			if doc
			else {"assessments": [], "scores": {}, "ca_from_gradebook": False, "plan": {"status": None, "note": None, "approved_by": None, "approved_on": None}}
		),
	}


# --- the lecturer -------------------------------------------------------------------------------------


@frappe.whitelist(methods=["GET"])
def my_sheet(group: str) -> dict:
	"""The marks of a class the lecturer teaches (the sheet is started with its class list the first time)"""
	if not _teaches(group):
		frappe.throw(_("You do not teach this class"), frappe.PermissionError)
	return {**_out(_sheet(group, create=True), group), "can_edit": True}


@frappe.whitelist(methods=["POST"])
def save_marks(group: str, entries: list | str) -> dict:
	if not _teaches(group):
		frappe.throw(_("You do not teach this class"), frappe.PermissionError)
	doc = _sheet(group, create=True)
	if doc.status != "Draft":
		frappe.throw(_("The marks are submitted; the department returns them if they need changing"))
	_apply(doc, entries)
	doc.save(ignore_permissions=True)
	return {**_out(doc, group), "can_edit": True}


def _apply(doc, entries, note: str | None = None):
	given = {e.get("student"): e for e in (frappe.parse_json(entries) or [])}
	for entry in doc.entries:
		if entry.student not in given:
			continue
		e = given[entry.student]
		before = (entry.ca_mark, entry.exam_mark, entry.absent)
		# with a gradebook the CA comes from its scores; the department may still adjust it when moderating
		if note or not gradebook.uses_gradebook(doc):
			entry.ca_mark = results.store(e.get("ca_mark"))
		entry.exam_mark = results.store(e.get("exam_mark"))
		entry.absent = 1 if e.get("absent") else 0
		if note and before != (entry.ca_mark, entry.exam_mark, entry.absent):
			entry.moderation_note = note
	results.work_out_sheet(doc)


@frappe.whitelist(methods=["POST"])
def save_gradebook(group: str, assessments: list | str, scores: dict | str | None = None) -> dict:
	"""The lecturer's assessments for the module and the students' scores; the CA worked out from them"""
	if not _teaches(group):
		frappe.throw(_("You do not teach this class"), frappe.PermissionError)
	doc = _sheet(group, create=True)
	if doc.status != "Draft":
		frappe.throw(_("The marks are submitted; the department returns them if they need changing"))
	gradebook.save(doc, frappe.parse_json(assessments) or [], frappe.parse_json(scores) or {})
	doc.save(ignore_permissions=True)
	return {**_out(doc, group), "can_edit": True}


def _lecturer_draft(group: str):
	if not _teaches(group):
		frappe.throw(_("You do not teach this class"), frappe.PermissionError)
	doc = _sheet(group, create=True)
	if doc.status != "Draft":
		frappe.throw(_("The marks are submitted; the department returns them if they need changing"))
	return doc


@frappe.whitelist(methods=["POST"])
def propose_plan(group: str) -> dict:
	"""The lecturer's assessment plan to the Head of Department for approval"""
	doc = _lecturer_draft(group)
	gradebook.propose(doc)
	doc.save(ignore_permissions=True)
	doc.add_comment("Workflow", _("Assessment plan submitted for approval"))
	return {**_out(doc, group), "can_edit": True}


@frappe.whitelist(methods=["GET"])
def moodle_activities(group: str) -> list[dict]:
	"""The graded activities of the class's Moodle course, to link an online assessment to"""
	from educore.learning import moodle_grades

	_lecturer_draft(group)
	return moodle_grades.activities(group)


@frappe.whitelist(methods=["GET"])
def moodle_scores(group: str, assessment_key: str) -> dict:
	"""The grades of an online assessment's Moodle activity, scaled to it, for the lecturer to check and save"""
	from educore.learning import moodle_grades

	doc = _lecturer_draft(group)
	if doc.plan_status != gradebook.APPROVED:
		frappe.throw(_("Scores are entered once the Head of Department approves the assessment plan"))
	a = next((a for a in doc.assessments if a.assessment_key == assessment_key), None)
	if not a or not a.moodle_cmid:
		frappe.throw(_("The assessment is not linked to a Moodle activity"))
	return moodle_grades.grades(group, a.moodle_cmid, a.out_of)


@frappe.whitelist(methods=["POST"])
def submit(group: str) -> dict:
	if not _teaches(group):
		frappe.throw(_("You do not teach this class"), frappe.PermissionError)
	doc = _sheet(group)
	if not doc or doc.status != "Draft":
		frappe.throw(_("Nothing to submit"))
	if gradebook.uses_gradebook(doc) and doc.plan_status != gradebook.APPROVED:
		frappe.throw(_("The assessment plan is not approved yet"))
	results.work_out_sheet(doc)
	missing = [e.student_name or e.student for e in doc.entries if not e.result]
	if missing:
		frappe.throw(_("Marks still missing for: {0}").format(", ".join(missing)))
	doc.update({"status": "Submitted", "submitted_by": frappe.session.user, "submitted_on": now_datetime(), "return_note": None})
	doc.save(ignore_permissions=True)
	doc.add_comment("Workflow", _("Marks submitted"))
	return {**_out(doc, group), "can_edit": False}


# --- the supplementary sitting (lecturer, then the examinations officer) -----------------------------


def _supp_sheet(group: str):
	if not _teaches(group):
		frappe.throw(_("You do not teach this class"), frappe.PermissionError)
	doc = _sheet(group)
	if not doc or doc.status != "Published" or doc.supp_status not in (None, "", "Open"):
		frappe.throw(_("The supplementary marks are not open for this class"))
	if not any(results.second_sitting(e) for e in doc.entries):
		frappe.throw(_("No student in this class writes a supplementary or special examination"))
	return doc


@frappe.whitelist(methods=["POST"])
def save_supplementary(group: str, entries: list | str) -> dict:
	"""The supplementary examination marks of the students who write it"""
	doc = _supp_sheet(group)
	given = {e.get("student"): e.get("supp_exam_mark") for e in (frappe.parse_json(entries) or [])}
	for entry in doc.entries:
		if entry.student in given and results.second_sitting(entry):
			value = results.mark(given[entry.student])
			if value is not None and not 0 <= value <= 100:
				frappe.throw(_("{0}: the supplementary mark must be between 0 and 100").format(entry.student_name))
			entry.supp_exam_mark = results.store(value)
	doc.supp_status = "Open"
	doc.save(ignore_permissions=True)
	return {**_out(doc, group), "can_edit": False}


@frappe.whitelist(methods=["POST"])
def submit_supplementary(group: str) -> dict:
	doc = _supp_sheet(group)
	missing = [e.student_name for e in doc.entries if results.second_sitting(e) and results.mark(e.supp_exam_mark) is None]
	if missing:
		frappe.throw(_("Supplementary marks still missing for: {0}").format(", ".join(missing)))
	doc.update({"supp_status": "Submitted", "supp_submitted_on": now_datetime()})
	doc.save(ignore_permissions=True)
	doc.add_comment("Workflow", _("Supplementary marks submitted"))
	return {**_out(doc, group), "can_edit": False}


@frappe.whitelist(methods=["POST"])
def publish_supplementary(group: str, board_reference: str) -> dict:
	"""The supplementary results, approved by the examination board, to the students; standing follows"""
	_require(approvals.holders(RESULTS))
	if not _in_scope(group):
		frappe.throw(_("This class is not in your department, faculty or campus"), frappe.PermissionError)
	doc = _sheet(group)
	if not doc or doc.supp_status != "Submitted":
		frappe.throw(_("No supplementary marks are waiting to be published"))
	if not (board_reference or "").strip():
		frappe.throw(_("Give the examination board meeting that approved the results"))
	rules_, bands = results.settings(), results.grade_bands()
	for entry in doc.entries:
		sitting = results.second_sitting(entry)
		if sitting == "Special":
			results.work_out_special(entry, rules_, bands)
		elif sitting == "Supplementary":
			results.work_out_supplementary(entry, rules_, bands)
	doc.update({"supp_status": "Published", "supp_board_reference": board_reference.strip(), "supp_published_on": now_datetime()})
	doc.save(ignore_permissions=True)
	doc.add_comment("Workflow", _("Supplementary results published: {0}").format(board_reference.strip()))
	results.update_standing([e.student for e in doc.entries], doc.academic_year)
	for entry in doc.entries:
		if results.second_sitting(entry):
			notify.send(entry.student, "supplementary_published", doc, courses=doc.course)
	return sheet(group)


@frappe.whitelist(methods=["POST"])
def grant_special(group: str, student: str, reason: str) -> dict:
	"""A special examination for a student absent from the examination with a valid reason (illness,
	bereavement), granted by the examinations office; written at the supplementary sitting"""
	_require(EXAM_ROLES)
	if not _in_scope(group):
		frappe.throw(_("This class is not in your department, faculty or campus"), frappe.PermissionError)
	if not (reason or "").strip():
		frappe.throw(_("Give the reason for the special examination"))
	doc = _sheet(group)
	if not doc or doc.status != "Published" or doc.supp_status in ("Submitted", "Published"):
		frappe.throw(_("Special examinations are granted on published results, before the supplementary sitting closes"))
	entry = next((e for e in doc.entries if e.student == student), None)
	if not entry or entry.result != results.ABSENT:
		frappe.throw(_("A special examination is for a student absent from the examination"))
	entry.special_granted, entry.special_reason = 1, reason.strip()
	doc.supp_status = "Open"
	doc.save(ignore_permissions=True)
	doc.add_comment("Workflow", _("Special examination granted to {0}: {1}").format(entry.student_name, reason.strip()))
	return sheet(group)


# --- staff: the list and a sheet ----------------------------------------------------------------------


@frappe.whitelist(methods=["GET"])
def sheets(academic_year: str | None = None) -> dict:
	"""Every class of the year this person may see, with where its marks stand"""
	_require(_readers())
	years = sorted(set(frappe.get_all("Student Group", filters={"group_based_on": "Course"}, pluck="academic_year")), reverse=True)
	academic_year = academic_year or (years[0] if years else None)
	courses = _courses()
	groups = frappe.get_all(
		"Student Group",
		filters={
			"group_based_on": "Course",
			"academic_year": academic_year,
			"disabled": 0,
			"course": ("in", list(courses) or [""]),
			"campus": ("in", list(_campus_scope()) or [""]),
		},
		fields=["name", "course", "campus"],
		order_by="name asc",
		limit=0,
	)
	by_group = {
		s.student_group: s
		for s in frappe.get_all("Mark Sheet", filters={"student_group": ("in", [g.name for g in groups] or [""])}, fields=["name", "student_group", "status"])
	}
	mine = set(_instructors())
	taught = set(
		frappe.get_all("Student Group Instructor", filters={"parent": ("in", [g.name for g in groups] or [""]), "instructor": ("in", list(mine) or [""])}, pluck="parent")
	)
	rows = []
	for g in groups:
		sheet = by_group.get(g.name)
		summary = results.summary(frappe.get_doc("Mark Sheet", sheet.name)) if sheet else None
		rows.append({
			"group": g.name,
			"course": g.course,
			"code": courses[g.course].code,
			"campus": g.campus,
			"lecturers": frappe.get_all("Student Group Instructor", filters={"parent": g.name}, pluck="instructor_name"),
			"students": frappe.db.count("Student Group Student", {"parent": g.name, "active": 1}),
			"status": sheet.status if sheet else "Not started",
			"plan_status": frappe.db.get_value("Mark Sheet", sheet.name, "plan_status") or None if sheet else None,
			"pass_rate": summary["pass_rate"] if summary else None,
			"supp_status": frappe.db.get_value("Mark Sheet", sheet.name, "supp_status") if sheet else None,
			# the user teaches it: they do not approve its plan or moderate its marks
			"teaching": g.name in taught,
		})
	return {
		"academic_year": academic_year,
		"academic_years": years,
		"rows": rows,
		"can_publish": approvals.can(RESULTS),
		"can_set_rules": _has(RULES_ROLES),
	}


@frappe.whitelist(methods=["GET"])
def sheet(group: str) -> dict:
	_require(_readers())
	if not _in_scope(group):
		frappe.throw(_("This class is not in your department, faculty or campus"), frappe.PermissionError)
	doc = _sheet(group)
	status = doc.status if doc else None
	teaching = _teaches(group)
	return {
		**_out(doc, group),
		"can_moderate": approvals.can(MODERATION) and status == "Submitted" and not teaching,
		# a moderator who teaches the class is told another moderates it
		"teaching": teaching,
		# the assessment plan: approved or returned by the department while the marks are with the lecturer
		"can_approve_plan": approvals.can(PLAN) and status == "Draft" and doc.plan_status == gradebook.PROPOSED and not teaching,
		"can_return_plan": approvals.can(PLAN) and status == "Draft" and bool(doc.plan_status),
		"can_approve": approvals.can(MARKS) and status == "Moderated",
		"can_publish": approvals.can(RESULTS) and status == "Approved",
		"can_publish_supp": approvals.can(RESULTS) and status == "Published" and bool(doc and doc.supp_status == "Submitted"),
		"can_grant_special": _has(EXAM_ROLES) and status == "Published" and bool(doc) and doc.supp_status not in ("Submitted", "Published"),
	}


# --- moderation, approval, publication ----------------------------------------------------------------


def _not_own(group: str):
	"""Nobody moderates their own work: a moderator who teaches the class leaves it to another"""
	if _teaches(group):
		frappe.throw(_("You teach this class: another moderator moderates its marks"), frappe.PermissionError)


def _staff_sheet(group: str, roles, status: str):
	_require(roles)
	if not _in_scope(group):
		frappe.throw(_("This class is not in your department, faculty or campus"), frappe.PermissionError)
	doc = _sheet(group)
	if not doc or doc.status != status:
		frappe.throw(_("The marks are not waiting for this step"))
	return doc


def _plan_sheet(group: str):
	_require(approvals.holders(PLAN))
	if not _in_scope(group):
		frappe.throw(_("This class is not in your department, faculty or campus"), frappe.PermissionError)
	doc = _sheet(group)
	if not doc or doc.status != "Draft":
		frappe.throw(_("The marks are no longer with the lecturer"))
	return doc


@frappe.whitelist(methods=["POST"])
def approve_plan(group: str) -> dict:
	"""The department approves the lecturer's assessment plan; scores can then be entered"""
	doc = _plan_sheet(group)
	if _teaches(group):
		frappe.throw(_("A module's plan is approved by someone who does not teach it"))
	gradebook.approve(doc)
	doc.save(ignore_permissions=True)
	doc.add_comment("Workflow", _("Assessment plan approved"))
	notifications.to_lecturers(group, _("Assessment plan approved: {0}").format(group), [_("Your assessment plan for {0} is approved; you can enter scores.").format(group)], doc, by_email=False, page="gradebook")
	return sheet(group)


@frappe.whitelist(methods=["POST"])
def return_plan(group: str, note: str) -> dict:
	"""The plan back to the lecturer with the reason, to change it (an approved one too; its scores are kept)"""
	doc = _plan_sheet(group)
	gradebook.return_plan(doc, note)
	doc.save(ignore_permissions=True)
	doc.add_comment("Workflow", _("Assessment plan returned: {0}").format(note.strip()))
	notifications.to_lecturers(
		group,
		_("Assessment plan returned: {0}").format(group),
		[_("{0} has returned your assessment plan for {1} to change it: {2}").format(frappe.utils.get_fullname(frappe.session.user), group, note.strip())],
		doc,
		page="gradebook",
	)
	return sheet(group)


@frappe.whitelist(methods=["POST"])
def moderate(group: str, entries: list | str | None = None, note: str | None = None) -> dict:
	"""The department's moderation: marks adjusted (with the reason), then moderated"""
	doc = _staff_sheet(group, approvals.holders(MODERATION), "Submitted")
	_not_own(group)
	if entries:
		if not (note or "").strip():
			frappe.throw(_("Give the reason for changing marks"))
		_apply(doc, entries, note.strip())
	doc.update({"status": "Moderated", "moderated_by": frappe.session.user, "moderated_on": now_datetime()})
	doc.save(ignore_permissions=True)
	doc.add_comment("Workflow", _("Marks moderated") + (f": {note.strip()}" if note else ""))
	changed = _(" Some marks were changed: {0}").format(note.strip()) if entries else ""
	notifications.to_lecturers(group, _("Marks moderated: {0}").format(group), [_("The marks for {0} are moderated.").format(group) + changed], doc, by_email=bool(entries))
	return sheet(group)


@frappe.whitelist(methods=["POST"])
def return_sheet(group: str, note: str) -> dict:
	"""Back one step with a note: the department to the lecturer, the examinations office to the department"""
	if not (note or "").strip():
		frappe.throw(_("Say what needs changing"))
	doc = _sheet(group)
	if doc and doc.status == "Submitted" and approvals.can(MODERATION):
		doc = _staff_sheet(group, approvals.holders(MODERATION), "Submitted")
		_not_own(group)
		doc.status = "Draft"
	elif doc and doc.status == "Moderated" and approvals.can(MARKS):
		doc = _staff_sheet(group, approvals.holders(MARKS), "Moderated")
		doc.status = "Submitted"
	else:
		frappe.throw(_("The marks cannot be returned from here"), frappe.PermissionError)
	doc.return_note = note.strip()
	doc.save(ignore_permissions=True)
	doc.add_comment("Workflow", _("Marks returned: {0}").format(note.strip()))
	if doc.status == "Draft":
		# back with the lecturer, who must act on it
		notifications.to_lecturers(
			group,
			_("Marks returned: {0}").format(group),
			[_("{0} has returned the marks for {1}: {2}").format(frappe.utils.get_fullname(frappe.session.user), group, note.strip()), _("Please correct them and submit them again.")],
			doc,
		)
	return sheet(group)


@frappe.whitelist(methods=["POST"])
def approve(group: str, board_reference: str) -> dict:
	"""The examination board's approval, recorded by the examinations officer"""
	doc = _staff_sheet(group, approvals.holders(MARKS), "Moderated")
	if not (board_reference or "").strip():
		frappe.throw(_("Give the examination board meeting that approved the results"))
	doc.update({"status": "Approved", "approved_by": frappe.session.user, "approved_on": now_datetime(), "board_reference": board_reference.strip()})
	doc.save(ignore_permissions=True)
	doc.add_comment("Workflow", _("Results approved: {0}").format(board_reference.strip()))
	return sheet(group)


@frappe.whitelist(methods=["POST"])
def publish(groups: list | str) -> dict:
	"""Approved results to the students; academic standing follows"""
	_require(approvals.holders(RESULTS))
	published, students, years = 0, [], set()
	#: student: (their courses published now, a sheet to reference)
	told: dict[str, tuple[list[str], object]] = {}
	for group in frappe.parse_json(groups) or []:
		doc = _staff_sheet(group, approvals.holders(RESULTS), "Approved")
		doc.update({"status": "Published", "published_on": now_datetime()})
		doc.save(ignore_permissions=True)
		doc.add_comment("Workflow", _("Results published"))
		students += [e.student for e in doc.entries]
		years.add(doc.academic_year)
		for e in doc.entries:
			told.setdefault(e.student, ([], doc))[0].append(doc.course)
		published += 1
	for year in years:
		results.update_standing([s for s in students], year)
	# one email per student, however many classes were published together
	for student, (courses, doc) in told.items():
		notify.send(student, "results_published", doc, courses=notify.courses(courses))
	return {"published": published}


# --- the rules ----------------------------------------------------------------------------------------


@frappe.whitelist(methods=["GET"])
def rules() -> dict:
	_require(_readers())
	return {**_rules(), "grading_scales": frappe.get_all("Grading Scale", filters={"docstatus": 1}, pluck="name"), "can_edit": _has(RULES_ROLES)}


@frappe.whitelist(methods=["POST"])
def save_rules(data: dict | str) -> dict:
	_require(RULES_ROLES, _("The examination rules are the Registrar's"))
	data = frappe.parse_json(data)
	s = frappe.get_single("Examination Settings")
	for field in RULE_FIELDS:
		if field in data:
			s.set(field, data[field])
	for field in ("ca_weight", "exam_admission_ca", "min_attendance", "pass_mark", "supplementary_from", "probation_share"):
		if not 0 <= flt(s.get(field)) <= 100:
			frappe.throw(_("{0} must be between 0 and 100").format(s.meta.get_label(field)))
	if flt(s.supplementary_from) > flt(s.pass_mark):
		frappe.throw(_("The supplementary band starts below the pass mark"))
	if s.grading_scale and not frappe.db.exists("Grading Scale", {"name": s.grading_scale, "docstatus": 1}):
		frappe.throw(_("Choose a grading scale"))
	s.save(ignore_permissions=True)
	return rules()


# --- the student --------------------------------------------------------------------------------------


@frappe.whitelist(methods=["GET"])
def my_results() -> dict:
	"""The signed-in student's published results, by year"""
	student = frappe.db.get_value("Student", {"user": frappe.session.user}, "name")
	if not student:
		frappe.throw(_("This page is for students."), frappe.PermissionError)
	rows = frappe.db.sql(
		"""select ms.academic_year, ms.course, ms.student_group, e.final_mark, e.grade, e.result, ms.published_on
		from `tabMark Sheet Entry` e join `tabMark Sheet` ms on ms.name = e.parent
		where ms.status = 'Published' and e.student = %s order by ms.academic_year desc, ms.course""",
		student,
		as_dict=True,
	)
	from educore.registration.rules import credits

	for r in rows:
		r["code"] = frappe.db.get_value("Course", r.course, "educore_course_code")
		r["credits"] = credits(r.course, student)
		r["published_on"] = str(r.published_on) if r.published_on else None
		if r.result in (results.NOT_ADMITTED, results.ABSENT):
			r["final_mark"] = None
	return {"results": rows}
