"""Postgraduate research: a candidate's research towards a thesis or dissertation, from the proposal to the final copy.

A programme with a research component (Program.educore_research: a mini-dissertation, dissertation or thesis) is
completed only once its candidature is (educore.academics.graduation). The candidature (Research Candidature):

1. Proposal: the candidate starts with supervisors (at least the university's number, one of them the main
   supervisor) and a working title. The board (the approval matrix's "research_board") approves the proposal:
   In progress. Ethics clearance is recorded when the research needs it.
2. In progress: the supervisors report on progress every so many months (Research Settings); a report is due that
   long after the last one (or the start). Unsatisfactory reports in a row show the candidature as at risk.
3. The candidate gives notice of intention to submit; the board appoints the examiners (a master's and a doctorate
   each need the university's number, at least so many from outside, none of them a supervisor). The thesis is
   submitted no sooner than the notice period after the notice, and with ethics cleared where the university says:
   Submitted, or Under examination once examiners are appointed.
4. Each examiner's report and recommendation is recorded; with all of them in, the board decides the outcome:
   accepted as it stands (Final copy due), minor or major corrections (Corrections, due in the university's days),
   revise and resubmit (In progress again, to be submitted and examined again) or not passed (closed).
5. Corrections approved: Final copy due. The final copy lodged with the library: Completed.

Every rule is the university's (Research Settings, set by the Registrar), with the defaults below.
"""

import frappe
from frappe import _
from frappe.utils import add_days, add_months, cint, getdate, now_datetime, nowdate

DOCTYPE = "Research Candidature"
SETTINGS = "Research Settings"
#: who records the board's decisions (proposal, examiners, outcome): educore.access.approvals
BOARD = "research_board"

PROPOSAL, IN_PROGRESS, SUBMITTED, EXAMINATION = "Proposal", "In progress", "Submitted", "Under examination"
CORRECTIONS, FINAL_COPY, COMPLETED, WITHDRAWN, NOT_PASSED = "Corrections", "Final copy due", "Completed", "Withdrawn", "Not passed"
OPEN = (PROPOSAL, IN_PROGRESS, SUBMITTED, EXAMINATION, CORRECTIONS, FINAL_COPY)
CLOSED = (COMPLETED, WITHDRAWN, NOT_PASSED)

ACCEPTED, MINOR, MAJOR, RESUBMIT, FAILED = "Accepted as it stands", "Minor corrections", "Major corrections", "Revise and resubmit", "Not passed"
OUTCOMES = (ACCEPTED, MINOR, MAJOR, RESUBMIT, FAILED)
SATISFACTORY, CONCERNS, UNSATISFACTORY = "Satisfactory", "Some concerns", "Unsatisfactory"
RATINGS = (SATISFACTORY, CONCERNS, UNSATISFACTORY)
ETHICS_PENDING, ETHICS_CLEARED, ETHICS_NOT_NEEDED = "Pending", "Cleared", "Not needed"
MAIN, CO = "Main supervisor", "Co-supervisor"
KINDS = ("Mini-dissertation", "Dissertation", "Thesis")
DOCTORAL = "Doctoral Degree"

#: Research Settings: where a university starts
DEFAULTS = {
	"min_supervisors": 1,
	"report_months": 6,
	"unsatisfactory_limit": 2,
	"ethics_before_submission": 1,
	"notice_days": 60,
	"examiners_masters": 2,
	"examiners_doctoral": 3,
	"external_examiners": 1,
	"minor_corrections_days": 90,
	"major_corrections_days": 180,
}


def ensure_defaults():
	"""From every migrate: the defaults for anything never set"""
	stored = set(frappe.db.sql_list("select field from `tabSingles` where doctype = %s", SETTINGS))
	for field, value in DEFAULTS.items():
		if field not in stored:
			frappe.db.set_single_value(SETTINGS, field, value)


def rules() -> dict:
	values = frappe.db.get_singles_dict(SETTINGS)
	return {f: cint(values.get(f)) if values.get(f) not in (None, "") else d for f, d in DEFAULTS.items()}


def research_of(program: str | None) -> str | None:
	"""The programme's research component (a mini-dissertation, dissertation or thesis), or None"""
	return frappe.get_cached_value("Program", program, "educore_research") or None if program else None


def examiners_needed(program: str, r: dict | None = None) -> int:
	r = r or rules()
	doctoral = frappe.get_cached_value("Program", program, "educore_qualification_type") == DOCTORAL
	return r["examiners_doctoral"] if doctoral else r["examiners_masters"]


# --- where a candidature stands ----------------------------------------------------------------------


