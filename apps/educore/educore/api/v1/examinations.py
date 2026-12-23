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
from educore.academics import exam_permits, gradebook, notify, results
from educore.api.v1.external_examiners import supp_verdict_of, verdict_of
from educore.api.v1.teaching import _instructors
from educore.api.v1.teaching_allocation import _courses

MODERATE_ROLES = ("Head of Department", "Dean")
EXAM_ROLES = ("Examinations Officer",)
RULES_ROLES = ("Registrar",)
#: Campus Director, Quality Assurance and Executive Management follow results; they decide nothing here
READ_ROLES = (*MODERATE_ROLES, *EXAM_ROLES, "Registrar", "Faculty Officer", "Campus Director", "Quality Assurance Officer", "Executive Management")
#: the steps of the approval matrix (educore.access.approvals): who approves an assessment plan, moderates,
#: approves marks and publishes results. By default the head of department or dean for the first two, the
#: examinations officer for the rest.
PLAN, MODERATION, MARKS, RESULTS = "assessment_plan", "moderation", "marks", "results"


def _readers() -> tuple[str, ...]:
	return (*READ_ROLES, *approvals.holders_of(PLAN, MODERATION, MARKS, RESULTS))
RULE_FIELDS = (
	"ca_weight", "exam_admission_ca", "exam_subminimum", "rounding", "min_attendance", "attendance_bars_exam", "pass_mark", "supplementary_from",
	"supplementary_cap", "supplementary_after_special", "remark_days", "ca_close_days", "supp_moderation", "recognition_cap", "probation_share", "grading_scale", "students_see_scores",
	"award_measure", "award_years", "award_counts_fails",
	# sitting: fee clearance and permits (educore.academics.exam_permits)
	"sitting_clearance", "exam_permits", "permit_days_before",
)
#: rules that are a share of 100
PERCENT_FIELDS = ("ca_weight", "exam_admission_ca", "exam_subminimum", "min_attendance", "pass_mark", "supplementary_from", "supplementary_cap", "probation_share", "recognition_cap")


def _has(roles) -> bool:
	return bool(set(frappe.get_roles()) & set(roles))


def _require(roles, message=None):
	if not _has(roles):
		frappe.throw(message or _("Not permitted"), frappe.PermissionError)


def _rules(doc=None) -> dict:
	"""The university's rules, with the module's own scheme where its sheet has one"""
	s = results.settings()
	rules = results.rules_for(doc)
	return {
		**{f: results.rule(rules, f) if f in results.DEFAULTS else s.get(f) for f in RULE_FIELDS},
		# not yet saved by this university: the defaults (educore.academics.exam_permits)
		"sitting_clearance": exam_permits.rule(),
		"permit_days_before": exam_permits.days_before(),
		"own_scheme": bool(doc and doc.get("own_scheme")),
		"bands": [{"grade": g, "from": t} for g, t in results.grade_bands()],
		"award_bands": [{"class_name": b.class_name, "lowest": flt(b.lowest)} for b in sorted(s.get("award_bands") or [], key=lambda b: -flt(b.lowest))],
		"grade_points": [{"grade": p.grade, "points": flt(p.points)} for p in s.get("grade_points") or []],
	}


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


def _class_list(group: str) -> dict[str, str]:
	"""The class's students now (student: name)"""
	return {
		s.student: s.student_name
		for s in frappe.get_all("Student Group Student", filters={"parent": group, "active": 1}, fields=["student", "student_name"], order_by="idx asc")
	}


def _has_marks(doc, entry) -> bool:
	return any(results.mark(entry.get(f)) is not None for f in ("ca_mark", "exam_mark")) or bool(entry.absent) or any(
		s.student == entry.student for s in doc.get("scores") or []
	)


