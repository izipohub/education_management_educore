"""Postgraduate research candidatures (educore.academics.research): kept by the faculty and registry offices, the
board's decisions recorded by the approval matrix's "research_board" (the Registrar and the Dean by default), progress
reported by the supervisors.

Who sees what: the Registrar every campus; the faculty and registry offices, deans and heads of department their
campuses; a lecturer the candidates they supervise. The Registrar sets the rules (Research Settings).
"""

import frappe
from frappe import _
from frappe.utils import cint, getdate, nowdate

from educore.academics import research as rs
from educore.access import approvals

OFFICE_ROLES = ("Faculty Officer", "Registry Officer", "Registrar")
READ_ROLES = (*OFFICE_ROLES, "Dean", "Head of Department")
RULES_ROLES = ("Registrar",)
#: Research Settings, as the API reads and saves them
RULE_FIELDS = tuple(rs.DEFAULTS)


def _has(roles) -> bool:
	return bool(set(frappe.get_roles()) & set(roles))


def _my_instructors() -> list[str]:
	from educore.academics.lecturers import instructors_of

	return instructors_of(frappe.session.user)


def _supervised() -> set[str]:
	instructors = _my_instructors()
	if not instructors:
		return set()
	return set(frappe.get_all("Research Supervisor", filters={"instructor": ("in", instructors), "parenttype": rs.DOCTYPE}, pluck="parent"))


def _office_campuses() -> set[str] | None:
	"""None: every campus (the Registrar)"""
	if _has(RULES_ROLES):
		return None
	from educore.access.scope import campuses

	return campuses()


def _readable(doc) -> bool:
	if _has((*READ_ROLES, *approvals.holders(rs.BOARD))):
		mine = _office_campuses()
		if mine is None or doc.campus in mine:
			return True
	return doc.name in _supervised()


def _get(name: str, roles=None):
	doc = frappe.get_doc(rs.DOCTYPE, name)
	if not _readable(doc):
		frappe.throw(_("Not one of your research candidatures"), frappe.PermissionError)
	if roles and not _has(roles):
		frappe.throw(_("The faculty or registry office keeps research candidatures"), frappe.PermissionError)
	return doc


def _require_office():
	if not _has(OFFICE_ROLES):
		frappe.throw(_("The faculty or registry office keeps research candidatures"), frappe.PermissionError)


def _is_supervisor(doc) -> bool:
	return bool(set(_my_instructors()) & {s.instructor for s in doc.supervisors})


def _date(value) -> str | None:
	return str(value) if value else None


def _out(doc) -> dict:
	r = rs.rules()
	due = rs.next_report_due(doc, r)
	earliest = rs.earliest_submission(doc, r)
	return {
		**{
			f: doc.get(f)
			for f in (
				"name", "student", "student_name", "program", "campus", "status", "kind", "title", "proposal_reference",
				"ethics_status", "ethics_reference", "examiners_reference", "outcome", "outcome_reference", "close_note",
			)
		},
		**{
			f: _date(doc.get(f))
			for f in (
				"started_on", "proposal_approved_on", "ethics_cleared_on", "notice_on", "submitted_on", "examiners_appointed_on",
				"outcome_on", "corrections_due", "corrections_approved_on", "final_copy_on", "closed_on",
			)
		},
		"supervisors": [{"instructor": s.instructor, "instructor_name": s.instructor_name, "role": s.role} for s in doc.supervisors],
		"progress_reports": [
			{
				"period_end": _date(p.period_end),
				"rating": p.rating,
				"note": p.note,
				"reported_by": frappe.utils.get_fullname(p.reported_by) if p.reported_by else None,
				"reported_on": _date(p.reported_on),
			}
			for p in sorted(doc.progress_reports, key=lambda p: getdate(p.period_end), reverse=True)
		],
		"examiners": [
			{
				"row": e.name,
				"examiner_name": e.examiner_name,
				"institution": e.institution,
				"external": bool(e.external),
				"email": e.email,
				"report_on": _date(e.report_on),
				"recommendation": e.recommendation or None,
			}
			for e in doc.examiners
		],
		"report_due": _date(due),
		"report_overdue": bool(due and due < getdate(nowdate())),
		"at_risk": rs.at_risk(doc, r),
		"earliest_submission": _date(earliest),
		"examiners_needed": rs.examiners_needed(doc.program, r),
		"external_examiners": r["external_examiners"],
		"ethics_before_submission": bool(r["ethics_before_submission"]),
		"notice_days": r["notice_days"],
		"corrections_overdue": bool(doc.status == rs.CORRECTIONS and doc.corrections_due and getdate(doc.corrections_due) < getdate(nowdate())),
		"can_keep": _has(OFFICE_ROLES),
		"can_decide": approvals.can(rs.BOARD),
		"can_report": doc.status in (rs.PROPOSAL, rs.IN_PROGRESS) and (_is_supervisor(doc) or _has(OFFICE_ROLES)),
	}