def next_report_due(doc, r: dict | None = None):
	"""When the next progress report is due: the university's months after the last one (or the start); None when it
	takes no regular reports or the candidature is past examination"""
	r = r or rules()
	if not r["report_months"] or doc.status not in (PROPOSAL, IN_PROGRESS):
		return None
	last = max((getdate(p.period_end) for p in doc.get("progress_reports") or []), default=None)
	return getdate(add_months(last or doc.started_on, r["report_months"]))


def at_risk(doc, r: dict | None = None) -> bool:
	"""The last reports, as many as the university says, were all unsatisfactory"""
	limit = (r or rules())["unsatisfactory_limit"]
	if not limit or doc.status in CLOSED:
		return False
	reports = sorted(doc.get("progress_reports") or [], key=lambda p: getdate(p.period_end))[-limit:]
	return len(reports) == limit and all(p.rating == UNSATISFACTORY for p in reports)


def earliest_submission(doc, r: dict | None = None):
	r = r or rules()
	if not r["notice_days"]:
		return None
	return getdate(add_days(doc.notice_on, r["notice_days"])) if doc.notice_on else None


def for_completion(student: str, program: str | None) -> dict | None:
	"""For completing the programme: None when it has no research component; otherwise whether the candidature is
	complete, and where it stands"""
	kind = research_of(program)
	if not kind:
		return None
	rows = frappe.get_all(
		DOCTYPE,
		filters={"student": student, "program": program, "status": ("not in", (WITHDRAWN, NOT_PASSED))},
		fields=["name", "status", "kind", "title"],
		order_by="creation desc",
		limit=1,
	)
	row = rows[0] if rows else None
	return {
		"kind": kind,
		"name": row.name if row else None,
		"status": row.status if row else None,
		"title": row.title if row else None,
		"completed": bool(row and row.status == COMPLETED),
	}


def outstanding_line(state: dict) -> str:
	"""What completion still waits for, in words"""
	if not state["name"]:
		return _("{0}: no research candidature yet").format(state["kind"])
	return _("{0}: {1}").format(state["kind"], state["status"].lower())


# --- the steps ---------------------------------------------------------------------------------------


def _get(name: str):
	return frappe.get_doc(DOCTYPE, name)


def _in(doc, *statuses):
	if doc.status not in statuses:
		frappe.throw(_("The candidature is {0}").format(doc.status.lower()))


def _note(doc, text: str):
	doc.add_comment("Info", text)


def _date(value, label: str):
	if not value:
		frappe.throw(_("Give the date {0}").format(label))
	if getdate(value) > getdate(nowdate()):
		frappe.throw(_("The date {0} cannot be in the future").format(label))
	return getdate(value)


def _reference(value: str | None) -> str:
	value = (value or "").strip()
	if not value:
		frappe.throw(_("Give the board's minute or resolution"))
	return value


def _supervisors(rows: list[dict], r: dict) -> list[dict]:
	out, seen = [], set()
	for row in rows or []:
		instructor = (row.get("instructor") or "").strip()
		if not instructor:
			continue
		if instructor in seen:
			frappe.throw(_("A supervisor is listed twice"))
		if not frappe.db.exists("Instructor", {"name": instructor, "status": ("!=", "Left")}):
			frappe.throw(_("{0} is not a current lecturer").format(instructor))
		seen.add(instructor)
		out.append({"instructor": instructor, "role": MAIN if row.get("role") == MAIN else CO})
	if len(out) < max(r["min_supervisors"], 1):
		frappe.throw(_("A candidature needs at least {0} supervisor(s)").format(max(r["min_supervisors"], 1)))
	if sum(1 for s in out if s["role"] == MAIN) != 1:
		frappe.throw(_("One supervisor is the main supervisor"))
	return out


def create(student: str, title: str, supervisors: list[dict], started_on: str | None = None, program: str | None = None):
	"""A new candidature, at the proposal, for the student's research programme"""
	from educore.academics.graduation import latest_programme

	r = rules()
	program = program or (latest_programme(student) or {}).get("program")
	kind = research_of(program)
	if not kind:
		frappe.throw(_("{0} has no research component (set it on the programme)").format(program or _("The student's programme")))
	if frappe.db.exists(DOCTYPE, {"student": student, "program": program, "status": ("in", OPEN)}):
		frappe.throw(_("The student already has a research candidature for {0}").format(program))
	title = (title or "").strip()
	if not title:
		frappe.throw(_("Give the working title"))
	started = getdate(started_on or nowdate())
	doc = frappe.get_doc(
		{
			"doctype": DOCTYPE,
			"student": student,
			"program": program,
			"kind": kind,
			"title": title,
			"status": PROPOSAL,
			"started_on": started,
			"ethics_status": ETHICS_PENDING,
			"supervisors": _supervisors(supervisors, r),
		}
	)
	doc.insert(ignore_permissions=True)
	return doc


