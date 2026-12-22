"""Returns and claims for outside bodies, as Excel or CSV files.

- Sponsor claim and progress: for one sponsor (NSFAF, NTA, a bursary, an employer) and academic year, each student
  it pays for, with what it was invoiced and still owes, and the student's academic progress (credits registered
  and passed in the year's published results), as NSFAF asks for continued funding.
- NQA return: for the year, each programme with its accreditation by the Namibia Qualifications Authority, the
  students enrolled (women, men, new entrants) and completions confirmed by the Senate.
- NTA return: learner by learner, the students on programmes accredited by the Namibia Training Authority, with
  their enrolment, progress and completion.

The columns are the ones these bodies are known to ask for. They have not been confirmed against the bodies'
current templates: each report's columns (which, in what order, under what heading) are kept in a Return Layout,
changed on the Returns screen by the office that submits it, from the fields EduCore holds for that report.
Identity numbers stay text, so leading zeros are kept.
"""

import csv
import datetime
import io

import frappe
from frappe import _
from frappe.utils import flt, getdate
from educore.institution import money
from educore.institution import framework

LAYOUT = "Return Layout"
FINANCE = ("Bursar", "Finance Officer", "Student Fees Officer", "Financial Aid Officer")
QUALITY = ("Quality Assurance Officer", "Registrar")
# the regulators, by the words that name them in an accreditation's body (Institution Settings)
QUALIFICATIONS, TRAINING = "qualifications_regulator", "training_regulator"

#: report: title, who makes it, its parameters, the fields it can show (key: heading), its default columns
STUDENT_FIELDS = {
	"student_number": "Student number",
	"surname": "Surname",
	"first_names": "First names",
	"national_id": "ID or passport number",
	"gender": "Gender",
	"date_of_birth": "Date of birth",
	"nationality": "Nationality",
	"programme": "Programme",
	"programme_code": "Programme code",
	"qualification": "Qualification",
	"nqf_level": "NQF level",
	"campus": "Campus",
	"mode_of_study": "Mode of study",
	"enrolled_on": "Enrolled on",
	"credits_registered": "Credits registered",
	"credits_passed": "Credits passed",
	"pass_rate": "Pass rate (%)",
	"academic_standing": "Academic standing",
	"completed_on": "Completed on",
}
REPORTS = {
	"sponsor_claim": {
		"title": "Sponsor claim and progress",
		"about": "One sponsor's students for the year: what it was invoiced, what it owes, and each student's progress",
		"roles": FINANCE,
		"params": ("academic_year", "sponsor"),
		"fields": {
			**STUDENT_FIELDS,
			"sponsor_reference": "Sponsor's reference",
			"cover": "Cover",
			"invoiced": "Invoiced",
			"owing": "Owing",
			"sponsor_invoice": "Invoice",
		},
		"default": (
			"student_number", "sponsor_reference", "surname", "first_names", "national_id", "gender", "programme",
			"programme_code", "nqf_level", "campus", "invoiced", "owing", "credits_registered", "credits_passed",
			"pass_rate", "academic_standing",
		),
	},
	"nqa_return": {
		"title": "NQA return",
		"about": "Each accredited programme: students enrolled and completions in the year",
		"roles": QUALITY,
		"params": ("academic_year",),
		"fields": {
			"programme": "Programme",
			"programme_code": "Programme code",
			"qualification": "Qualification",
			"nqf_level": "NQF level",
			"accreditation_reference": "NQA reference",
			"accreditation_status": "Accreditation",
			"accredited_until": "Accredited until",
			"enrolled": "Enrolled",
			"enrolled_women": "Enrolled, women",
			"enrolled_men": "Enrolled, men",
			"enrolled_other": "Enrolled, other or not stated",
			"new_entrants": "New entrants",
			"completed": "Completed",
			"completed_women": "Completed, women",
			"completed_men": "Completed, men",
			"completed_other": "Completed, other or not stated",
			"census_date": "Census date",
			"period": "Completions counted",
		},
		"default": (
			"programme", "programme_code", "qualification", "nqf_level", "accreditation_reference", "enrolled",
			"enrolled_women", "enrolled_men", "enrolled_other", "new_entrants", "completed", "completed_women", "completed_men",
			"completed_other",
		),
	},
	"nta_return": {
		"title": "NTA return",
		"about": "Learner by learner, the students on programmes accredited by the Namibia Training Authority",
		"roles": QUALITY,
		"params": ("academic_year",),
		"fields": {**STUDENT_FIELDS, "accreditation_reference": "NTA reference", "status": "Status"},
		"default": (
			"national_id", "surname", "first_names", "gender", "date_of_birth", "nationality", "programme",
			"programme_code", "nqf_level", "accreditation_reference", "campus", "mode_of_study", "enrolled_on", "status",
			"credits_passed", "completed_on",
		),
	},
}