def _sync(doc) -> bool:
	"""While the marks are with the lecturer, the sheet follows the class list: a student who joins is added, one
	who leaves is taken off (or, with marks already entered, kept apart as having left until the marks are
	submitted, so that nothing entered is lost if they come back). Returns whether anything changed."""
	if doc.status != "Draft":
		return False
	students = _class_list(doc.student_group)
	changed = False
	keep = []
	for entry in doc.entries:
		if entry.student in students:
			if entry.get("withdrawn"):
				entry.withdrawn, changed = 0, True
			keep.append(entry)
		elif _has_marks(doc, entry):
			if not entry.get("withdrawn"):
				entry.withdrawn, entry.admission, entry.admission_reason, changed = 1, None, None, True
			keep.append(entry)
		else:
			changed = True
	on_sheet = {e.student for e in keep}
	for student, name in students.items():
		if student not in on_sheet:
			keep.append(doc.append("entries", {"student": student, "student_name": name}))
			changed = True
	if changed:
		doc.set("entries", keep)
		for i, entry in enumerate(doc.entries, 1):
			entry.idx = i
		doc.set("scores", [s for s in doc.get("scores") or [] if s.student in on_sheet])
		gradebook.apply(doc)
		results.work_out_sheet(doc)
	return changed


def _class_changes(doc) -> dict | None:
	"""After the marks have left the lecturer: students who joined or left the class since (the department returns
	the sheet to bring it in step)"""
	if not doc or doc.status in ("Draft", "Published"):
		return None
	students = _class_list(doc.student_group)
	on_sheet = {e.student: e.student_name for e in doc.entries}
	joined = [name for s, name in students.items() if s not in on_sheet]
	left = [name for s, name in on_sheet.items() if s not in students]
	return {"joined": joined, "left": left} if joined or left else None


def _sheet(group: str, create: bool = False):
	name = frappe.db.get_value("Mark Sheet", {"student_group": group})
	if name:
		doc = frappe.get_doc("Mark Sheet", name)
		if _sync(doc):
			doc.save(ignore_permissions=True)
		return doc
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
			"entries": [{"student": s, "student_name": n} for s, n in _class_list(group).items()],
		}
	)
	results.keep_scheme(doc)
	doc.insert(ignore_permissions=True)
	return doc


def _examiners(g) -> list[str]:
	"""The external examiners appointed to the class's module this year"""
	return [
		a.examiner_name or a.examiner
		for a in frappe.get_all(
			"External Examiner Appointment",
			filters={"course": g.course, "academic_year": g.academic_year, "status": "Active"},
			fields=["examiner", "examiner_name", "campus"],
		)
		if not a.campus or a.campus == g.campus
	]


def _entry(e, rules) -> dict:
	sitting = results.second_sitting(e, rules)
	return {
		**{f: e.get(f) for f in ("student", "student_name", "absent", "grade", "result", "moderation_note", "first_result", "admission", "admission_reason")},
		# a student who has left the class: kept apart (no result) until the marks are submitted
		"withdrawn": bool(e.get("withdrawn")),
		# marks as numbers, empty when not entered; the final mark only once there is a result
		"ca_mark": results.mark(e.ca_mark),
		"exam_mark": results.mark(e.exam_mark),
		# the mark of the second examination: the one written now, else the last one written
		"supp_exam_mark": results.sitting_mark(e, sitting),
		"special_exam_mark": results.mark(e.get("special_exam_mark")),
		"final_mark": e.final_mark if e.result and e.final_mark is not None and e.result not in (results.NOT_ADMITTED, results.ABSENT) else None,
		"first_final_mark": e.first_final_mark if e.first_result else None,
		"writes_supplementary": bool(sitting),
		# "Supplementary" or "Special": the examination this student writes at the supplementary sitting
		"sitting": sitting,
		# the second examination is still to be written or published
		"sitting_open": bool(results.current_sitting(e, rules)),
		"special_reason": e.special_reason,
	}


