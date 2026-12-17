"""A student's status history: what happened to their studies and when, newest first.

Read from the records that hold each event, so it cannot disagree with them: the admission, every approved
registration, approved interruptions, cancellations and campus transfers (and an interruption lifted early), financial
holds placed and lifted, disciplinary decisions and appeals, a move to a newer curriculum version, and the completion
the Senate approved.
"""

import frappe
from frappe import _
from frappe.utils import getdate


def _event(date, event: str, detail: str | None = None, kind: str = "info", about: str | None = None) -> dict:
	"""about: what part of the record it belongs to, for those who may not see that part ("discipline")"""
	return {"date": str(getdate(date)) if date else None, "event": event, "detail": detail, "kind": kind, "about": about}


def of_student(student: str) -> list[dict]:
	doc = frappe.get_doc("Student", student)
	events = []

	if doc.student_applicant:
		applied = frappe.db.get_value("Student Applicant", doc.student_applicant, ["program", "campus"], as_dict=True) or {}
		events.append(
			_event(doc.joining_date or doc.creation, _("Admitted"), ", ".join(x for x in (applied.get("program"), applied.get("campus")) if x), "start")
		)
	elif doc.joining_date:
		events.append(_event(doc.joining_date, _("Joined"), None, "start"))

	for pe in frappe.get_all(
		"Program Enrollment",
		filters={"student": student, "docstatus": 1},
		fields=["academic_year", "program", "campus", "educore_mode_of_study", "educore_year_of_study", "enrollment_date"],
	):
		where = ", ".join(x for x in (pe.program, pe.campus, pe.educore_mode_of_study) if x)
		year = _(" (year {0})").format(pe.educore_year_of_study) if pe.educore_year_of_study else ""
		events.append(_event(pe.enrollment_date, _("Registered for {0}{1}").format(pe.academic_year, year), where, "registration"))

	for r in frappe.get_all(
		"Studies Request",
		filters={"student": student, "status": "Approved"},
		fields=["request_type", "last_day", "return_year", "to_campus", "campus", "from_year", "reviewed_on", "reason"],
	):
		if r.request_type == "Interruption":
			events.append(
				_event(r.last_day or r.reviewed_on, _("Studies interrupted"), _("Returning in {0}. {1}").format(r.return_year, r.reason), "pause")
			)
		elif r.request_type == "Cancellation":
			events.append(_event(r.last_day or r.reviewed_on, _("Studies cancelled"), r.reason, "end"))
		else:
			events.append(
				_event(r.reviewed_on, _("Moved to {0}").format(r.to_campus), _("From {0}, registering there from {1}. {2}").format(r.campus, r.from_year, r.reason), "move")
			)
	for c in frappe.get_all(
		"Comment",
		filters={"reference_doctype": "Student", "reference_name": student, "comment_type": "Info", "content": "Interruption lifted"},
		fields=["creation"],
	):
		events.append(_event(c.creation, _("Returned early from an interruption"), None, "registration"))

	from educore.academics import discipline

	for c in frappe.get_all(
		"Disciplinary Case",
		filters={"student": student, "status": ("in", (discipline.DECIDED, discipline.APPEALED, discipline.CLOSED))},
		fields=["name", "finding", "sanction", "fine", "suspended_from", "suspended_until", "decided_on", "appeal_outcome", "appeal_decided_on", "appeal_body", "appeal_reference"],
	):
		if c.finding == discipline.RESPONSIBLE or c.appeal_outcome:
			kind = "hold" if c.sanction in (discipline.SUSPENSION, discipline.EXPULSION) else "info"
			events.append(_event(c.decided_on, _("Disciplinary decision"), discipline.describe(frappe._dict(c)) if not c.appeal_outcome else None, kind, "discipline"))
		if c.appeal_outcome:
			by = ", ".join(x for x in (c.appeal_body, c.appeal_reference) if x)
			detail = discipline.describe(frappe._dict(c)) + (f" ({by})" if by else "")
			events.append(_event(c.appeal_decided_on, _("Disciplinary appeal {0}").format(_(c.appeal_outcome).lower()), detail, "info", "discipline"))
	from educore.academics.curriculum_versions import label

	for m in frappe.get_all("Curriculum Version Move", filters={"student": student}, fields=["curriculum_version", "programme", "reason", "moved_on"]):
		events.append(_event(m.moved_on, _("Moved to curriculum {0}").format(label(m.curriculum_version)), f"{m.programme}. {m.reason}", "move"))
	for h in frappe.get_all("Student Hold", filters={"student": student}, fields=["office", "reason", "placed_on", "status", "lifted_on", "lift_note"]):
		events.append(_event(h.placed_on, _("{0} hold placed").format(_(h.office)), h.reason, "hold"))
		if h.status == "Lifted":
			events.append(_event(h.lifted_on, _("{0} hold lifted").format(_(h.office)), h.lift_note, "info"))

	# what the student changed in their own contact details (educore.academics.contact_details)
	for c in frappe.get_all(
		"Comment",
		filters={"reference_doctype": "Student", "reference_name": student, "comment_type": "Info", "content": ("like", "Contact details updated%")},
		fields=["creation", "content"],
	):
		events.append(_event(c.creation, _("Contact details updated"), c.content.split(": ", 1)[-1], "info"))

	# a correction of name, date of birth or identity number by the Registry (educore.academics.particulars)
	for c in frappe.get_all("Particulars Correction", filters={"student": student}, fields=["name", "corrected_on", "reason"]):
		labels = frappe.get_all("Particulars Correction Change", filters={"parent": c.name, "parenttype": "Particulars Correction"}, pluck="label", order_by="idx asc")
		events.append(_event(c.corrected_on, _("Particulars corrected"), f"{', '.join(labels)}. {c.reason}", "info", "particulars"))

	if doc.get("educore_completed_on"):
		events.append(
			_event(
				doc.educore_completed_on,
				_("Completed {0}").format(doc.get("educore_completed_programme") or _("the programme")),
				_("Approved by the {0}").format(doc.educore_completion_reference) if doc.get("educore_completion_reference") else None,
				"end",
			)
		)
	return sorted(events, key=lambda e: e["date"] or "", reverse=True)
