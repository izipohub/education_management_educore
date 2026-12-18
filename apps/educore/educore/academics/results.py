"""Course results: from the marks on a class's mark sheet to the final mark, grade and result, and from published
results to the student's academic standing.

The rules are the university's (Examination Settings, set by the Registrar): the continuous assessment (CA) weight,
the CA a student needs to be admitted to the examination, the examination mark a student needs whatever their CA
(the sub-minimum; 0: none), how a final mark is rounded, the pass mark, the band below it that allows a
supplementary examination, the cap on a supplementary pass, whether a special examination in the supplementary band
earns a supplementary, the grading scale (Education's Grading Scale), and the share of a year's credits failed that
puts a student on probation. Nothing here is one university's: every rule is a setting with a default.

A module may have its own CA weight, admission CA and sub-minimum (set by the faculty on the course): a CA weight of
100 makes it a CA-only module (no examination, pass or fail), 0 an examination-only one (no admission). The mark
sheet keeps the module's scheme from when the marks were with the lecturer, so a later change does not move
results under the examination board.

A mark sheet moves Draft (the lecturer enters marks) → Submitted → Moderated (the department) → Approved (the
examination board) → Published (students see it; standing is set). See educore.api.v1.examinations.
"""

from decimal import ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal

import frappe
from frappe import _
from frappe.utils import cint, flt

#: Examination Settings: the defaults, written once if the site has never had a value
DEFAULTS = {
	"ca_weight": 50,
	"exam_admission_ca": 40,
	"exam_subminimum": 0,
	"rounding": "Half up",
	"pass_mark": 50,
	"supplementary_from": 45,
	"supplementary_cap": 50,
	"supplementary_after_special": 1,
	"attendance_bars_exam": 0,
	"remark_days": 10,
	"ca_close_days": 3,
	"supp_moderation": 1,
	"award_measure": "Average mark",
	"award_years": "All years",
	"award_counts_fails": 0,
	"recognition_cap": 50,
	"probation_share": 50,
	"min_attendance": 0,
	"students_see_scores": 1,
}
#: how a final mark is rounded: to a whole mark, .5 up (most universities); to a whole mark, .5 to the even
#: mark (banker's rounding); or kept to one decimal, .05 up
HALF_UP, HALF_EVEN, ONE_DECIMAL = "Half up", "Half to even", "One decimal"
ROUNDING = (HALF_UP, HALF_EVEN, ONE_DECIMAL)
#: the scheme a module may set for itself (Course), kept on its mark sheet
SCHEME_FIELDS = ("ca_weight", "exam_admission_ca", "exam_subminimum")
#: the examinations written after the main one
SPECIAL, SUPP_SITTING = "Special", "Supplementary"
#: the university's grading scale until it loads its own (grade, lowest final mark)
DEFAULT_SCALE = ("EduCore Standard", (("A+", 80), ("A", 70), ("B", 60), ("C", 50), ("D", 40), ("E", 0)))

PASS, SUPPLEMENTARY, FAIL, NOT_ADMITTED, ABSENT = "Pass", "Supplementary", "Fail", "Not admitted", "Absent"
#: results that do not earn the course's credits
NOT_PASSED = (SUPPLEMENTARY, FAIL, NOT_ADMITTED, ABSENT)
#: academic standing this module sets; others (On hold, Excluded) are set by hand and left alone
AUTOMATIC_STANDING = ("Good standing", "Probation")


def ensure_defaults():
	"""From every migrate: the defaults for anything never set, and a grading scale to start from"""
	stored = set(frappe.db.sql_list("select field from `tabSingles` where doctype = 'Examination Settings'"))
	if not frappe.db.get_global("educore_award_classes_seeded"):
		# the first time: classes and grade points to start from (educore.academics.classification). A flag, not a
		# stored field: installing the DocType writes its field defaults, so "never set" cannot tell
		from educore.academics import classification

		classification.seed()
		frappe.db.set_global("educore_award_classes_seeded", 1)
	for field, value in DEFAULTS.items():
		if field not in stored:
			frappe.db.set_single_value("Examination Settings", field, value)
	name, intervals = DEFAULT_SCALE
	if not frappe.db.exists("Grading Scale", name):
		scale = frappe.get_doc(
			{
				"doctype": "Grading Scale",
				"grading_scale_name": name,
				"description": _("A starting scale; load the university's own"),
				"intervals": [{"grade_code": g, "threshold": t} for g, t in intervals],
			}
		).insert(ignore_permissions=True)
		scale.submit()
	if not frappe.db.get_single_value("Examination Settings", "grading_scale"):
		frappe.db.set_single_value("Examination Settings", "grading_scale", name)