def _out(doc, group: str) -> dict:
	rules = results.rules_for(doc)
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
		"entries": [_entry(e, rules) for e in (doc.entries if doc else [])],
		# the supplementary sitting, once the results are published and someone writes a second examination
		"supp_status": (doc.supp_status or ("Open" if any(results.current_sitting(e, rules) for e in doc.entries) and doc.status == "Published" else None)) if doc else None,
		# the CA closed before the examination, and with it who may write it
		"ca_closed": bool(doc and doc.get("ca_closed")),
		"ca_closed_on": str(doc.ca_closed_on) if doc and doc.get("ca_closed_on") else None,
		"exam_day": str(exam_day(group) or "") or None,
		"exam_marks_wait": bool(doc) and exam_marks_wait(doc),
		"ca_close_days": frappe.utils.cint(results.settings().get("ca_close_days")),
		"class_changes": _class_changes(doc),
		"supp_board_reference": doc.supp_board_reference if doc else None,
		# the second sitting's moderation and external review (Examination Settings, supp_moderation)
		"supp_moderation": supp_moderated(),
		"supp_return_note": doc.get("supp_return_note") if doc else None,
		"supp_trail": {
			"submitted_on": str(doc.supp_submitted_on) if doc and doc.get("supp_submitted_on") else None,
			"moderated_by": frappe.utils.get_fullname(doc.supp_moderated_by) if doc and doc.get("supp_moderated_by") else None,
			"moderated_on": str(doc.supp_moderated_on) if doc and doc.get("supp_moderated_on") else None,
			"published_on": str(doc.supp_published_on) if doc and doc.get("supp_published_on") else None,
		},
		"supp_examiner": supp_verdict_of(doc),
		"summary": results.summary(doc) if doc else None,
		# the external examiner's review of the moderated marks, for the board (educore.api.v1.external_examiners)
		"examiner": verdict_of(doc),
		"examiners": _examiners(g),
		"trail": {f: (str(doc.get(f)) if doc and doc.get(f) else None) for f in (
			"submitted_by", "submitted_on", "moderated_by", "moderated_on", "approved_by", "approved_on", "board_reference", "published_on")},
		"rules": _rules(doc),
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
	if not note and exam_marks_wait(doc) and any(results.mark(e.get("exam_mark")) is not None or e.get("absent") for e in given.values()):
		given = _close_first(doc, given)
	for entry in doc.entries:
		if entry.student not in given or entry.get("withdrawn"):
			continue
		e = given[entry.student]
		before = (entry.ca_mark, entry.exam_mark, entry.absent)
		# with a gradebook the CA comes from its scores, and once the CA is closed it stays; the department may
		# still adjust it when moderating
		if note or not (gradebook.uses_gradebook(doc) or doc.get("ca_closed")):
			entry.ca_mark = results.store(e.get("ca_mark"))
		entry.exam_mark = results.store(e.get("exam_mark"))
		entry.absent = 1 if e.get("absent") else 0
		if note and before != (entry.ca_mark, entry.exam_mark, entry.absent):
			entry.moderation_note = note
	results.work_out_sheet(doc)


def _close_first(doc, given: dict) -> dict:
	"""The examination came with the CA still open: the CA closes before any examination mark goes in, so who
	was admitted is decided by the CA alone; a student not admitted has no examination mark"""
	if not gradebook.uses_gradebook(doc):
		for entry in results.active(doc):
			if entry.student in given and "ca_mark" in given[entry.student]:
				entry.ca_mark = results.store(given[entry.student].get("ca_mark"))
	if not results.exam_only(results.rules_for(doc)):
		missing = [e.student_name or e.student for e in results.active(doc) if results.mark(e.ca_mark) is None]
		if missing:
			frappe.throw(_("The examination has been written, so the CA closes before the examination marks go in. CA still missing for: {0}").format(", ".join(missing)))
	close(doc, automatic=True)
	barred = {e.student for e in results.active(doc) if e.admission == results.NOT_ADMITTED}
	return {s: {**e, "exam_mark": None, "absent": 0} if s in barred else e for s, e in given.items()}


@frappe.whitelist(methods=["POST"])
def save_gradebook(group: str, assessments: list | str, scores: dict | str | None = None) -> dict:
	"""The lecturer's assessments for the module and the students' scores; the CA worked out from them"""
	if not _teaches(group):
		frappe.throw(_("You do not teach this class"), frappe.PermissionError)
	doc = _sheet(group, create=True)
	if doc.status != "Draft":
		frappe.throw(_("The marks are submitted; the department returns them if they need changing"))
	if doc.get("ca_closed"):
		frappe.throw(_("The CA is closed; the department reopens it if a score needs changing"))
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


