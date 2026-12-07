"""Programme accreditation: each programme's recognition by an accrediting body (the qualifications authority, a
professional council), kept by Quality Assurance.

A Programme Accreditation is one decision of one body: its status (Pending, Accredited, Provisionally accredited, Not
accredited, Withdrawn), the period it is in force, the conditions and the letter. A renewal is a new record; for each
body the record covering a date is the latest one in force from on or before it.

A programme may take a new intake when it has at least one body's record and every body's record is in force on the
first day of the intake's academic year. While it is not, applications and offers for the programme are refused
(educore.academics.students.validate_applicant) and it is not offered to applicants; current students continue. The
university may turn this off (Accreditation Settings), and sets how many months ahead an ending accreditation is shown
to Quality Assurance.
"""

import frappe
from frappe import _
from frappe.utils import add_months, cint, getdate, nowdate

PENDING, ACCREDITED, PROVISIONAL, NOT_ACCREDITED, WITHDRAWN = (
	"Pending", "Accredited", "Provisionally accredited", "Not accredited", "Withdrawn"
)
STATUSES = (PENDING, ACCREDITED, PROVISIONAL, NOT_ACCREDITED, WITHDRAWN)
IN_FORCE = (ACCREDITED, PROVISIONAL)

#: what a programme's accreditation is today, for the lists
CURRENT, ENDING, LAPSED, NONE = "In force", "Ending", "Lapsed", "None"

SETTINGS_DEFAULTS = {"intakes_need_accreditation": 1, "notice_months": 6}


def ensure_defaults():
	stored = set(frappe.db.sql_list("select field from `tabSingles` where doctype = 'Accreditation Settings'"))
	for field, value in SETTINGS_DEFAULTS.items():
		if field not in stored:
			frappe.db.set_single_value("Accreditation Settings", field, value)


def settings():
	return frappe.get_cached_doc("Accreditation Settings")


def records(program: str) -> list:
	return frappe.get_all(
		"Programme Accreditation",
		# a record entered in error is kept, but counts for nothing
		filters={"programme": program, "entered_in_error": 0},
		fields=["name", "body", "status", "reference", "nqf_level", "accredited_on", "valid_from", "valid_until", "conditions", "letter"],
		order_by="valid_from desc, creation desc",
	)


def in_force(record, on) -> bool:
	on = getdate(on)
	return (
		record.status in IN_FORCE
		and (not record.valid_from or getdate(record.valid_from) <= on)
		and (not record.valid_until or getdate(record.valid_until) >= on)
	)


def standing(program: str, on=None) -> dict[str, dict | None]:
	"""Each body: its record that applies on the date (the latest from on or before it), or None"""
	on = getdate(on or nowdate())
	out: dict[str, dict | None] = {}
	for r in records(program):
		if r.body in out and out[r.body]:
			continue
		started = not r.valid_from or getdate(r.valid_from) <= on
		out.setdefault(r.body, None)
		if started:
			out[r.body] = r
	return out


def gaps(program: str, on=None) -> list[str]:
	"""Why the programme is not accredited on the date, in plain words (empty: it is)"""
	on = getdate(on or nowdate())
	bodies = standing(program, on)
	if not bodies:
		return [_("{0} has no accreditation recorded").format(program)]
	found = []
	for body, record in bodies.items():
		if not record:
			found.append(_("{0}: not accredited by {1} until later").format(program, body))
		elif not in_force(record, on):
			why = _(record.status).lower() if record.status not in IN_FORCE else _("ended {0}").format(frappe.utils.formatdate(record.valid_until))
			found.append(_("{0}: {1} accreditation {2}").format(program, body, why))
	return found


def state(program: str) -> str:
	"""In force, Ending (within the notice months), Lapsed or None, today"""
	bodies = standing(program)
	if not bodies:
		return NONE
	if gaps(program):
		return LAPSED
	notice = add_months(getdate(nowdate()), cint(settings().notice_months))
	if any(r and r.valid_until and getdate(r.valid_until) <= notice for r in bodies.values()):
		return ENDING
	return CURRENT


def intake_start(academic_year: str | None):
	if not academic_year:
		return getdate(nowdate())
	return frappe.db.get_value("Academic Year", academic_year, "year_start_date") or getdate(nowdate())


def intake_blockers(program: str, academic_year: str | None) -> list[str]:
	"""Why the programme may not take students for the intake's academic year (empty: it may, or the university
	does not require it)"""
	if not cint(settings().intakes_need_accreditation):
		return []
	return gaps(program, intake_start(academic_year))


def check_intake(program: str, academic_year: str | None):
	found = intake_blockers(program, academic_year)
	if found:
		frappe.throw(_("Not taking new students:") + "<br>" + "<br>".join(f"• {g}" for g in found), title=_("Accreditation"))


def validate(doc):
	if doc.status not in STATUSES:
		frappe.throw(_("Choose the status"))
	if doc.status != PENDING and not doc.valid_from:
		frappe.throw(_("Give the date the decision takes effect"))
	if doc.valid_from and doc.valid_until and getdate(doc.valid_until) < getdate(doc.valid_from):
		frappe.throw(_("The accreditation cannot end before it starts"))
	if doc.nqf_level and not 1 <= cint(doc.nqf_level) <= 10:
		frappe.throw(_("The NQF level is between 1 and 10"))