def settings():
	return frappe.get_cached_doc("Examination Settings")


def grade_bands() -> list[tuple[str, float]]:
	"""(grade, lowest final mark), highest first"""
	scale = settings().grading_scale
	if not scale:
		return []
	rows = frappe.get_all("Grading Scale Interval", filters={"parent": scale}, fields=["grade_code", "threshold"])
	return sorted(((r.grade_code, flt(r.threshold)) for r in rows), key=lambda r: -r[1])


def grade_for(final: float, bands: list[tuple[str, float]]) -> str | None:
	return next((grade for grade, lowest in bands if final >= lowest), None)


def mark(value) -> float | None:
	"""A mark as entered (kept as text so that "not entered" stays empty): the number, or None"""
	if value is None or str(value).strip() == "":
		return None
	return flt(value)


def store(value) -> str | None:
	"""A mark to keep: one decimal, or empty"""
	number = mark(value)
	return None if number is None else f"{flt(number, 1):g}"


def rule(rules, field: str, default=None):
	"""A rule from Examination Settings or a mark sheet's rules, its default when never set"""
	value = rules.get(field)
	return DEFAULTS.get(field, default) if value is None or value == "" else value


def rules_for(doc=None):
	"""The rules a mark sheet is worked out with: the university's, with the module's own scheme where it has one"""
	s = settings()
	rules = frappe._dict({f: s.get(f) for f in DEFAULTS})
	if doc is not None and doc.get("own_scheme"):
		rules.update({f: flt(doc.get(f)) for f in SCHEME_FIELDS})
	return rules


def scheme_of(course: str) -> dict | None:
	"""The module's own CA weight, admission CA and sub-minimum, if the faculty set them"""
	row = frappe.db.get_value(
		"Course", course, ["educore_own_scheme", "educore_ca_weight", "educore_exam_admission_ca", "educore_exam_subminimum"], as_dict=True
	)
	if not row or not row.educore_own_scheme:
		return None
	return {"ca_weight": flt(row.educore_ca_weight), "exam_admission_ca": flt(row.educore_exam_admission_ca), "exam_subminimum": flt(row.educore_exam_subminimum)}


def keep_scheme(doc):
	"""While the marks are with the lecturer, the sheet follows the module's scheme; after that it keeps it"""
	if doc.get("status") not in (None, "", "Draft"):
		return
	scheme = scheme_of(doc.course) if doc.get("course") else None
	doc.own_scheme = 1 if scheme else 0
	for field in SCHEME_FIELDS:
		doc.set(field, scheme[field] if scheme else None)


def ca_only(rules) -> bool:
	return flt(rule(rules, "ca_weight")) >= 100


def exam_only(rules) -> bool:
	return flt(rule(rules, "ca_weight")) <= 0


def final_of(ca: float | None, exam: float | None, rules) -> float:
	"""The final mark: CA and examination by the CA weight, rounded as the university rounds (worked out in
	decimals, so that 44.5 is 44.5 and not 44.4999...)"""
	weight = Decimal(str(flt(rule(rules, "ca_weight"))))
	raw = (Decimal(str(flt(ca))) * weight + Decimal(str(flt(exam))) * (100 - weight)) / 100
	rounding = rule(rules, "rounding")
	if rounding == ONE_DECIMAL:
		return float(raw.quantize(Decimal("0.1"), ROUND_HALF_UP))
	return int(raw.quantize(Decimal("1"), ROUND_HALF_EVEN if rounding == HALF_EVEN else ROUND_HALF_UP))


def _below_pass(rules) -> float:
	"""The highest final mark that is not a pass"""
	return flt(rule(rules, "pass_mark")) - (0.1 if rule(rules, "rounding") == ONE_DECIMAL else 1)