@frappe.whitelist(methods=["GET"])
def external_scores(group: str, assessment_key: str) -> dict:
	"""The marks a connected system (KodeBook...) sent for the assessment's activity, scaled to it, for the lecturer to
	check and save (educore.learning.events)"""
	from educore.learning import events

	doc = _lecturer_draft(group)
	if doc.plan_status != gradebook.APPROVED:
		frappe.throw(_("Scores are entered once the Head of Department approves the assessment plan"))
	a = next((a for a in doc.assessments if a.assessment_key == assessment_key), None)
	if not a or not a.get("external_activity"):
		frappe.throw(_("The assessment is not linked to an activity in a connected system"))
	return events.scores_for(group, a.external_activity, a.out_of)


@frappe.whitelist(methods=["POST"])
def submit(group: str) -> dict:
	if not _teaches(group):
		frappe.throw(_("You do not teach this class"), frappe.PermissionError)
	doc = _sheet(group)
	if not doc or doc.status != "Draft":
		frappe.throw(_("Nothing to submit"))
	if gradebook.uses_gradebook(doc) and doc.plan_status != gradebook.APPROVED:
		frappe.throw(_("The assessment plan is not approved yet"))
	# the CA closes with the marks if the lecturer did not close it before the examination
	if not doc.get("ca_closed") and not results.ca_only(results.rules_for(doc)):
		results.close_ca(doc)
	results.work_out_sheet(doc)
	missing = [e.student_name or e.student for e in results.active(doc) if not e.result]
	if missing:
		frappe.throw(_("Marks still missing for: {0}").format(", ".join(missing)))
	# students who left the class leave the sheet with the submission (the sheet's history keeps their marks)
	left = {e.student for e in doc.entries if e.get("withdrawn")}
	if left:
		doc.set("entries", [e for e in doc.entries if e.student not in left])
		doc.set("scores", [s for s in doc.get("scores") or [] if s.student not in left])
	doc.update({"status": "Submitted", "submitted_by": frappe.session.user, "submitted_on": now_datetime(), "return_note": None})
	doc.save(ignore_permissions=True)
	doc.add_comment("Workflow", _("Marks submitted"))
	return {**_out(doc, group), "can_edit": False}


@frappe.whitelist(methods=["POST"])
def close_ca(group: str) -> dict:
	"""The lecturer closes the CA before the examination: who may write it is decided now, and the students see it"""
	doc = _lecturer_draft(group)
	if doc.get("ca_closed"):
		frappe.throw(_("The CA is already closed"))
	if gradebook.uses_gradebook(doc) and doc.plan_status != gradebook.APPROVED:
		frappe.throw(_("The assessment plan is not approved yet"))
	close(doc)
	return {**_out(doc, group), "can_edit": True}


def close(doc, automatic: bool = False):
	"""Close the CA, keep the sheet, and tell the students who may not write the examination"""
	results.close_ca(doc)
	doc.save(ignore_permissions=True)
	barred = [e for e in results.active(doc) if e.admission == results.NOT_ADMITTED]
	admitted = len(results.active(doc)) - len(barred)
	if automatic:
		doc.add_comment("Workflow", _("CA closed by the examination date: {0} of {1} students admitted to the examination").format(admitted, len(results.active(doc))))
	else:
		doc.add_comment("Workflow", _("CA closed: {0} of {1} students admitted to the examination").format(admitted, len(results.active(doc))))
	for entry in barred:
		notify.send(entry.student, "exam_not_admitted", doc, courses=doc.course, reason=entry.admission_reason)


def exam_day(group: str):
	"""The day of the class's main examination paper, once it is on an examination timetable"""
	day = frappe.db.sql(
		"""select min(p.exam_date) from `tabExamination Paper` p join `tabExamination Session` s on s.name = p.session
		where p.student_group = %s and s.kind = 'Main'""",
		group,
	)
	return day[0][0] if day and day[0][0] else None


def exam_marks_wait(doc) -> bool:
	"""Once the class's examination has come, its examination marks wait for the CA to close: who may write it
	is decided by the CA, not by the examination"""
	if doc.get("ca_closed") or not frappe.utils.cint(results.settings().get("ca_close_days")):
		return False
	if results.ca_only(results.rules_for(doc)):
		return False
	day = exam_day(doc.student_group)
	return bool(day and frappe.utils.getdate(day) <= frappe.utils.getdate())