def can_make(report: str, user: str | None = None) -> bool:
	return bool(set(frappe.get_roles(user)) & set(REPORTS[report]["roles"]))


def _require(report: str):
	if report not in REPORTS:
		frappe.throw(_("No such report"))
	if not can_make(report):
		frappe.throw(_("This report is made by another office"), frappe.PermissionError)


# --- the columns ------------------------------------------------------------------------------------------


def layout(report: str) -> list[dict]:
	"""[{field, heading}] in order: as the office set them, else the defaults"""
	spec = REPORTS[report]
	if frappe.db.exists(LAYOUT, report):
		rows = frappe.get_doc(LAYOUT, report).columns
		cols = [{"field": r.field, "heading": r.heading or spec["fields"].get(r.field)} for r in rows if r.field in spec["fields"]]
		if cols:
			return cols
	return [{"field": f, "heading": spec["fields"][f]} for f in spec["default"]]


def save_layout(report: str, columns: list[dict]) -> list[dict]:
	_require(report)
	fields = REPORTS[report]["fields"]
	rows = [{"field": c["field"], "heading": (c.get("heading") or fields[c["field"]]).strip()[:140]} for c in columns if c.get("field") in fields]
	if not rows:
		frappe.throw(_("Keep at least one column"))
	doc = frappe.get_doc(LAYOUT, report) if frappe.db.exists(LAYOUT, report) else frappe.new_doc(LAYOUT)
	doc.report = report
	doc.set("columns", rows)
	doc.save(ignore_permissions=True)
	return layout(report)


# --- the rows ---------------------------------------------------------------------------------------------


def _student(name: str) -> dict:
	s = frappe.db.get_value(
		"Student",
		name,
		["name", "first_name", "middle_name", "last_name", "educore_national_id", "gender", "date_of_birth", "nationality",
		 "educore_academic_standing", "educore_completed_on", "educore_completed_programme"],
		as_dict=True,
	) or frappe._dict()
	return {
		"student_number": s.name,
		"surname": s.last_name,
		"first_names": " ".join(p for p in (s.first_name, s.middle_name) if p),
		"national_id": s.educore_national_id,
		"gender": s.gender,
		"date_of_birth": s.date_of_birth,
		"nationality": s.nationality,
		"academic_standing": s.educore_academic_standing,
		"completed_on": s.educore_completed_on,
		"_completed_programme": s.educore_completed_programme,
	}


def _programme(name: str | None) -> dict:
	if not name:
		return {}
	p = frappe.get_cached_doc("Program", name)
	return {
		"programme": p.program_name or p.name,
		"programme_code": p.get("educore_programme_code"),
		"qualification": p.get("educore_qualification_type"),
		"nqf_level": p.get("educore_nqf_level"),
	}


def _enrolment(student: str, academic_year: str) -> dict:
	e = frappe.db.get_value(
		"Program Enrollment",
		{"student": student, "academic_year": academic_year, "docstatus": 1},
		["program", "campus", "enrollment_date", "educore_mode_of_study"],
		as_dict=True,
		order_by="enrollment_date desc",
	) or frappe._dict()
	return {"_program": e.program, "campus": e.campus, "enrolled_on": e.enrollment_date, "mode_of_study": e.get("educore_mode_of_study"), **_programme(e.program)}


def _progress(student: str, academic_year: str) -> dict:
	from educore.academics.results import NOT_PASSED
	from educore.registration.rules import credits

	rows = frappe.db.sql(
		"""select ms.course, e.result from `tabMark Sheet Entry` e
		join `tabMark Sheet` ms on ms.name = e.parent
		where ms.status = 'Published' and ms.academic_year = %s and e.student = %s""",
		(academic_year, student),
		as_dict=True,
	)
	registered = sum(credits(r.course, student) for r in rows)
	passed = sum(credits(r.course, student) for r in rows if r.result and r.result not in NOT_PASSED)
	return {
		"credits_registered": registered,
		"credits_passed": passed,
		"pass_rate": round(100 * passed / registered, 1) if registered else None,
	}


