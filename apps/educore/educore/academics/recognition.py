"""Results that do not come from a class mark sheet: what a university brings with it, and what it recognises.

- An earlier result: a student's result from before the university used EduCore, loaded with the year it was
  earned (import_history). The Registrar loads them with the reference of the records they come from; they count
  as the university's own results.
- An exemption: the university exempts the student from a module (prior learning, a qualification already held).
- A credit transfer: the student passed an equivalent module at another institution.

An exemption or credit transfer is requested (the registry, a faculty office or the examinations office, with the
reason and where the module was passed) and approved by the holder of the "recognition" approval (the Registrar by
default) with the meeting that decided. Once approved it counts as a pass of the module: registration skips it,
prerequisites see it, and it counts towards the programme's requirements (educore.registration.rules,
educore.academics.graduation). It has no mark; the academic record shows it as recognised.

A university limits how much of a programme may come from recognition (Examination Settings, recognition_cap: a
share of the programme's credits; 0: no limit).
"""

import frappe
from frappe import _
from frappe.utils import cint, flt, now_datetime

from educore.academics import results

DOCTYPE = "Recognised Result"
APPROVAL = "recognition"
EARLIER, EXEMPTION, TRANSFER = "Earlier result", "Exemption", "Credit transfer"
KINDS = (EARLIER, EXEMPTION, TRANSFER)
#: recognised without a mark: they count as passes and towards the recognition cap
RECOGNISED = (EXEMPTION, TRANSFER)
REQUESTED, APPROVED, REJECTED = "Requested", "Approved", "Rejected"
RESULTS = (results.PASS, results.SUPPLEMENTARY, results.FAIL, results.NOT_ADMITTED, results.ABSENT)


def approved(student: str) -> list[dict]:
	"""The student's approved recognised results, earlier results by year first. A result without a grade has no mark
	(the database keeps an empty mark as 0; a mark always comes with its grade)"""
	rows = frappe.get_all(
		DOCTYPE,
		filters={"student": student, "status": APPROVED},
		fields=["name", "course", "kind", "academic_year", "final_mark", "grade", "result", "from_institution", "from_module", "board_reference"],
		order_by="academic_year asc, creation asc",
	)
	for r in rows:
		if not r.grade:
			r.final_mark = None
	return rows


def _mark_sheet_pass(student: str, course: str) -> bool:
	return bool(
		frappe.db.sql(
			"""select 1 from `tabMark Sheet Entry` e join `tabMark Sheet` ms on ms.name = e.parent
			where ms.status = 'Published' and e.student = %s and ms.course = %s and e.result = %s limit 1""",
			(student, course, results.PASS),
		)
	)


def _programme(student: str) -> str | None:
	from educore.academics.graduation import latest_programme

	return (latest_programme(student) or {}).get("program")


def recognised_credits(student: str, program: str | None = None, without: str | None = None) -> int:
	"""Credits the student holds by exemption or credit transfer on the programme's curriculum"""
	from educore.registration import rules

	program = program or _programme(student)
	on_curriculum = {c["course"]: c["credits"] for c in rules.curriculum(program, student)} if program else {}
	rows = frappe.get_all(DOCTYPE, filters={"student": student, "status": APPROVED, "kind": ("in", RECOGNISED)}, fields=["name", "course"])
	return sum(on_curriculum.get(r.course, rules.credits(r.course, student)) for r in rows if r.name != without)


def check(doc):
	"""What every recognised result must be, however it is made"""
	if doc.kind not in KINDS:
		frappe.throw(_("Choose whether it is an earlier result, an exemption or a credit transfer"))
	if not frappe.db.exists("Student", doc.student):
		frappe.throw(_("Student {0} not found").format(doc.student))
	if not frappe.db.exists("Course", doc.course):
		frappe.throw(_("Course {0} not found").format(doc.course))
	if doc.kind == EARLIER:
		if not doc.academic_year or not frappe.db.exists("Academic Year", doc.academic_year):
			frappe.throw(_("Give the academic year {0} was earned in").format(doc.course))
		if doc.result not in RESULTS:
			frappe.throw(_("The result must be one of: {0}").format(", ".join(RESULTS)))
		if doc.final_mark not in (None, "") and not 0 <= flt(doc.final_mark) <= 100:
			frappe.throw(_("The final mark must be between 0 and 100"))
		if doc.final_mark not in (None, "") and not doc.grade:
			doc.grade = results.grade_for(flt(doc.final_mark), results.grade_bands())
	else:
		doc.result, doc.final_mark, doc.grade = results.PASS, None, None
		if doc.kind == TRANSFER and not (doc.from_institution or "").strip():
			frappe.throw(_("Name the institution where the module was passed"))
		if _mark_sheet_pass(doc.student, doc.course):
			frappe.throw(_("{0} has passed {1} already").format(doc.student_name or doc.student, doc.course))
		if not (doc.reason or "").strip():
			frappe.throw(_("Give the reason"))
	same = frappe.get_all(
		DOCTYPE,
		filters={"student": doc.student, "course": doc.course, "status": ("in", (REQUESTED, APPROVED)), "name": ("!=", doc.name or "")},
		fields=["kind", "academic_year"],
	)
	for other in same:
		if other.kind in RECOGNISED or doc.kind in RECOGNISED or other.academic_year == doc.academic_year:
			frappe.throw(_("{0} already has a recognised result for {1}").format(doc.student_name or doc.student, doc.course))