def work_out(entry, rules=None, bands=None):
	"""An entry's final mark, grade and result from its marks (nothing while marks are missing)"""
	rules = rules or settings()
	bands = bands if bands is not None else grade_bands()
	entry.final_mark = entry.grade = entry.result = None
	ca = mark(entry.ca_mark)
	if ca_only(rules):
		# a CA-only module: the CA is the final mark, pass or fail (there is no examination to write again)
		if ca is None:
			return
		final = final_of(ca, 0, rules)
		entry.final_mark, entry.grade = final, grade_for(final, bands)
		entry.result = PASS if final >= flt(rule(rules, "pass_mark")) else FAIL
		return
	if not exam_only(rules):
		if ca is None:
			return
		# admission decided when the CA was closed (with attendance, where the university counts it), else the CA
		if entry.get("admission") == NOT_ADMITTED or (entry.get("admission") != "Admitted" and ca < flt(rule(rules, "exam_admission_ca"))):
			entry.result = NOT_ADMITTED
			return
	elif entry.get("admission") == NOT_ADMITTED:
		entry.result = NOT_ADMITTED
		return
	if entry.absent:
		entry.result = ABSENT
		return
	exam = mark(entry.exam_mark)
	if exam is None:
		return
	final = final_of(ca, exam, rules)
	if exam < flt(rule(rules, "exam_subminimum")):
		# below the examination sub-minimum: not a pass whatever the CA; recorded below the pass mark
		final = min(final, _below_pass(rules))
		entry.result = SUPPLEMENTARY if final >= flt(rule(rules, "supplementary_from")) else FAIL
	elif final >= flt(rule(rules, "pass_mark")):
		entry.result = PASS
	elif final >= flt(rule(rules, "supplementary_from")):
		entry.result = SUPPLEMENTARY
	else:
		entry.result = FAIL
	entry.final_mark = final
	entry.grade = grade_for(final, bands)


def check_marks(entry):
	for label, value in (
		(_("Continuous assessment"), mark(entry.ca_mark)),
		(_("Examination"), mark(entry.exam_mark)),
		(_("Special examination"), mark(entry.get("special_exam_mark"))),
		(_("Supplementary examination"), mark(entry.get("supp_exam_mark"))),
	):
		if value is not None and not 0 <= value <= 100:
			frappe.throw(_("{0}: {1} must be between 0 and 100").format(entry.student_name or entry.student, label))


def active(doc) -> list:
	"""The sheet's students still in the class (a student who left keeps their row, without a result, until the
	marks are submitted)"""
	return [e for e in doc.entries if not e.get("withdrawn")]


def work_out_sheet(doc):
	keep_scheme(doc)
	rules, bands = rules_for(doc), grade_bands()
	for entry in doc.entries:
		check_marks(entry)
		if entry.get("withdrawn"):
			entry.final_mark = entry.grade = entry.result = None
			continue
		work_out_entry(entry, rules, bands)


def summary(doc) -> dict:
	"""How the class did: results counted, average final mark, pass rate"""
	counts = {r: 0 for r in (PASS, SUPPLEMENTARY, FAIL, NOT_ADMITTED, ABSENT)}
	finals = []
	entries = active(doc)
	for e in entries:
		if e.result:
			counts[e.result] += 1
		# a final mark only where one was worked out (the column reads back 0 for an absence)
		if e.result in (PASS, SUPPLEMENTARY, FAIL):
			finals.append(flt(e.final_mark))
	decided = sum(counts.values())
	return {
		"counts": counts,
		"average": round(sum(finals) / len(finals), 1) if finals else None,
		"pass_rate": round(100 * counts[PASS] / decided) if decided else None,
		"complete": decided == len(entries) and bool(entries),
	}


# --- examination admission ------------------------------------------------------------------------------


def admission_of(entry, rules, attendance: dict[str, int | None] | None = None) -> tuple[str, str | None]:
	"""Whether the student may write the examination, decided when the CA closes: the CA the university (or the
	module) asks for, and the attendance where the university bars on it. An examination-only module admits on
	attendance alone; a CA-only module has no examination."""
	if not exam_only(rules) and flt(mark(entry.ca_mark)) < flt(rule(rules, "exam_admission_ca")):
		return NOT_ADMITTED, _("CA {0} below the {1} needed").format(f"{flt(mark(entry.ca_mark)):g}", f"{flt(rule(rules, 'exam_admission_ca')):g}")
	least = flt(rule(rules, "min_attendance"))
	rate = (attendance or {}).get(entry.student)
	if cint(rule(rules, "attendance_bars_exam")) and least and rate is not None and rate < least:
		return NOT_ADMITTED, _("Attendance {0}% below the {1}% needed").format(rate, f"{least:g}")
	return "Admitted", None