@frappe.whitelist(methods=["POST"])
def reopen_ca(group: str, note: str) -> dict:
	"""The department reopens a closed CA (a score to correct), with the reason; admission is decided again"""
	if not (note or "").strip():
		frappe.throw(_("Say why the CA is reopened"))
	doc = _staff_sheet(group, approvals.holders(MODERATION), "Draft")
	_not_own(group)
	if not doc.get("ca_closed"):
		frappe.throw(_("The CA is not closed"))
	results.reopen_ca(doc)
	doc.save(ignore_permissions=True)
	doc.add_comment("Workflow", _("CA reopened: {0}").format(note.strip()))
	notifications.to_lecturers(group, _("CA reopened: {0}").format(group), [_("{0} has reopened the CA for {1}: {2}").format(frappe.utils.get_fullname(frappe.session.user), group, note.strip())], doc, page="gradebook")
	return sheet(group)


# --- the supplementary sitting (lecturer, then the examinations officer) -----------------------------


def _supp_sheet(group: str):
	if not _teaches(group):
		frappe.throw(_("You do not teach this class"), frappe.PermissionError)
	doc = _sheet(group)
	if not doc or doc.status != "Published" or doc.supp_status not in (None, "", "Open"):
		frappe.throw(_("The supplementary marks are not open for this class"))
	if not any(results.current_sitting(e) for e in doc.entries):
		frappe.throw(_("No student in this class writes a supplementary or special examination"))
	return doc


@frappe.whitelist(methods=["POST"])
def save_supplementary(group: str, entries: list | str) -> dict:
	"""The supplementary examination marks of the students who write it"""
	doc = _supp_sheet(group)
	given = {e.get("student"): e.get("supp_exam_mark") for e in (frappe.parse_json(entries) or [])}
	for entry in doc.entries:
		sitting = results.current_sitting(entry)
		if entry.student in given and sitting:
			value = results.mark(given[entry.student])
			if value is not None and not 0 <= value <= 100:
				frappe.throw(_("{0}: the supplementary mark must be between 0 and 100").format(entry.student_name))
			# the special or the supplementary examination, whichever the student writes now
			results.set_sitting_mark(entry, sitting, value)
	doc.supp_status = "Open"
	doc.save(ignore_permissions=True)
	return {**_out(doc, group), "can_edit": False}


@frappe.whitelist(methods=["POST"])
def submit_supplementary(group: str) -> dict:
	doc = _supp_sheet(group)
	missing = [e.student_name for e in doc.entries if results.current_sitting(e) and results.sitting_mark(e, results.current_sitting(e)) is None]
	if missing:
		frappe.throw(_("Supplementary marks still missing for: {0}").format(", ".join(missing)))
	doc.update({"supp_status": "Submitted", "supp_submitted_on": now_datetime(), "supp_return_note": None})
	doc.save(ignore_permissions=True)
	doc.add_comment("Workflow", _("Supplementary marks submitted"))
	return {**_out(doc, group), "can_edit": False}


def supp_moderated() -> bool:
	"""Second-sitting marks go through the department and the external examiner before the board (Examination
	Settings, supp_moderation); off, they go from the lecturer straight to the board"""
	return bool(frappe.utils.cint(results.rule(results.settings(), "supp_moderation")))


def supp_publishable() -> tuple[str, ...]:
	return ("Moderated",) if supp_moderated() else ("Submitted", "Moderated")


def _clear_supp_review(doc):
	doc.update({f: None for f in ("supp_moderated_by", "supp_moderated_on", "supp_examiner_verdict", "supp_examiner_report", "supp_examiner_by", "supp_examiner_on")})


