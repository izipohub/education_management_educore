"""Changes to published results: a correction of an error (a mark captured wrongly, a script added up wrongly), a
re-mark the student asked for, or an appeal against the result.

A published result is the examination board's; it changes only the way it was made. Someone raises the change (the
lecturer of the class or the examinations office, often from the student's results query) with the reason and, where
they know them, the new marks; the department recommends it (a moderator who does not teach the class, with the marks
it settles on) or turns it down; the holder of the "result_amendment" approval (the Registrar by default) records the
examination board's decision. On approval the marks change, the result is worked out again with the same rules (the
supplementary and special sittings included), standing follows and the student is told. The marks and result before
and after stay on the amendment, and the mark sheet's history keeps every change.

A re-mark or appeal is asked for within the university's days after the results are published (Examination
Settings, remark_days; 0: no limit); a correction of an error has no limit.
"""

import frappe
from frappe import _
from frappe.utils import add_days, cint, get_datetime, now_datetime

from educore.academics import notify, results

CORRECTION, REMARK, APPEAL = "Correction", "Re-mark", "Appeal"
KINDS = (CORRECTION, REMARK, APPEAL)
REQUESTED, RECOMMENDED, APPROVED, REJECTED = "Requested", "Recommended", "Approved", "Rejected"
OPEN = (REQUESTED, RECOMMENDED)
MAIN = "Main"
SITTINGS = (MAIN, results.SPECIAL, results.SUPP_SITTING)
#: the entry's field that holds each sitting's examination mark
EXAM_FIELD = {MAIN: "exam_mark", results.SPECIAL: "special_exam_mark", results.SUPP_SITTING: "supp_exam_mark"}


def entry_of(sheet, student: str):
	entry = next((e for e in sheet.entries if e.student == student), None)
	if not entry:
		frappe.throw(_("The student is not on this mark sheet"))
	return entry


def sittings_of(entry) -> list[str]:
	"""The examinations whose marks a published result rests on"""
	published = entry.get("published_sitting")
	out = [MAIN]
	if entry.get("special_granted") and published in (results.SPECIAL, results.SUPP_SITTING) and results.mark(entry.get("special_exam_mark")) is not None:
		out.append(results.SPECIAL)
	if published == results.SUPP_SITTING:
		out.append(results.SUPP_SITTING)
	return out


def worked_out(sheet, entry, sitting: str, ca, exam) -> frappe._dict:
	"""The entry's result if its CA and the sitting's examination mark were these (nothing is saved)"""
	copy = frappe._dict(entry.as_dict())
	copy.ca_mark = results.store(ca)
	copy[EXAM_FIELD[sitting]] = results.store(exam)
	if sitting == MAIN and results.mark(exam) is not None:
		copy.absent = 0
	results.check_marks(copy)
	results.work_out_entry(copy, results.rules_for(sheet), results.grade_bands())
	return copy


def _deadline(sheet, sitting: str):
	days = cint(results.rule(results.settings(), "remark_days"))
	published = sheet.supp_published_on if sitting != MAIN and sheet.get("supp_published_on") else sheet.published_on
	if not days or not published:
		return None
	return add_days(get_datetime(published), days)


def request(sheet, student: str, kind: str, sitting: str, reason: str, ca=None, exam=None, service_request: str | None = None):
	"""A change to a published result, raised with the reason (and the new marks where they are known)"""
	if sheet.status != "Published":
		frappe.throw(_("Only published results are amended; before that the marks are corrected on the mark sheet"))
	if kind not in KINDS:
		frappe.throw(_("Choose a correction, a re-mark or an appeal"))
	if not (reason or "").strip():
		frappe.throw(_("Give the reason"))
	entry = entry_of(sheet, student)
	sitting = sitting or MAIN
	if sitting not in sittings_of(entry):
		frappe.throw(_("{0} has no published {1} examination result").format(entry.student_name, _(sitting).lower()))
	if kind != CORRECTION:
		deadline = _deadline(sheet, sitting)
		if deadline and now_datetime() > deadline:
			frappe.throw(_("A {0} is asked for within {1} days of the results; this one closed on {2}. A correction of an error has no limit.").format(
				_(kind).lower(), cint(results.settings().get("remark_days")), frappe.utils.formatdate(deadline)))
	if frappe.db.exists("Result Amendment", {"mark_sheet": sheet.name, "student": student, "status": ("in", OPEN)}):
		frappe.throw(_("A change to {0}'s result is already under way").format(entry.student_name))
	doc = frappe.get_doc(
		{
			"doctype": "Result Amendment",
			"student_group": sheet.student_group,
			"mark_sheet": sheet.name,
			"course": sheet.course,
			"academic_year": sheet.academic_year,
			"campus": sheet.campus,
			"student": student,
			"student_name": entry.student_name,
			"kind": kind,
			"sitting": sitting,
			"status": REQUESTED,
			"service_request": service_request or None,
			"reason": reason.strip(),
			"old_ca_mark": entry.ca_mark,
			"old_exam_mark": entry.get(EXAM_FIELD[sitting]),
			"old_final_mark": entry.final_mark,
			"old_result": entry.result,
			"requested_by": frappe.session.user,
			"requested_on": now_datetime(),
		}
	)
	_set_new(doc, sheet, entry, ca, exam)
	doc.insert(ignore_permissions=True)
	return doc