def _accreditation(program: str, body: tuple[str, ...], on=None) -> frappe._dict | None:
	"""The body's accreditation of the programme in force on the day (the census date), else the latest"""
	rows = [
		a
		for a in frappe.get_all(
			"Programme Accreditation",
			filters={"programme": program, "entered_in_error": 0},
			fields=["body", "status", "reference", "valid_from", "valid_until"],
			order_by="valid_from desc",
		)
		if any(b in (a.body or "").lower() for b in body)
	]
	if on:
		on = getdate(on)
		for a in rows:
			if (not a.valid_from or getdate(a.valid_from) <= on) and (not a.valid_until or getdate(a.valid_until) >= on):
				return a
	return rows[0] if rows else None


def _period(academic_year: str) -> tuple:
	"""Where completions are counted: the calendar year the academic year starts in (default), or the academic year"""
	from educore.institution import rules

	start, end = _year_bounds(academic_year)
	if start and rules.text("returns_period") != "Academic year":
		return getdate(f"{start.year}-01-01"), getdate(f"{start.year}-12-31")
	return start, end


def census_date(academic_year: str):
	"""The day students are counted as enrolled (Institution Settings): by default the last day of late registration"""
	from educore.institution import rules

	start, end = _year_bounds(academic_year)
	rule = rules.text("returns_census")
	if rule == "The end of the academic year":
		return end
	period = frappe.db.get_value("Registration Period", {"academic_year": academic_year}, ["closes_on", "late_until"], as_dict=True)
	if period:
		day = period.closes_on if rule == "The last day of registration" else (period.late_until or period.closes_on)
		if day:
			return getdate(day)
	return end


def _counted(students: set, on) -> set:
	"""The students still studying on the census date: not left (cancelled or interrupted) by then"""
	if not on or not students:
		return students
	left = {
		r.name
		# Frappe compares an empty date as the earliest day, so "not set" has to be ruled out first
		for r in frappe.get_all(
			"Student",
			filters=[["name", "in", list(students)], ["educore_left_on", "is", "set"], ["educore_left_on", "<", on]],
			fields=["name"],
		)
	}
	return students - left


def _gendered(people, gender_of) -> tuple[int, int, int]:
	women = sum(1 for p in people if gender_of(p) == "Female")
	men = sum(1 for p in people if gender_of(p) == "Male")
	return women, men, len(people) - women - men


def rows(report: str, academic_year: str, sponsor: str | None = None) -> list[dict]:
	if report == "sponsor_claim":
		return _sponsor_rows(sponsor, academic_year)
	if report == "nqa_return":
		return _nqa_rows(academic_year)
	return _nta_rows(academic_year)


def _sponsor_rows(sponsor: str | None, academic_year: str) -> list[dict]:
	from educore.finance import sponsors

	if not sponsor or not frappe.db.exists("Sponsor", sponsor):
		frappe.throw(_("Choose a sponsor"))
	out = []
	for s in frappe.get_all(
		"Sponsorship",
		filters={"sponsor": sponsor, "academic_year": academic_year, "status": ("!=", sponsors.WITHDRAWN)},
		fields=["student", "cover_type", "cover_value", "amount", "sponsor_reference", "sponsor_invoice"],
		order_by="student_name asc",
	):
		cover = s.cover_type if s.cover_type == sponsors.FULL else f"{s.cover_type}: {flt(s.cover_value):g}"
		out.append(
			{
				**_student(s.student),
				**_enrolment(s.student, academic_year),
				**_progress(s.student, academic_year),
				"sponsor_reference": s.sponsor_reference,
				"cover": cover,
				"invoiced": flt(s.amount, 2),
				"owing": flt(frappe.db.get_value("Sales Invoice", s.sponsor_invoice, "outstanding_amount"), 2) if s.sponsor_invoice else flt(s.amount, 2),
				"sponsor_invoice": s.sponsor_invoice,
			}
		)
	return out


def _year_bounds(academic_year: str) -> tuple:
	start, end = frappe.db.get_value("Academic Year", academic_year, ["year_start_date", "year_end_date"]) or (None, None)
	return getdate(start) if start else None, getdate(end) if end else None