@frappe.whitelist(methods=["GET"])
def candidatures() -> dict:
	"""The candidatures in scope (a lecturer: those they supervise), with where each stands"""
	office = _has((*READ_ROLES, *approvals.holders(rs.BOARD)))
	supervised = _supervised()
	if not office and not supervised and not _my_instructors():
		frappe.throw(_("Research candidatures are the faculty's"), frappe.PermissionError)
	filters = {}
	if office:
		mine = _office_campuses()
		if mine is not None:
			filters["campus"] = ("in", list(mine) or [""])
	else:
		filters["name"] = ("in", list(supervised) or [""])
	names = frappe.get_all(rs.DOCTYPE, filters=filters, pluck="name", order_by="modified desc", limit=500)
	if office and supervised:
		names = list(dict.fromkeys([*names, *supervised]))
	rows = []
	for name in names:
		doc = frappe.get_doc(rs.DOCTYPE, name)
		o = _out(doc)
		rows.append(
			{
				k: o[k]
				for k in (
					"name", "student", "student_name", "program", "campus", "status", "kind", "title", "started_on",
					"report_due", "report_overdue", "at_risk", "corrections_due", "corrections_overdue",
				)
			}
			| {"supervisor": next((s["instructor_name"] for s in o["supervisors"] if s["role"] == rs.MAIN), None)}
		)
	return {"rows": rows, "rules": rs.rules(), "can_keep": _has(OFFICE_ROLES), "can_set_rules": _has(RULES_ROLES)}


@frappe.whitelist(methods=["GET"])
def candidature(name: str) -> dict:
	return _out(_get(name))


@frappe.whitelist(methods=["GET"])
def find_students(search: str) -> list[dict]:
	"""Students in scope whose programme has a research component"""
	_require_office()
	programs = frappe.get_all("Program", filters={"educore_research": ("is", "set")}, pluck="name")
	if not programs:
		return []
	like = f"%{(search or '').strip()}%"
	rows = frappe.db.sql(
		"""select distinct s.name, s.student_name, s.campus, pe.program
		from tabStudent s join `tabProgram Enrollment` pe on pe.student = s.name and pe.docstatus = 1
		where pe.program in %(programs)s and s.enabled = 1 and (s.student_name like %(like)s or s.name like %(like)s)
		order by s.student_name limit 20""",
		{"programs": programs, "like": like},
		as_dict=True,
	)
	mine = _office_campuses()
	return [r for r in rows if mine is None or r.campus in mine]


@frappe.whitelist(methods=["GET"])
def lecturers() -> list[dict]:
	"""The current lecturers, to choose supervisors from"""
	_require_office()
	return frappe.get_all("Instructor", filters={"status": ("!=", "Left")}, fields=["name", "instructor_name"], order_by="instructor_name asc", limit=0)


def _rows(value) -> list[dict]:
	return frappe.parse_json(value) if isinstance(value, str) else (value or [])


@frappe.whitelist(methods=["POST"])
def create(student: str, title: str, supervisors, started_on: str | None = None) -> dict:
	_require_office()
	mine = _office_campuses()
	if mine is not None and frappe.db.get_value("Student", student, "campus") not in mine:
		frappe.throw(_("Not a student of your campus"), frappe.PermissionError)
	return _out(rs.create(student, title, _rows(supervisors), started_on))


@frappe.whitelist(methods=["POST"])
def set_supervisors(name: str, supervisors) -> dict:
	_get(name, OFFICE_ROLES)
	return _out(rs.set_supervisors(name, _rows(supervisors)))


