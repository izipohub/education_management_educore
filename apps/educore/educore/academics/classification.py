"""The classification of an award and the grade point average, as each university sets them (Examination Settings).

A university classifies by the credit-weighted average final mark, or by the grade point average (GPA) from the
points it gives each grade. It chooses the years that count (every year of the programme, or only the final year
of study) and whether failed attempts count (as in a cumulative GPA) or only each module's passing result. Its
classes are bands of that measure (e.g. With distinction from 75, With merit from 65, Pass); with no classes,
awards are not classified.

What counts: the published results of the modules on the student's programme curriculum, and earlier results
loaded with a mark (educore.academics.recognition). Exemptions and credit transfers carry no mark and count only
towards the credits, never the average.

The classification is worked out live while the student studies, and kept on the Student when the Registrar
confirms completion (educore.academics.graduation), so a later change of rules does not change an award made.
"""

import frappe
from frappe import _
from frappe.utils import flt

from educore.academics import results

AVERAGE, GPA = "Average mark", "GPA"
ALL_YEARS, FINAL_YEAR = "All years", "Final year"
#: where a university starts: change them in Examination Settings
DEFAULT_BANDS = (("With distinction", 75), ("With merit", 65), ("Pass", 0))
DEFAULT_POINTS = (("A+", 4.0), ("A", 3.5), ("B", 3.0), ("C", 2.0), ("D", 1.0), ("E", 0.0))


def seed():
	"""Classes and grade points to start from, the first time"""
	for field, doctype, rows, keys in (
		("award_bands", "Award Class Band", DEFAULT_BANDS, ("class_name", "lowest")),
		("grade_points", "Grade Point Value", DEFAULT_POINTS, ("grade", "points")),
	):
		if frappe.db.count(doctype, {"parent": "Examination Settings", "parentfield": field}):
			continue
		for i, row in enumerate(rows, start=1):
			frappe.get_doc(
				{"doctype": doctype, "parent": "Examination Settings", "parenttype": "Examination Settings", "parentfield": field, "idx": i, **dict(zip(keys, row, strict=True))}
			).db_insert()
	frappe.clear_document_cache("Examination Settings", "Examination Settings")


def rules() -> dict:
	s = results.settings()
	return {
		"measure": results.rule(s, "award_measure"),
		"years": results.rule(s, "award_years"),
		"counts_fails": bool(frappe.utils.cint(results.rule(s, "award_counts_fails"))),
		"bands": sorted(((b.class_name, flt(b.lowest)) for b in s.get("award_bands") or []), key=lambda b: -b[1]),
		"points": {p.grade: flt(p.points) for p in s.get("grade_points") or []},
	}


def _attempts(student: str) -> list[dict]:
	"""Every published result with a mark: the mark sheets' (the last sitting's mark) and earlier results'"""
	from educore.academics import recognition

	rows = frappe.db.sql(
		"""select ms.course, ms.academic_year, e.final_mark, e.grade, e.result
		from `tabMark Sheet Entry` e join `tabMark Sheet` ms on ms.name = e.parent
		where ms.status = 'Published' and e.student = %s and e.final_mark is not null
		order by ms.academic_year asc, ms.published_on asc""",
		student,
		as_dict=True,
	)
	earlier = [
		frappe._dict(course=r.course, academic_year=r.academic_year, final_mark=r.final_mark, grade=r.grade, result=r.result)
		for r in recognition.approved(student)
		if r.kind == recognition.EARLIER and r.final_mark is not None
	]
	return sorted([*earlier, *rows], key=lambda r: r.academic_year or "")


def work_out(student: str, program: str | None = None) -> dict | None:
	"""The student's average mark, GPA and class on their programme so far; None without a programme"""
	from educore.academics.graduation import latest_programme
	from educore.registration import rules as registration

	program = program or (latest_programme(student) or {}).get("program")
	if not program:
		return None
	r = rules()
	curriculum = {c["course"]: c for c in registration.curriculum(program, student)}
	final_year = max((c["year"] for c in curriculum.values()), default=1)
	counted: dict[str, list] = {}
	for a in _attempts(student):
		c = curriculum.get(a.course)
		if not c or (r["years"] == FINAL_YEAR and c["year"] != final_year):
			continue
		if r["counts_fails"]:
			counted.setdefault(a.course, []).append(a)
		elif a.result == results.PASS:
			# the module's passing result (a pass stands; a later attempt does not replace it)
			counted.setdefault(a.course, [a])
	weighted_marks = weighted_points = credits = points_credits = 0.0
	for course, attempts in counted.items():
		weight = flt(curriculum[course]["credits"]) or 1
		for a in attempts:
			weighted_marks += flt(a.final_mark) * weight
			credits += weight
			if a.grade in r["points"]:
				weighted_points += r["points"][a.grade] * weight
				points_credits += weight
	average = flt(weighted_marks / credits, 1) if credits else None
	gpa = flt(weighted_points / points_credits, 2) if points_credits else None
	value = gpa if r["measure"] == GPA else average
	return {
		"measure": r["measure"],
		"years": r["years"],
		"average": average,
		"gpa": gpa,
		"value": value,
		"modules": len(counted),
		"credits_counted": int(credits),
		"classification": classify(value, r["bands"]),
	}


def classify(value, bands) -> str | None:
	if value is None:
		return None
	return next((name for name, lowest in bands if flt(value) >= lowest), None)


def describe(award: dict | None) -> str:
	"""One line for a record: "With merit (average 68.4)" """
	if not award or award.get("value") is None:
		return ""
	measure = _("GPA {0}").format(f"{award['value']:.2f}") if award["measure"] == GPA else _("average {0}").format(f"{award['value']:g}")
	return f"{award['classification']} ({measure})" if award.get("classification") else measure


def keep(student: str):
	"""The classification at completion, kept on the Student"""
	award = work_out(student, frappe.db.get_value("Student", student, "educore_completed_programme"))
	frappe.db.set_value(
		"Student",
		student,
		{"educore_award_class": (award or {}).get("classification"), "educore_award_value": describe(award) or None},
	)
	return award


def kept(student: str) -> dict:
	"""The classification kept at completion"""
	cls, value = frappe.db.get_value("Student", student, ["educore_award_class", "educore_award_value"]) or (None, None)
	return {"classification": cls, "summary": value}