def _nqa_rows(academic_year: str) -> list[dict]:
	start, end = _year_bounds(academic_year)
	census = census_date(academic_year)
	from_day, to_day = _period(academic_year)
	enrolments = frappe.get_all(
		"Program Enrollment",
		filters={"academic_year": academic_year, "docstatus": 1, **({"enrollment_date": ("<=", census)} if census else {})},
		fields=["student", "program"],
	)
	genders = dict(frappe.get_all("Student", filters={"name": ("in", list({e.student for e in enrolments}) or [""])}, fields=["name", "gender"], as_list=True))
	completed = frappe.get_all(
		"Student",
		filters={"educore_completed_on": ("between", (from_day, to_day))} if from_day and to_day else {"name": ""},
		fields=["name", "gender", "educore_completed_programme"],
	)
	programmes = sorted({e.program for e in enrolments} | {c.educore_completed_programme for c in completed if c.educore_completed_programme})
	out = []
	for program in programmes:
		mine = _counted({e.student for e in enrolments if e.program == program}, census)
		new = {
			s for s in mine
			if not frappe.db.exists("Program Enrollment", {"student": s, "program": program, "docstatus": 1, "academic_year": ("!=", academic_year), "enrollment_date": ("<", start)})
		} if start else set()
		done = [c for c in completed if c.educore_completed_programme == program]
		a = _accreditation(program, framework.regulator(QUALIFICATIONS), census)
		women, men, other = _gendered(mine, genders.get)
		done_women, done_men, done_other = _gendered(done, lambda c: c.gender)
		out.append(
			{
				**_programme(program),
				"accreditation_reference": a.reference if a else None,
				"accreditation_status": a.status if a else _("No accreditation by the qualifications regulator recorded"),
				"accredited_until": a.valid_until if a else None,
				"enrolled": len(mine),
				"enrolled_women": women,
				"enrolled_men": men,
				"enrolled_other": other,
				"new_entrants": len(new),
				"completed": len(done),
				"completed_women": done_women,
				"completed_men": done_men,
				"completed_other": done_other,
				"census_date": census,
				"period": f"{frappe.format(from_day, 'Date')} to {frappe.format(to_day, 'Date')}" if from_day and to_day else None,
			}
		)
	return out


def _nta_rows(academic_year: str) -> list[dict]:
	out = []
	for e in frappe.get_all(
		"Program Enrollment",
		filters={"academic_year": academic_year, "docstatus": 1},
		fields=["student", "program"],
		order_by="program asc, student asc",
	):
		a = _accreditation(e.program, framework.regulator(TRAINING))
		if not a:
			continue
		row = {**_student(e.student), **_enrolment(e.student, academic_year), **_progress(e.student, academic_year), "accreditation_reference": a.reference}
		row["status"] = _("Completed") if row.get("_completed_programme") == e.program else _("Enrolled")
		out.append(row)
	return out


# --- the file ---------------------------------------------------------------------------------------------


def table(report: str, academic_year: str, sponsor: str | None = None) -> tuple[list[dict], list[list]]:
	cols = layout(report)
	return cols, [[r.get(c["field"]) for c in cols] for r in rows(report, academic_year, sponsor)]


def as_xlsx(title: str, cols: list[dict], data: list[list]) -> bytes:
	"""Values written as what they are: identity numbers and codes as text, counts and amounts as numbers"""
	import xlsxwriter

	buffer = io.BytesIO()
	book = xlsxwriter.Workbook(buffer, {"in_memory": True})
	head = book.add_format({"bold": True, "bottom": 1, "text_wrap": True, "valign": "top"})
	date = book.add_format({"num_format": "dd-mm-yyyy"})
	ws = book.add_worksheet(title[:31])
	widths = [min(max(len(c["heading"]), 8), 40) for c in cols]
	for i, c in enumerate(cols):
		ws.write_string(0, i, c["heading"], head)
	for r, row in enumerate(data, start=1):
		for i, value in enumerate(row):
			if value is None or value == "":
				continue
			if isinstance(value, (datetime.date, datetime.datetime)):
				ws.write_datetime(r, i, datetime.datetime.combine(value, datetime.time()) if not isinstance(value, datetime.datetime) else value, date)
			elif isinstance(value, (int, float)) and not isinstance(value, bool):
				ws.write_number(r, i, value)
			else:
				ws.write_string(r, i, str(value))
			widths[i] = min(max(widths[i], len(str(value)) + 1), 60)
	for i, w in enumerate(widths):
		ws.set_column(i, i, w)
	ws.freeze_panes(1, 0)
	book.close()
	return buffer.getvalue()


def as_csv(cols: list[dict], data: list[list]) -> bytes:
	from educore.api.v1.export import safe_text

	out = io.StringIO()
	writer = csv.writer(out)
	writer.writerow([c["heading"] for c in cols])
	for row in data:
		writer.writerow(["" if v is None else (v.strftime("%Y-%m-%d") if isinstance(v, (datetime.date, datetime.datetime)) else safe_text(v)) for v in row])
	return ("﻿" + out.getvalue()).encode()  # with a BOM, so Excel reads it as UTF-8