@frappe.whitelist(methods=["POST"])
def moderate_supplementary(group: str, entries: list | str | None = None, note: str | None = None) -> dict:
	"""The department moderates the second-sitting marks, as it does the first: marks adjusted with the reason,
	then on to the external examiner and the board"""
	_require(approvals.holders(MODERATION))
	if not _in_scope(group):
		frappe.throw(_("This class is not in your department, faculty or campus"), frappe.PermissionError)
	_not_own(group)
	doc = _sheet(group)
	if not doc or doc.status != "Published" or doc.supp_status != "Submitted":
		frappe.throw(_("No supplementary marks are waiting for moderation"))
	if not supp_moderated():
		frappe.throw(_("The university does not moderate second sittings: the marks go to the examination board"))
	given = {e.get("student"): e.get("supp_exam_mark") for e in (frappe.parse_json(entries) or [])} if entries else {}
	changed = []
	for entry in doc.entries:
		sitting = results.current_sitting(entry)
		if not sitting or entry.student not in given:
			continue
		value = results.mark(given[entry.student])
		if value is None or not 0 <= value <= 100:
			frappe.throw(_("{0}: the mark must be between 0 and 100").format(entry.student_name))
		if value != results.sitting_mark(entry, sitting):
			results.set_sitting_mark(entry, sitting, value)
			changed.append(entry)
	if changed:
		if not (note or "").strip():
			frappe.throw(_("Give the reason for changing marks"))
		for entry in changed:
			entry.moderation_note = "; ".join(filter(None, [entry.moderation_note, _("Second sitting: {0}").format(note.strip())]))
	doc.update({"supp_status": "Moderated", "supp_moderated_by": frappe.session.user, "supp_moderated_on": now_datetime(), "supp_return_note": None})
	doc.save(ignore_permissions=True)
	doc.add_comment("Workflow", _("Supplementary marks moderated") + (f": {note.strip()}" if changed else ""))
	notifications.to_lecturers(
		group,
		_("Supplementary marks moderated: {0}").format(group),
		[_("The supplementary marks for {0} are moderated.").format(group) + (_(" Some marks were changed: {0}").format(note.strip()) if changed else "")],
		doc,
		by_email=bool(changed),
	)
	return sheet(group)


@frappe.whitelist(methods=["POST"])
def return_supplementary(group: str, note: str) -> dict:
	"""Back one step with a note: the department to the lecturer, the examinations office to the department"""
	if not (note or "").strip():
		frappe.throw(_("Say what needs changing"))
	if not _in_scope(group):
		frappe.throw(_("This class is not in your department, faculty or campus"), frappe.PermissionError)
	doc = _sheet(group)
	status = doc.supp_status if doc and doc.status == "Published" else None
	if status == "Submitted" and approvals.can(MODERATION) and supp_moderated():
		_not_own(group)
		doc.supp_status = "Open"
	elif status in supp_publishable() and approvals.can(RESULTS):
		doc.supp_status = "Submitted" if status == "Moderated" else "Open"
	else:
		frappe.throw(_("The supplementary marks cannot be returned from here"), frappe.PermissionError)
	# marks that change are reviewed again
	_clear_supp_review(doc)
	doc.supp_return_note = note.strip()
	doc.save(ignore_permissions=True)
	doc.add_comment("Workflow", _("Supplementary marks returned: {0}").format(note.strip()))
	if doc.supp_status == "Open":
		notifications.to_lecturers(
			group,
			_("Supplementary marks returned: {0}").format(group),
			[_("{0} has returned the supplementary marks for {1}: {2}").format(frappe.utils.get_fullname(frappe.session.user), group, note.strip()), _("Please correct them and submit them again.")],
			doc,
		)
	return sheet(group)