def request(data: dict):
	"""An exemption or credit transfer, waiting for approval"""
	doc = frappe.get_doc(
		{
			"doctype": DOCTYPE,
			**{f: data.get(f) for f in ("student", "course", "kind", "reason", "from_institution", "from_module", "from_year")},
			"status": REQUESTED,
			"requested_by": frappe.session.user,
			"requested_on": now_datetime(),
		}
	)
	if doc.kind not in RECOGNISED:
		frappe.throw(_("Earlier results are loaded by the Registrar"))
	check(doc)
	doc.insert(ignore_permissions=True)
	return doc


def _cap_check(doc):
	cap = flt(results.settings().get("recognition_cap"))
	program = _programme(doc.student)
	needed = cint(frappe.get_cached_value("Program", program, "educore_credits")) if program else 0
	if not cap or not needed or doc.kind not in RECOGNISED:
		return
	from educore.registration import rules

	this = next((c["credits"] for c in rules.curriculum(program, doc.student) if c["course"] == doc.course), rules.credits(doc.course, doc.student))
	held = recognised_credits(doc.student, program, without=doc.name)
	if held + this > needed * cap / 100:
		frappe.throw(
			_("{0} would hold {1} of the {2} credits of the {3} by recognition: the university allows {4}%").format(
				doc.student_name or doc.student, held + this, needed, program, f"{cap:g}"
			)
		)


def approve(doc, board_reference: str, note: str | None = None):
	if doc.status != REQUESTED:
		frappe.throw(_("This is already decided"))
	if not (board_reference or "").strip():
		frappe.throw(_("Give the meeting that approved it"))
	check(doc)
	_cap_check(doc)
	doc.update(
		{"status": APPROVED, "decided_by": frappe.session.user, "decided_on": now_datetime(), "board_reference": board_reference.strip(), "decision_note": (note or "").strip() or None}
	)
	doc.save(ignore_permissions=True)
	from educore.academics import notify

	notify.send(doc.student, "result_recognised", doc, courses=doc.course, kind=_(doc.kind).lower())


def reject(doc, note: str):
	if doc.status != REQUESTED:
		frappe.throw(_("This is already decided"))
	if not (note or "").strip():
		frappe.throw(_("Give the reason"))
	doc.update({"status": REJECTED, "decided_by": frappe.session.user, "decided_on": now_datetime(), "decision_note": note.strip()})
	doc.save(ignore_permissions=True)


HISTORY_FIELDS = ("student", "course", "academic_year", "final_mark", "grade", "result")


def import_history(rows: list[dict], reference: str) -> dict:
	"""Earlier results loaded together, all or none: each row a student, course, academic year, final mark (or
	none), grade (worked out from the mark when left out) and result (from the mark when left out). Returns how many
	were loaded, or the rows that cannot be, with why."""
	reference = (reference or "").strip()
	if not reference:
		frappe.throw(_("Give the reference of the records these come from"))
	bands = results.grade_bands()
	pass_mark = flt(results.settings().pass_mark)
	docs, problems, seen = [], [], set()
	for i, row in enumerate(rows, start=1):
		row = {k: (str(v).strip() if v is not None else "") for k, v in (row or {}).items()}
		mark = flt(row["final_mark"]) if row.get("final_mark") not in (None, "") else None
		result = row.get("result") or (None if mark is None else results.PASS if mark >= pass_mark else results.FAIL)
		doc = frappe.get_doc(
			{
				"doctype": DOCTYPE,
				"student": row.get("student"),
				"course": row.get("course"),
				"kind": EARLIER,
				"academic_year": row.get("academic_year"),
				"final_mark": mark,
				"grade": row.get("grade") or (results.grade_for(mark, bands) if mark is not None else None),
				"result": result,
				"status": APPROVED,
				"requested_by": frappe.session.user,
				"requested_on": now_datetime(),
				"decided_by": frappe.session.user,
				"decided_on": now_datetime(),
				"board_reference": reference,
			}
		)
		key = (doc.student, doc.course, doc.academic_year)
		try:
			if not result:
				frappe.throw(_("Give the final mark or the result"))
			if key in seen:
				frappe.throw(_("The same student, course and year twice"))
			check(doc)
		except frappe.ValidationError as e:
			problems.append({"row": i, "student": row.get("student"), "course": row.get("course"), "problem": str(e)})
			continue
		finally:
			frappe.clear_messages()
		seen.add(key)
		docs.append(doc)
	if problems:
		return {"loaded": 0, "problems": problems}
	for doc in docs:
		doc.insert(ignore_permissions=True)
	students = {d.student for d in docs}
	return {"loaded": len(docs), "students": len(students), "problems": []}


def out(doc) -> dict:
	return {
		**{
			f: doc.get(f)
			for f in (
				"name", "student", "student_name", "course", "kind", "status", "academic_year", "final_mark", "grade", "result",
				"from_institution", "from_module", "from_year", "reason", "board_reference", "decision_note",
			)
		},
		"final_mark": doc.final_mark if doc.grade else None,
		"code": frappe.db.get_value("Course", doc.course, "educore_course_code"),
		**{f: frappe.utils.get_fullname(doc.get(f)) if doc.get(f) else None for f in ("requested_by", "decided_by")},
		**{f: str(doc.get(f)) if doc.get(f) else None for f in ("requested_on", "decided_on")},
	}