@frappe.whitelist(methods=["POST"])
def set_title(name: str, title: str) -> dict:
	_get(name, OFFICE_ROLES)
	return _out(rs.set_title(name, title))


@frappe.whitelist(methods=["POST"])
def record_ethics(name: str, status: str, reference: str | None = None, cleared_on: str | None = None) -> dict:
	_get(name, OFFICE_ROLES)
	return _out(rs.record_ethics(name, status, reference, cleared_on))


@frappe.whitelist(methods=["POST"])
def report_progress(name: str, period_end: str, rating: str, note: str) -> dict:
	doc = _get(name)
	if not (_is_supervisor(doc) or _has(OFFICE_ROLES)):
		frappe.throw(_("A supervisor reports on the candidate's progress"), frappe.PermissionError)
	return _out(rs.report_progress(name, period_end, rating, note))


@frappe.whitelist(methods=["POST"])
def give_notice(name: str, notice_on: str) -> dict:
	_get(name, OFFICE_ROLES)
	return _out(rs.give_notice(name, notice_on))


@frappe.whitelist(methods=["POST"])
def submit(name: str, submitted_on: str) -> dict:
	_get(name, OFFICE_ROLES)
	return _out(rs.submit(name, submitted_on))


@frappe.whitelist(methods=["POST"])
def examiner_report(name: str, row: str, recommendation: str, report_on: str) -> dict:
	_get(name, OFFICE_ROLES)
	return _out(rs.examiner_report(name, row, recommendation, report_on))


@frappe.whitelist(methods=["POST"])
def approve_corrections(name: str, approved_on: str) -> dict:
	_get(name, OFFICE_ROLES)
	return _out(rs.approve_corrections(name, approved_on))


@frappe.whitelist(methods=["POST"])
def lodge_final_copy(name: str, lodged_on: str) -> dict:
	_get(name, OFFICE_ROLES)
	return _out(rs.lodge_final_copy(name, lodged_on))


@frappe.whitelist(methods=["POST"])
def withdraw(name: str, note: str) -> dict:
	_get(name, OFFICE_ROLES)
	return _out(rs.withdraw(name, note))


# --- the board's decisions ---------------------------------------------------------------------------


def _board(name: str):
	_get(name)
	approvals.require(rs.BOARD)


@frappe.whitelist(methods=["POST"])
def approve_proposal(name: str, approved_on: str, reference: str) -> dict:
	_board(name)
	return _out(rs.approve_proposal(name, approved_on, reference))


@frappe.whitelist(methods=["POST"])
def appoint_examiners(name: str, examiners, appointed_on: str, reference: str) -> dict:
	_board(name)
	return _out(rs.appoint_examiners(name, _rows(examiners), appointed_on, reference))


@frappe.whitelist(methods=["POST"])
def decide(name: str, outcome: str, decided_on: str, reference: str) -> dict:
	_board(name)
	return _out(rs.decide(name, outcome, decided_on, reference))


# --- the rules (the Registrar) -----------------------------------------------------------------------


@frappe.whitelist(methods=["POST"])
def save_rules(data) -> dict:
	if not _has(RULES_ROLES):
		frappe.throw(_("The Registrar sets the research rules"), frappe.PermissionError)
	data = frappe.parse_json(data) if isinstance(data, str) else (data or {})
	values = {}
	for field in RULE_FIELDS:
		if field not in data:
			continue
		value = cint(data[field])
		if value < 0:
			frappe.throw(_("A number in the research rules cannot be negative"))
		values[field] = 1 if field == "ethics_before_submission" and value else value
	merged = {**rs.rules(), **values}
	if merged["min_supervisors"] < 1:
		frappe.throw(_("A candidature has at least one supervisor"))
	if merged["examiners_masters"] < 1 or merged["examiners_doctoral"] < 1:
		frappe.throw(_("A thesis has at least one examiner"))
	if merged["external_examiners"] > min(merged["examiners_masters"], merged["examiners_doctoral"]):
		frappe.throw(_("The examiners from outside cannot be more than the examiners appointed"))
	for field, value in values.items():
		frappe.db.set_single_value(rs.SETTINGS, field, value)
	return rs.rules()
