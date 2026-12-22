"""Where a student stands in their studies, at a glance: application, admission, each year of study, then completion
or leaving, with the one next step (or what blocks it) and the office that acts on it.

Read from the same records the student's record shows (educore.api.v1.student_records), so the two cannot disagree.
It adds no rule of its own: what blocks registration is registration's own check with each university's settings
(educore.registration.rules.blockers), and money is shown only to those who see fees.
"""

import math

import frappe
from frappe import _
from frappe.utils import flt, getdate, nowdate
from educore.institution import money

DONE, CURRENT, UPCOMING, BLOCKED, PAUSED, ENDED = "done", "current", "upcoming", "blocked", "paused", "ended"
#: the tone of the next step: blocking (nothing moves until it is cleared), an action to take, or for information
BLOCK, ACTION, INFO = "block", "action", "info"


def _stage(key: str, label: str, state: str, date=None, detail: str | None = None) -> dict:
	return {"key": key, "label": label, "state": state, "date": str(date) if date else None, "detail": detail}


def _year_detail(rows: list[dict], results: list | None) -> str | None:
	"""The academic years registered for one year of study, and what was passed in each (if results are seen)"""
	from educore.academics.results import PASS

	parts = []
	for n, e in enumerate(sorted(rows, key=lambda e: str(e["academic_year"]))):
		text = str(e["academic_year"])
		if n:
			text += _(" (repeat)")
		if e["status"] != "Registered":
			text += _(" · awaiting approval") if e["status"] == "Submitted" else f" · {_(e['status']).lower()}"
		elif results is not None:
			year = [r for r in results if r.academic_year == e["academic_year"]]
			if year:
				text += _(" · {0} of {1} passed").format(sum(1 for r in year if r.result == PASS), len(year))
		parts.append(text)
	return "; ".join(parts) or None


def _clear_of_money(lines: list[str], sees_fees: bool) -> list[str]:
	"""Those who do not see fees learn that money stops registration, not how much"""
	if sees_fees:
		return lines
	symbol = money.symbol()
	kept = [line for line in lines if symbol not in line]
	if len(kept) < len(lines):
		kept.append(_("Fees: not financially cleared"))
	return kept


def build(doc, enrolments: list[dict], results: list | None, holds: list[dict], studies: dict, sees: set) -> dict:
	"""doc: the Student; enrolments: newest first, as the record lists them; results: None for those who do not see them"""
	from educore.academics import discipline
	from educore.registration import rules

	student = doc.name
	registered = [e for e in enrolments if e["status"] == "Registered"]
	current = registered[0] if registered else (enrolments[0] if enrolments else None)
	current_year = (current or {}).get("year_of_study") or 0
	programme = (current or {}).get("program") or (
		frappe.db.get_value("Student Applicant", doc.student_applicant, "program") if doc.student_applicant else None
	)
	duration = math.ceil(flt(frappe.db.get_value("Program", programme, "educore_duration_years"))) if programme else 0
	completed = bool(doc.get("educore_completed_on"))
	sanctions = discipline.in_force(student)
	expelled = bool(
		frappe.db.exists(
			"Disciplinary Case",
			{"student": student, "sanction": discipline.EXPULSION, "status": ("in", (discipline.DECIDED, discipline.APPEALED, discipline.CLOSED))},
		)
	)
	left = not completed and (not doc.enabled or expelled or (studies.get("left_on") and not studies.get("interrupted_until")))
	interrupted = bool(studies.get("interrupted_until")) and not left

	stages = []
	if doc.student_applicant:
		applied = frappe.db.get_value("Student Applicant", doc.student_applicant, ["application_date", "program"], as_dict=True) or {}
		stages.append(_stage("applied", _("Applied"), DONE, applied.get("application_date"), doc.student_applicant if "particulars" in sees else None))
	stages.append(_stage("admitted", _("Admitted"), DONE, doc.joining_date, programme))

	# each year of study the programme runs for, and any year beyond it the student was registered for
	last = max([duration, current_year, *[e.get("year_of_study") or 0 for e in enrolments]]) or 1
	for year in range(1, last + 1):
		rows = [e for e in enrolments if (e.get("year_of_study") or 0) == year]
		if completed or year < current_year:
			state = DONE
		elif year == current_year:
			state = ENDED if left else PAUSED if interrupted else CURRENT
		else:
			state = UPCOMING
		stages.append(_stage(f"year-{year}", _("Year {0}").format(year), state, rows[-1]["enrollment_date"] if rows else None, _year_detail(rows, results)))

	if completed:
		classification = doc.get("educore_award_class")
		stages.append(_stage("completed", _("Completed"), DONE, doc.educore_completed_on, classification or doc.get("educore_completed_programme")))
	elif left:
		stages.append(_stage("left", _("Left"), ENDED, studies.get("left_on"), studies.get("note") or (sanctions[0] if expelled else None)))
	else:
		earned = None
		if results is not None:
			from educore.academics.results import PASS

			needed = flt(frappe.db.get_value("Program", programme, "educore_credits")) if programme else 0
			passed = sum(flt(r.credits) for r in results if r.result == PASS)
			earned = _("{0} of {1} credits").format(int(passed), int(needed)) if needed else None
		stages.append(_stage("completion", _("Completion"), UPCOMING, None, earned))

	step, blockers = _next_step(doc, enrolments, current, results, holds, studies, sees, completed, left, interrupted, sanctions, rules)
	if step["tone"] == BLOCK:
		for s in stages:
			if s["state"] == CURRENT or (s["state"] == UPCOMING and not any(x["state"] == CURRENT for x in stages)):
				s["state"] = BLOCKED
				break

	return {
		"status": _status(completed, left, expelled, sanctions, interrupted, holds, current, blockers),
		"stages": stages,
		"next_step": step,
		"blockers": blockers,
	}