@frappe.whitelist(methods=["POST"])
def publish_supplementary(group: str, board_reference: str) -> dict:
	"""The supplementary results, approved by the examination board, to the students; standing follows"""
	_require(approvals.holders(RESULTS))
	if not _in_scope(group):
		frappe.throw(_("This class is not in your department, faculty or campus"), frappe.PermissionError)
	doc = _sheet(group)
	if not doc or doc.supp_status not in supp_publishable():
		frappe.throw(_("No supplementary marks are waiting to be published") if not doc or doc.supp_status != "Submitted" else _("The department moderates the supplementary marks first"))
	if not (board_reference or "").strip():
		frappe.throw(_("Give the examination board meeting that approved the results"))
	rules_, bands = results.rules_for(doc), results.grade_bands()
	published = [entry for entry in doc.entries if results.publish_sitting(entry, rules_, bands)]
	# a special examination in the supplementary band earns a supplementary (where the university allows it): the
	# sitting opens again for those students
	again = any(results.current_sitting(e, rules_) for e in doc.entries)
	doc.update({"supp_status": "Open" if again else "Published", "supp_board_reference": board_reference.strip(), "supp_published_on": now_datetime()})
	if again:
		# the next round is moderated and reviewed afresh; this one's review stays in the comments
		_clear_supp_review(doc)
	doc.save(ignore_permissions=True)
	doc.add_comment("Workflow", _("Supplementary results published: {0}").format(board_reference.strip()))
	results.update_standing([e.student for e in doc.entries], doc.academic_year)
	for entry in published:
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
	if not doc or doc.status != "Published" or doc.supp_status in ("Submitted", "Moderated", "Published"):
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
		"supp_moderation": supp_moderated(),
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
		"can_publish_supp": approvals.can(RESULTS) and status == "Published" and bool(doc and doc.supp_status in supp_publishable()),
		# the second sitting moderated by the department (someone who does not teach the class), as the first is
		"can_moderate_supp": approvals.can(MODERATION) and status == "Published" and bool(doc and doc.supp_status == "Submitted") and supp_moderated() and not teaching,
		"can_return_supp": status == "Published"
		and bool(doc)
		and (
			(approvals.can(MODERATION) and doc.supp_status == "Submitted" and supp_moderated() and not teaching)
			or (approvals.can(RESULTS) and doc.supp_status in supp_publishable())
		),
		"can_grant_special": _has(EXAM_ROLES) and status == "Published" and bool(doc) and doc.supp_status not in ("Submitted", "Moderated", "Published"),
		# a closed CA reopened by the department, while the marks are with the lecturer
		"can_reopen_ca": approvals.can(MODERATION) and status == "Draft" and bool(doc and doc.get("ca_closed")) and not teaching,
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
	for field in PERCENT_FIELDS:
		if not 0 <= flt(s.get(field)) <= 100:
			frappe.throw(_("{0} must be between 0 and 100").format(s.meta.get_label(field)))
	if flt(s.supplementary_from) > flt(s.pass_mark):
		frappe.throw(_("The supplementary band starts below the pass mark"))
	if s.rounding and s.rounding not in results.ROUNDING:
		frappe.throw(_("Choose how final marks are rounded"))
	if frappe.utils.cint(s.remark_days) < 0:
		frappe.throw(_("The days to ask for a re-mark cannot be negative"))
	if frappe.utils.cint(s.ca_close_days) < 0:
		frappe.throw(_("The days before the examination cannot be negative"))
	if s.grading_scale and not frappe.db.exists("Grading Scale", {"name": s.grading_scale, "docstatus": 1}):
		frappe.throw(_("Choose a grading scale"))
	_set_classification(s, data)
	s.save(ignore_permissions=True)
	return rules()


def _set_classification(s, data: dict):
	"""How awards are classified: the measure, the years and fails that count, the classes and the grade points"""
	from educore.academics import classification

	for field in ("award_measure", "award_years"):
		s.set(field, s.get(field) or results.DEFAULTS[field])
	if s.award_measure not in (classification.AVERAGE, classification.GPA):
		frappe.throw(_("Choose how awards are classified"))
	if s.award_years not in (classification.ALL_YEARS, classification.FINAL_YEAR):
		frappe.throw(_("Choose the years that count towards the award"))
	if "award_bands" in data:
		bands, names = [], set()
		for b in data.get("award_bands") or []:
			name = (b.get("class_name") or "").strip()
			if not name:
				continue
			if name.lower() in names:
				frappe.throw(_("The class {0} is listed twice").format(name))
			names.add(name.lower())
			if flt(b.get("lowest")) < 0:
				frappe.throw(_("The class {0} cannot start below 0").format(name))
			bands.append({"class_name": name, "lowest": flt(b.get("lowest"))})
		s.set("award_bands", sorted(bands, key=lambda b: -b["lowest"]))
	if "grade_points" in data:
		points, grades = [], set()
		for p in data.get("grade_points") or []:
			grade = (p.get("grade") or "").strip()
			if not grade:
				continue
			if grade in grades:
				frappe.throw(_("The grade {0} is listed twice").format(grade))
			grades.add(grade)
			if flt(p.get("points")) < 0:
				frappe.throw(_("Grade points cannot be negative"))
			points.append({"grade": grade, "points": flt(p.get("points"))})
		s.set("grade_points", points)
	if s.award_measure == classification.GPA and s.get("award_bands") and not s.get("grade_points"):
		frappe.throw(_("Give each grade its points to classify by GPA"))
	if s.award_measure == classification.AVERAGE:
		for b in s.get("award_bands") or []:
			if flt(b.lowest) > 100:
				frappe.throw(_("The class {0} starts above 100").format(b.class_name))