def set_supervisors(name: str, supervisors: list[dict]):
	doc = _get(name)
	_in(doc, *OPEN)
	before = ", ".join(s.instructor_name or s.instructor for s in doc.supervisors)
	doc.set("supervisors", _supervisors(supervisors, rules()))
	doc.save(ignore_permissions=True)
	doc.reload()
	_note(doc, _("Supervisors changed from {0} to {1}").format(before, ", ".join(s.instructor_name or s.instructor for s in doc.supervisors)))
	return doc


def set_title(name: str, title: str):
	doc = _get(name)
	_in(doc, PROPOSAL, IN_PROGRESS)
	title = (title or "").strip()
	if not title:
		frappe.throw(_("Give the working title"))
	doc.title = title
	doc.save(ignore_permissions=True)
	return doc


def approve_proposal(name: str, approved_on: str, reference: str):
	doc = _get(name)
	_in(doc, PROPOSAL)
	doc.proposal_approved_on = _date(approved_on, _("the proposal was approved"))
	doc.proposal_reference = _reference(reference)
	doc.status = IN_PROGRESS
	doc.save(ignore_permissions=True)
	return doc


def record_ethics(name: str, status: str, reference: str | None = None, cleared_on: str | None = None):
	doc = _get(name)
	_in(doc, PROPOSAL, IN_PROGRESS, SUBMITTED, EXAMINATION)
	if status not in (ETHICS_PENDING, ETHICS_CLEARED, ETHICS_NOT_NEEDED):
		frappe.throw(_("Choose the ethics clearance"))
	doc.ethics_status = status
	if status == ETHICS_CLEARED:
		doc.ethics_reference = (reference or "").strip()
		if not doc.ethics_reference:
			frappe.throw(_("Give the ethics committee's reference"))
		doc.ethics_cleared_on = _date(cleared_on, _("ethics was cleared"))
	else:
		doc.ethics_reference, doc.ethics_cleared_on = None, None
	doc.save(ignore_permissions=True)
	return doc


def report_progress(name: str, period_end: str, rating: str, note: str):
	doc = _get(name)
	_in(doc, PROPOSAL, IN_PROGRESS)
	if rating not in RATINGS:
		frappe.throw(_("Choose how the candidate is progressing"))
	note = (note or "").strip()
	if not note:
		frappe.throw(_("Say how the research is going"))
	end = _date(period_end, _("the period ends"))
	if end < getdate(doc.started_on):
		frappe.throw(_("The period ends before the candidature started"))
	if any(getdate(p.period_end) == end for p in doc.progress_reports):
		frappe.throw(_("There is a report for the period ending {0} already").format(frappe.format(end, "Date")))
	doc.append("progress_reports", {"period_end": end, "rating": rating, "note": note, "reported_by": frappe.session.user, "reported_on": now_datetime()})
	doc.save(ignore_permissions=True)
	return doc


def give_notice(name: str, notice_on: str):
	doc = _get(name)
	_in(doc, IN_PROGRESS)
	doc.notice_on = _date(notice_on, _("notice was given"))
	doc.save(ignore_permissions=True)
	return doc


def _examiners(doc, rows: list[dict], r: dict) -> list[dict]:
	out, names = [], set()
	supervisors = {(s.instructor_name or "").strip().lower() for s in doc.supervisors}
	for row in rows or []:
		name = (row.get("examiner_name") or "").strip()
		if not name:
			continue
		if name.lower() in names:
			frappe.throw(_("{0} is listed twice").format(name))
		if name.lower() in supervisors:
			frappe.throw(_("{0} supervises the candidate and cannot examine the thesis").format(name))
		names.add(name.lower())
		out.append(
			{
				"examiner_name": name,
				"institution": (row.get("institution") or "").strip(),
				"external": 1 if cint(row.get("external")) else 0,
				"email": (row.get("email") or "").strip() or None,
			}
		)
	needed = examiners_needed(doc.program, r)
	if len(out) < needed:
		frappe.throw(_("The board appoints at least {0} examiners for this programme").format(needed))
	if sum(e["external"] for e in out) < r["external_examiners"]:
		frappe.throw(_("At least {0} examiner(s) come from outside the university").format(r["external_examiners"]))
	return out