def _status(completed, left, expelled, sanctions, interrupted, holds, current, blockers) -> str:
	if completed:
		return _("Completed")
	if expelled:
		return _("Expelled")
	if left:
		return _("Withdrawn")
	if sanctions:
		return _("Suspended")
	if interrupted:
		return _("Interrupted")
	if holds:
		return _("On hold")
	if current and current["status"] == "Registered":
		return _("Registered")
	if current:
		return _("Awaiting approval") if current["status"] == "Submitted" else _(current["status"])
	return _("Not registered")


def _next_step(doc, enrolments, current, results, holds, studies, sees, completed, left, interrupted, sanctions, rules):
	"""The one thing that moves the student on, or blocks them, and the office that acts; and every registration
	blocker for the coming year"""

	def step(title, tone, office=None, detail=None):
		return {"title": title, "tone": tone, "office": office, "detail": detail}

	if completed:
		return step(_("Programme completed"), INFO, None, _("The award certificate and academic record can be issued")), []
	if left:
		return step(_("Studies ended"), INFO, _("Registry"), studies.get("note") or _("Returning needs a new application")), []
	if sanctions:
		return step(sanctions[0], BLOCK, _("Student Affairs")), []
	if interrupted:
		return step(_("Re-registration due for {0}").format(studies["interrupted_until"]), ACTION, _("Registry"), studies.get("note")), []
	if holds:
		h = holds[0]
		more = _(" (and {0} more)").format(len(holds) - 1) if len(holds) > 1 else ""
		return step(_("{0} hold to lift{1}").format(_(h["office"]), more), BLOCK, _(h["office"]), h["reason"]), []

	# the coming registration: registration's own check, with this university's settings
	blockers = []
	period = rules.current_period()
	if period and not any(str(e["academic_year"]) == str(period.academic_year) for e in enrolments):
		offering = rules.offering_for(doc.name, period.academic_year)
		state = rules.period_state(period)
		# a registration still to open matters only once the year the student is registered for has ended
		still_in_year = bool(
			current
			and current["status"] == "Registered"
			and getdate(frappe.db.get_value("Academic Year", current["academic_year"], "year_end_date") or "1900-01-01") >= getdate(nowdate())
		)
		if offering and (state in ("open", "late") or (state == "upcoming" and not still_in_year)):
			blockers = _clear_of_money(
				[b for b in rules.blockers(doc.name, offering, period) if not b.startswith(_("Registration for"))], "fees" in sees
			)
			if state == "upcoming":
				when = _("opens on {0}").format(frappe.utils.formatdate(period.opens_on))
				return step(_("Registration for {0} {1}").format(period.academic_year, when), BLOCK if blockers else INFO, _("Student"), "; ".join(blockers) or None), blockers
			if blockers:
				return step(_("Not cleared to register for {0}").format(period.academic_year), BLOCK, None, "; ".join(blockers)), blockers
			closes = period.late_until if state == "late" else period.closes_on
			return step(
				_("Register for {0}").format(period.academic_year), ACTION, _("Student"), _("Registration closes on {0}").format(frappe.utils.formatdate(closes))
			), []

	if current and current["status"] == "Submitted":
		return step(_("Registration for {0} awaits approval").format(current["academic_year"]), ACTION, _("Faculty officer")), []
	if current and current["status"] not in ("Registered", "Submitted"):
		return step(_("Registration for {0}: {1}").format(current["academic_year"], _(current["status"]).lower()), ACTION, _("Student")), []

	if results:
		from educore.academics.results import PASS, SUPPLEMENTARY

		latest = [r for r in results if r.academic_year == results[0].academic_year]
		supp = [r.code or r.course for r in latest if r.result == SUPPLEMENTARY]
		if supp:
			return step(_("Supplementary examination due"), ACTION, _("Examinations"), ", ".join(supp)), []
		needed = flt(frappe.db.get_value("Program", current["program"], "educore_credits")) if current else 0
		if needed and sum(flt(r.credits) for r in results if r.result == PASS) >= needed:
			return step(_("Credits complete: awaiting completion"), ACTION, _("Examinations"), _("Ready for the Senate to confirm completion")), []

	if current:
		return step(_("In progress: Year {0}, {1}").format(current.get("year_of_study") or 1, current["academic_year"]), INFO), []
	return step(_("Not yet registered"), ACTION, _("Student")), []