def close_ca(doc):
	"""The CA closed before the examination: every student's CA in, admission decided and kept on the sheet"""
	keep_scheme(doc)
	rules = rules_for(doc)
	if ca_only(rules):
		frappe.throw(_("This module is assessed by CA only: there is no examination to admit to"))
	if not exam_only(rules):
		missing = [e.student_name or e.student for e in active(doc) if mark(e.ca_mark) is None]
		if missing:
			frappe.throw(_("CA still missing for: {0}").format(", ".join(missing)))
	attendance = None
	if cint(rule(rules, "attendance_bars_exam")) and flt(rule(rules, "min_attendance")):
		from educore.academics.attendance import summary as attendance_summary

		attendance = {r["student"]: r["rate"] for r in attendance_summary(doc.student_group)["students"]}
	for entry in active(doc):
		entry.admission, entry.admission_reason = admission_of(entry, rules, attendance)
	doc.update({"ca_closed": 1, "ca_closed_by": frappe.session.user, "ca_closed_on": frappe.utils.now_datetime()})
	work_out_sheet(doc)


def reopen_ca(doc):
	doc.update({"ca_closed": 0, "ca_closed_by": None, "ca_closed_on": None})
	for entry in doc.entries:
		entry.admission = entry.admission_reason = None
	work_out_sheet(doc)


# --- the second sittings: special and supplementary examinations --------------------------------------


def work_out_entry(entry, rules=None, bands=None, through: str | None = None):
	"""An entry's result from its marks, sitting by sitting: the main examination, then a special examination in
	its place (for an absence the examinations office accepted), then a supplementary examination. Only the
	sittings already published count, and the one being published (through); the first attempt is kept."""
	rules = rules or settings()
	bands = bands if bands is not None else grade_bands()
	published = entry.get("published_sitting") or None
	work_out(entry, rules, bands)
	entry.first_result = entry.first_final_mark = None
	main = (entry.result, entry.final_mark)
	if entry.get("special_granted") and entry.result == ABSENT and (published or through):
		special = mark(entry.get("special_exam_mark"))
		if special is not None:
			# a special stands as the first attempt: the normal rules, no cap
			sitting = frappe._dict(ca_mark=entry.ca_mark, exam_mark=special, absent=0, admission=entry.get("admission"))
			work_out(sitting, rules, bands)
			entry.first_result, entry.first_final_mark = main
			entry.final_mark, entry.grade, entry.result = sitting.final_mark, sitting.grade, sitting.result
	if published == SUPP_SITTING or through == SUPP_SITTING:
		_supplementary(entry, rules, bands, main)


def _supplementary(entry, rules, bands, main):
	"""A supplementary sitting: the supplementary mark in place of the examination, the CA still counting; a pass
	(the sub-minimum met) is recorded at the university's cap at most, anything else is a fail"""
	supp = mark(entry.get("supp_exam_mark"))
	if supp is None or entry.result != SUPPLEMENTARY:
		return
	final = final_of(mark(entry.ca_mark), supp, rules)
	if final >= flt(rule(rules, "pass_mark")) and supp >= flt(rule(rules, "exam_subminimum")):
		final = min(final, flt(rule(rules, "supplementary_cap")) or flt(rule(rules, "pass_mark")))
		entry.result = PASS
	else:
		final = min(final, _below_pass(rules))
		entry.result = FAIL
	if not entry.first_result:
		entry.first_result, entry.first_final_mark = main
	entry.final_mark = final
	entry.grade = grade_for(final, bands)


def current_sitting(entry, rules=None) -> str | None:
	"""The second examination the student writes now, its result not yet published: a special examination for an
	accepted absence, or a supplementary examination for a result in the supplementary band (also after a special,
	where the university allows it)"""
	published = entry.get("published_sitting") or None
	if entry.get("special_granted") and not published and entry.result == ABSENT:
		return SPECIAL
	if published == SUPP_SITTING or entry.result != SUPPLEMENTARY:
		return None
	if published == SPECIAL and not cint(rule(rules or settings(), "supplementary_after_special")):
		return None
	return SUPP_SITTING