# --- a module's own assessment scheme (the faculty) ---------------------------------------------------

#: who sets a module's own CA weight, admission CA and sub-minimum: the faculty's dean, and the Registrar
SCHEME_ROLES = ("Dean", "Registrar")


@frappe.whitelist(methods=["GET"])
def course_schemes() -> dict:
	"""The modules in this person's scope, each with its own scheme if it has one (the rest follow the university's)"""
	_require(_readers())
	courses = _courses()
	own = {
		c.name: c
		for c in frappe.get_all(
			"Course",
			filters={"name": ("in", list(courses) or [""]), "educore_own_scheme": 1},
			fields=["name", "educore_ca_weight as ca_weight", "educore_exam_admission_ca as exam_admission_ca", "educore_exam_subminimum as exam_subminimum"],
		)
	}
	return {
		"courses": [
			{"course": name, "course_name": c.course_name, "code": c.code, "own": name in own, **({f: own[name][f] for f in results.SCHEME_FIELDS} if name in own else {})}
			for name, c in sorted(courses.items(), key=lambda kv: kv[1].code or kv[0])
		],
		"can_edit": _has(SCHEME_ROLES),
	}


@frappe.whitelist(methods=["POST"])
def save_course_scheme(course: str, own: bool | int | str, ca_weight=None, exam_admission_ca=None, exam_subminimum=None) -> dict:
	"""A module's own scheme, or back to the university's; a mark sheet takes it while its marks are with the lecturer"""
	_require(SCHEME_ROLES, _("A module's assessment scheme is set by its faculty's dean or the Registrar"))
	if course not in _courses():
		frappe.throw(_("This module is not in your faculty"), frappe.PermissionError)
	own = frappe.utils.cint(own) if not isinstance(own, str) else own.lower() in ("1", "true", "yes")
	values = {"educore_own_scheme": 1 if own else 0}
	for field, value in (("ca_weight", ca_weight), ("exam_admission_ca", exam_admission_ca), ("exam_subminimum", exam_subminimum)):
		number = flt(value) if own else 0
		if own and not 0 <= number <= 100:
			frappe.throw(_("{0} must be between 0 and 100").format(frappe.get_meta("Mark Sheet").get_label(field)))
		values[f"educore_{field}"] = number
	frappe.db.set_value("Course", course, values)
	frappe.get_doc("Course", course).add_comment(
		"Info", _("Assessment scheme: {0}").format(
			_("CA {0}%, admission CA {1}, examination sub-minimum {2}").format(*(f"{flt(values[f'educore_{f}']):g}" for f in results.SCHEME_FIELDS))
			if own else _("the university's")
		)
	)
	# the classes whose marks are still with the lecturer take it now
	for name in frappe.get_all("Mark Sheet", filters={"course": course, "status": "Draft"}, pluck="name"):
		doc = frappe.get_doc("Mark Sheet", name)
		results.work_out_sheet(doc)
		doc.save(ignore_permissions=True)
	return course_schemes()


# --- the student --------------------------------------------------------------------------------------


@frappe.whitelist(methods=["GET"])
def my_results() -> dict:
	"""The signed-in student's published results, by year"""
	student = frappe.db.get_value("Student", {"user": frappe.session.user}, "name")
	if not student:
		frappe.throw(_("This page is for students."), frappe.PermissionError)
	return {"results": results.published_of(student)}