def appoint_examiners(name: str, examiners: list[dict], appointed_on: str, reference: str):
	"""The board's examiners, once the candidate has given notice (or submitted)"""
	doc = _get(name)
	_in(doc, IN_PROGRESS, SUBMITTED)
	r = rules()
	if doc.status == IN_PROGRESS and r["notice_days"] and not doc.notice_on:
		frappe.throw(_("Examiners are appointed once the candidate has given notice of intention to submit"))
	doc.set("examiners", _examiners(doc, examiners, r))
	doc.examiners_appointed_on = _date(appointed_on, _("the examiners were appointed"))
	doc.examiners_reference = _reference(reference)
	if doc.status == SUBMITTED:
		doc.status = EXAMINATION
	doc.save(ignore_permissions=True)
	return doc


def submit(name: str, submitted_on: str):
	"""The thesis handed in for examination"""
	doc = _get(name)
	_in(doc, IN_PROGRESS)
	r = rules()
	on = _date(submitted_on, _("it was submitted"))
	if not doc.proposal_approved_on:
		frappe.throw(_("The proposal is not approved yet"))
	if r["notice_days"]:
		if not doc.notice_on:
			frappe.throw(_("The candidate gives notice of intention to submit first"))
		if on < earliest_submission(doc, r):
			frappe.throw(_("The thesis can be submitted from {0}, {1} days after the notice").format(frappe.format(earliest_submission(doc, r), "Date"), r["notice_days"]))
	if r["ethics_before_submission"] and doc.ethics_status == ETHICS_PENDING:
		frappe.throw(_("Ethics clearance is still pending"))
	doc.submitted_on = on
	doc.status = EXAMINATION if doc.examiners and doc.examiners_appointed_on else SUBMITTED
	doc.save(ignore_permissions=True)
	return doc


def examiner_report(name: str, row: str, recommendation: str, report_on: str):
	doc = _get(name)
	_in(doc, EXAMINATION)
	if recommendation not in OUTCOMES:
		frappe.throw(_("Choose the examiner's recommendation"))
	examiner = next((e for e in doc.examiners if e.name == row), None)
	if not examiner:
		frappe.throw(_("Not one of this thesis's examiners"))
	examiner.recommendation = recommendation
	examiner.report_on = _date(report_on, _("the report was received"))
	doc.save(ignore_permissions=True)
	return doc


def decide(name: str, outcome: str, decided_on: str, reference: str):
	"""The board's outcome, once every examiner has reported"""
	doc = _get(name)
	_in(doc, EXAMINATION)
	if outcome not in OUTCOMES:
		frappe.throw(_("Choose the outcome"))
	waiting = [e.examiner_name for e in doc.examiners if not e.recommendation]
	if waiting:
		frappe.throw(_("Still waiting for the report of {0}").format(", ".join(waiting)))
	r = rules()
	on = _date(decided_on, _("the outcome was decided"))
	doc.outcome, doc.outcome_on, doc.outcome_reference = outcome, on, _reference(reference)
	doc.corrections_due = None
	if outcome == ACCEPTED:
		doc.status = FINAL_COPY
	elif outcome in (MINOR, MAJOR):
		doc.status = CORRECTIONS
		doc.corrections_due = add_days(on, r["minor_corrections_days"] if outcome == MINOR else r["major_corrections_days"])
	elif outcome == RESUBMIT:
		# back to the research: submitted and examined again (the examiners and notice stay, the reports start over)
		doc.status = IN_PROGRESS
		_note(doc, _("Revise and resubmit, examined {0}").format(frappe.format(doc.submitted_on, "Date")))
		doc.submitted_on = None
		for e in doc.examiners:
			e.recommendation, e.report_on = None, None
	else:
		doc.status = NOT_PASSED
		doc.closed_on = on
	doc.save(ignore_permissions=True)
	return doc


def approve_corrections(name: str, approved_on: str):
	doc = _get(name)
	_in(doc, CORRECTIONS)
	doc.corrections_approved_on = _date(approved_on, _("the corrections were approved"))
	doc.status = FINAL_COPY
	doc.save(ignore_permissions=True)
	return doc


def lodge_final_copy(name: str, lodged_on: str):
	doc = _get(name)
	_in(doc, FINAL_COPY)
	doc.final_copy_on = _date(lodged_on, _("the final copy was lodged"))
	doc.status = COMPLETED
	doc.save(ignore_permissions=True)
	return doc


def withdraw(name: str, note: str):
	doc = _get(name)
	_in(doc, *OPEN)
	note = (note or "").strip()
	if not note:
		frappe.throw(_("Say why"))
	doc.status, doc.closed_on, doc.close_note = WITHDRAWN, getdate(nowdate()), note
	doc.save(ignore_permissions=True)
	return doc