def second_sitting(entry, rules=None) -> str | None:
	"""Which examination the student writes at the supplementary sitting now, else the last one they wrote"""
	return current_sitting(entry, rules) or entry.get("published_sitting") or None


def sitting_mark(entry, sitting: str | None):
	return mark(entry.get("special_exam_mark") if sitting == SPECIAL else entry.get("supp_exam_mark")) if sitting else None


def set_sitting_mark(entry, sitting: str, value):
	setattr(entry, "special_exam_mark" if sitting == SPECIAL else "supp_exam_mark", store(value))


def publish_sitting(entry, rules=None, bands=None) -> str | None:
	"""The current sitting's result worked out and published; returns the sitting"""
	sitting = current_sitting(entry, rules)
	if not sitting or sitting_mark(entry, sitting) is None:
		return None
	work_out_entry(entry, rules, bands, through=sitting)
	entry.published_sitting = sitting
	return sitting


def writes_supplementary(entry) -> bool:
	return current_sitting(entry) == SUPP_SITTING or entry.get("published_sitting") == SUPP_SITTING


def writes_special(entry) -> bool:
	"""Absent from the examination with a valid reason: a special examination, granted by the examinations office"""
	return bool(entry.special_granted) and (entry.result == ABSENT or entry.first_result == ABSENT)


# --- standing -----------------------------------------------------------------------------------------


def update_standing(students: list[str], academic_year: str):
	"""From a year's published results: probation when the share of credits failed reaches the university's line,
	good standing otherwise. A standing set by hand (On hold, Excluded) is left alone."""
	from educore.registration.rules import credits

	share = flt(settings().probation_share) or 50
	for student in set(students):
		if frappe.db.get_value("Student", student, "educore_academic_standing") not in (*AUTOMATIC_STANDING, None, ""):
			continue
		rows = frappe.db.sql(
			"""select ms.course, e.result from `tabMark Sheet Entry` e
			join `tabMark Sheet` ms on ms.name = e.parent
			where ms.status = 'Published' and ms.academic_year = %s and e.student = %s""",
			(academic_year, student),
			as_dict=True,
		)
		total = sum(credits(r.course, student) for r in rows)
		failed = sum(credits(r.course, student) for r in rows if r.result in NOT_PASSED)
		if not total:
			continue
		probation = 100 * failed / total >= share
		frappe.db.set_value(
			"Student",
			student,
			{
				"educore_academic_standing": "Probation" if probation else "Good standing",
				"educore_standing_note": _("From the {0} results: {1} of {2} credits not passed").format(academic_year, failed, total)
				if failed
				else None,
			},
		)


def published_of(student: str) -> list[dict]:
	"""The student's published results, newest year first: final mark (none when not admitted or absent), grade,
	result and the course's credits"""
	from educore.registration.rules import credits

	rows = frappe.db.sql(
		"""select ms.academic_year, ms.course, ms.student_group, e.final_mark, e.grade, e.result, ms.published_on
		from `tabMark Sheet Entry` e join `tabMark Sheet` ms on ms.name = e.parent
		where ms.status = 'Published' and e.student = %s order by ms.academic_year desc, ms.course""",
		student,
		as_dict=True,
	)
	# results recognised without a class mark sheet (educore.academics.recognition)
	from educore.academics import recognition

	for r in recognition.approved(student):
		rows.append(
			frappe._dict(
				academic_year=r.academic_year or "",
				course=r.course,
				student_group=None,
				final_mark=r.final_mark,
				grade=r.grade,
				result=r.result,
				published_on=None,
				recognised=r.kind,
				from_institution=r.from_institution,
			)
		)
	rows.sort(key=lambda r: r.course)
	rows.sort(key=lambda r: r.academic_year or "", reverse=True)
	for r in rows:
		r["code"] = frappe.db.get_value("Course", r.course, "educore_course_code")
		r["credits"] = credits(r.course, student)
		r["published_on"] = str(r.published_on) if r.published_on else None
		if r.result in (NOT_ADMITTED, ABSENT):
			r["final_mark"] = None
	return rows
