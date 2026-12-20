"""Who may sit the examinations: fee clearance for sitting, one-off exceptions, and the examination permit.

Each university's rules (Examination Settings, examination permits):
- sitting_clearance: whether a student must be financially cleared (educore.finance.clearance: what they owe and
  any active hold) to sit. "Not checked"; "Shown" (default): the student and the Examinations Office see who is not
  cleared, nobody is barred; "Required": a student not cleared gets no permit and is listed as barred.
- exam_permits: students print a permit for the session (default off: the student card alone is enough).
- permit_days_before: the permit can be printed this many days before the session's first day (default 7).

The Examinations Officer can let one student sit one paper with a reason (a payment still clearing): a Sitting
Exception, kept as the record. A student admitted on CA and on the class list is a sitter (educore.academics.
exam_timetable.sitters); this module adds the clearance on top.

Not yet: seat numbers, separate rooms for students with accommodations, and scanning permits at the door.
"""

import frappe
from frappe import _
from frappe.utils import add_days, cint, getdate, now_datetime, nowdate

NOT_CHECKED, SHOWN, REQUIRED = "Not checked", "Shown", "Required"
SETTINGS = "Examination Settings"
#: who grants a one-off exception and sees who is not cleared
OFFICE_ROLES = ("Examinations Officer", "Registrar")


def rule() -> str:
	value = frappe.db.get_single_value(SETTINGS, "sitting_clearance")
	return value if value in (NOT_CHECKED, SHOWN, REQUIRED) else SHOWN


def permits_on() -> bool:
	return bool(cint(frappe.db.get_single_value(SETTINGS, "exam_permits")))


def days_before() -> int:
	value = frappe.db.get_single_value(SETTINGS, "permit_days_before")
	return 7 if value is None else cint(value)


def is_office(user: str | None = None) -> bool:
	return bool(set(frappe.get_roles(user)) & set(OFFICE_ROLES))


def excepted(student: str, paper: str) -> bool:
	return bool(frappe.db.exists("Sitting Exception", {"student": student, "paper": paper}))


def reasons(student: str) -> list[str]:
	"""Why the student is not cleared to sit, in plain words (empty: cleared, or clearance not checked)"""
	if rule() == NOT_CHECKED:
		return []
	from educore.finance import clearance

	return clearance.status(student)["reasons"]


def barred(student: str, paper: str, not_cleared: list[str] | None = None) -> bool:
	"""The student may not sit this paper: clearance required, not cleared, and no exception for it"""
	if rule() != REQUIRED:
		return False
	not_cleared = reasons(student) if not_cleared is None else not_cleared
	return bool(not_cleared) and not excepted(student, paper)


def of_student(student: str, papers: list[dict]) -> dict:
	"""The student's papers (educore.academics.exam_timetable.of_student) with whether each may be sat, why not, and
	whether the permit can be printed"""
	why = reasons(student)
	out = []
	for p in papers:
		out.append({**p, "barred": barred(student, p["name"], why), "excepted": bool(why) and excepted(student, p["name"])})
	sessions = sorted({p["session"] for p in out})
	return {
		"rule": rule(),
		"cleared": not why,
		"reasons": why,
		"papers": out,
		"permits": [_permit_state(student, s, [p for p in out if p["session"] == s]) for s in sessions] if permits_on() else [],
	}


def _first_day(session: str):
	return getdate(frappe.db.get_value("Examination Session", session, "starts_on"))


def _permit_state(student: str, session: str, papers: list[dict]) -> dict:
	opens = add_days(_first_day(session), -days_before())
	to_sit = [p for p in papers if not p["barred"] and not p.get("written")]
	return {
		"session": session,
		"opens_on": str(opens),
		"available": getdate(nowdate()) >= opens and bool(to_sit),
		"papers": len(to_sit),
	}


def permit_papers(student: str, session: str) -> list[dict]:
	"""The papers the permit lists; refused before it opens, or with nothing the student may sit"""
	from educore.academics import exam_timetable

	if not permits_on():
		frappe.throw(_("The university does not use examination permits: bring your student card"))
	papers = [p for p in exam_timetable.of_student(student) if p["session"] == session]
	state = of_student(student, papers)
	permit = next((p for p in state["permits"] if p["session"] == session), None)
	if not permit or getdate(nowdate()) < getdate(permit["opens_on"]):
		frappe.throw(_("The permit for this session can be printed from {0}").format(frappe.format(permit["opens_on"] if permit else _first_day(session), "Date")))
	sit = [p for p in state["papers"] if not p["barred"]]
	if not sit:
		frappe.throw(_("You may not sit any paper this session: {0}").format("; ".join(state["reasons"])))
	return sit


def grant(student: str, paper: str, reason: str) -> str:
	"""The Examinations Officer lets one student sit one paper (a payment still clearing)"""
	if not is_office():
		frappe.throw(_("The Examinations Office grants an exception to sit"), frappe.PermissionError)
	if not (reason or "").strip():
		frappe.throw(_("Say why the student may sit"))
	if frappe.db.get_value("Student", student, "user") == frappe.session.user:
		frappe.throw(_("Not for yourself"), frappe.PermissionError)
	existing = frappe.db.get_value("Sitting Exception", {"student": student, "paper": paper})
	if existing:
		return existing
	doc = frappe.get_doc(
		{
			"doctype": "Sitting Exception",
			"student": student,
			"paper": paper,
			"reason": reason.strip(),
			"granted_by": frappe.session.user,
			"granted_on": now_datetime(),
		}
	)
	doc.flags.educore_write = True
	return doc.insert(ignore_permissions=True).name


def not_cleared(paper: str) -> list[dict]:
	"""For the Examinations Office: the paper's sitters who are not cleared, why, and any exception"""
	from educore.academics import exam_timetable

	if not is_office():
		frappe.throw(_("The Examinations Office sees who is not cleared to sit"), frappe.PermissionError)
	if rule() == NOT_CHECKED:
		return []
	p = frappe.db.get_value("Examination Paper", paper, ["student_group", "session"], as_dict=True)
	out = []
	for student in sorted(exam_timetable.sitters(p.student_group, exam_timetable.kind_of(p.session))):
		why = reasons(student)
		if why:
			out.append(
				{
					"student": student,
					"student_name": frappe.db.get_value("Student", student, "student_name"),
					"reasons": why,
					"excepted": excepted(student, paper),
					"barred": barred(student, paper, why),
				}
			)
	return out