def _set_new(doc, sheet, entry, ca, exam):
	"""The marks proposed, with the result they give; nothing given keeps the marks as they are"""
	ca = doc.old_ca_mark if ca is None or str(ca).strip() == "" else ca
	exam = doc.old_exam_mark if exam is None or str(exam).strip() == "" else exam
	after = worked_out(sheet, entry, doc.sitting, ca, exam)
	if not after.result:
		frappe.throw(_("These marks give no result: give the examination mark too"))
	doc.update(
		{
			"new_ca_mark": results.store(ca),
			"new_exam_mark": results.store(exam),
			"new_final_mark": after.final_mark,
			"new_result": after.result,
		}
	)


def changes(doc) -> bool:
	return (results.mark(doc.new_ca_mark), results.mark(doc.new_exam_mark)) != (results.mark(doc.old_ca_mark), results.mark(doc.old_exam_mark))


def recommend(doc, sheet, ca=None, exam=None, note: str | None = None):
	if doc.status != REQUESTED:
		frappe.throw(_("This change is not waiting for the department"))
	_set_new(doc, sheet, entry_of(sheet, doc.student), ca if ca is not None else doc.new_ca_mark, exam if exam is not None else doc.new_exam_mark)
	if not changes(doc):
		frappe.throw(_("The marks are as they were: turn the request down instead, with the reason"))
	doc.update({"status": RECOMMENDED, "recommended_by": frappe.session.user, "recommended_on": now_datetime(), "recommendation": (note or "").strip() or None})
	doc.save(ignore_permissions=True)


def reject(doc, note: str):
	if doc.status not in OPEN:
		frappe.throw(_("This change is already decided"))
	if not (note or "").strip():
		frappe.throw(_("Give the reason"))
	doc.update({"status": REJECTED, "decided_by": frappe.session.user, "decided_on": now_datetime(), "decision_note": note.strip()})
	doc.save(ignore_permissions=True)
	if doc.kind != CORRECTION:
		notify.send(doc.student, "result_amendment_declined", doc, courses=doc.course, kind=_(doc.kind).lower(), note=note.strip())


def approve(doc, sheet, board_reference: str, note: str | None = None):
	"""The examination board's decision: the marks change and the result is worked out again"""
	if doc.status != RECOMMENDED:
		frappe.throw(_("The department recommends the change first"))
	if not (board_reference or "").strip():
		frappe.throw(_("Give the examination board meeting that approved the change"))
	entry = entry_of(sheet, doc.student)
	if (results.mark(entry.ca_mark), results.mark(entry.get(EXAM_FIELD[doc.sitting]))) != (results.mark(doc.old_ca_mark), results.mark(doc.old_exam_mark)):
		frappe.throw(_("{0}'s marks changed since this was raised: raise it again").format(entry.student_name))
	entry.ca_mark = results.store(doc.new_ca_mark)
	entry.set(EXAM_FIELD[doc.sitting], results.store(doc.new_exam_mark))
	if doc.sitting == MAIN and results.mark(doc.new_exam_mark) is not None:
		entry.absent = 0
	rules = results.rules_for(sheet)
	results.work_out_entry(entry, rules, results.grade_bands())
	entry.moderation_note = _("{0} {1}").format(_(doc.kind), doc.name)
	# a result now in the supplementary band opens the supplementary sitting for the student
	if results.current_sitting(entry, rules) and sheet.supp_status == "Published":
		sheet.supp_status = "Open"
	sheet.save(ignore_permissions=True)
	sheet.add_comment("Workflow", _("{0} of {1}'s result approved ({2}): {3} to {4}").format(
		_(doc.kind), entry.student_name, board_reference.strip(), doc.old_result or "-", entry.result or "-"))
	doc.update(
		{
			"status": APPROVED,
			"decided_by": frappe.session.user,
			"decided_on": now_datetime(),
			"board_reference": board_reference.strip(),
			"decision_note": (note or "").strip() or None,
			"new_final_mark": entry.final_mark,
			"new_result": entry.result,
		}
	)
	doc.save(ignore_permissions=True)
	results.update_standing([doc.student], sheet.academic_year)
	# a completed student whose programme's requirements the change leaves unmet: the completion is reviewed
	if doc.old_result != entry.result:
		from educore.academics import graduation

		graduation.revisit(doc.student, _("{0} for {1}: {2} to {3}").format(_(doc.kind), doc.course, doc.old_result or "-", entry.result or "-"))
	shown = entry.final_mark is not None and entry.result not in (results.NOT_ADMITTED, results.ABSENT)
	notify.send(
		doc.student,
		"result_amended",
		doc,
		courses=doc.course,
		kind=_(doc.kind).lower(),
		result=_(entry.result or "").lower(),
		mark=_(" (final mark {0})").format(f"{entry.final_mark:g}") if shown else "",
	)


def out(doc) -> dict:
	return {
		**{
			f: doc.get(f)
			for f in (
				"name", "student", "student_name", "kind", "sitting", "status", "reason", "service_request", "old_final_mark", "old_result",
				"new_final_mark", "new_result", "recommendation", "board_reference", "decision_note",
			)
		},
		**{f: results.mark(doc.get(f)) for f in ("old_ca_mark", "old_exam_mark", "new_ca_mark", "new_exam_mark")},
		**{f: frappe.utils.get_fullname(doc.get(f)) if doc.get(f) else None for f in ("requested_by", "recommended_by", "decided_by")},
		**{f: str(doc.get(f)) if doc.get(f) else None for f in ("requested_on", "recommended_on", "decided_on")},
	}
