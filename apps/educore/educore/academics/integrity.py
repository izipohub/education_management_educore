"""The examination room and academic misconduct: what happened at each paper, and cheating or plagiarism decided by
the faculty.

Sitting registers (one per examination paper):
1. After the paper, an invigilator of the paper (the one who files it is recorded as the chief invigilator) or the
   campus's Examinations Officer opens its register: everyone who sits the paper, marked as having written it.
2. They mark who was absent, who arrived late or left early, and record incidents: suspected misconduct (naming the
   student and what they are suspected of), illness, a disturbance, an error in the paper.
3. Filing it (within the university's number of days, Institution Settings) marks the absent students absent on the
   class's mark sheet while its marks are a draft, opens an academic misconduct case for each suspected misconduct
   and tells the campus's Examinations Officer. The Examinations Officer may reopen a filed register to correct it.

Academic misconduct cases:
1. The lecturer of the class, an invigilator (through the register), the Examinations Officer of the campus or the
   faculty's Head of Department or Dean reports suspected cheating or plagiarism in an assessment: Reported. The
   student is told (a rule the university can switch off).
2. The Examinations Officer or the faculty looks into it, with the student's response: Investigating.
3. The holder of the "Academic misconduct" approval (the Dean by default; educore.access.approvals), in the
   course's faculty and never the person who reported it, decides: not responsible (Dismissed), or responsible with
   a sanction: a warning, zero for the assessment, the module failed, the result withheld (the last two only where
   the university allows them), or referred to the disciplinary process (a Disciplinary Case is opened). The
   student is told the decision.
4. A sanction that changes results goes to the campus's Examinations Officer to apply to the class's results, who
   records how it was applied (a result amendment once results are published).

Cases are confidential: the student, whoever reported it, the campus's Examinations Officer, the faculty's
deciders and the Registrar.
"""

import json

import frappe
from frappe import _
from frappe.utils import add_days, cint, getdate, now_datetime, nowdate

from educore.access import approvals
from educore.institution import rules

REGISTER, CASE = "Examination Sitting Register", "Academic Misconduct Case"
APPROVAL = "academic_misconduct"
EXAMS = ("Examinations Officer",)
KEEPERS = ("Registrar",)
FACULTY = ("Head of Department", "Dean")
DRAFT, FILED = "Draft", "Filed"
PRESENT, ABSENT, LATE, LEFT = "Present", "Absent", "Arrived late", "Left early"
ATTENDANCE = (PRESENT, ABSENT, LATE, LEFT)
SUSPECTED = "Suspected misconduct"
INCIDENTS = (SUSPECTED, "Illness", "Disturbance", "Error in the paper", "Other")
EXAM_KINDS = ("Copying", "Unauthorised material", "Impersonation", "Collusion", "Other")
KINDS = ("Copying", "Unauthorised material", "Impersonation", "Plagiarism", "Collusion", "Other")
REPORTED, INVESTIGATING, DECIDED, DISMISSED = "Reported", "Investigating", "Decided", "Dismissed"
OPEN = (REPORTED, INVESTIGATING)
RESPONSIBLE, NOT_RESPONSIBLE = "Responsible", "Not responsible"
WARNING, ZERO, FAILED, WITHHELD, REFERRED = (
	"Warning", "Zero for the assessment", "Module failed", "Result withheld", "Referred to discipline",
)
#: sanctions the Examinations Officer applies to the class's results
CHANGES_RESULTS = (ZERO, FAILED, WITHHELD)
EXAMINATION = "Examination"


def _has(roles, user: str | None = None) -> bool:
	return bool(set(frappe.get_roles(user)) & set(roles))


def _save(doc):
	doc.flags.educore_write = True
	doc.insert(ignore_permissions=True) if doc.is_new() else doc.save(ignore_permissions=True)
	return doc


def _text(value: str | None, message: str) -> str:
	value = (value or "").strip()
	if not value:
		frappe.throw(message)
	return value


def _rows(value) -> list:
	if isinstance(value, str):
		value = json.loads(value or "[]")
	return list(value or [])


# --- scope -----------------------------------------------------------------------------------------------


def _campuses_of(user: str) -> set[str] | None:
	"""The campuses a user works on (their User Permissions on Campus); None: every campus"""
	allowed = frappe.get_all("User Permission", filters={"user": user, "allow": "Campus"}, pluck="for_value")
	return set(allowed) if allowed else None


def _on_campus(user: str, campus: str | None) -> bool:
	allowed = _campuses_of(user)
	return allowed is None or campus in allowed


def _units_of(user: str) -> set[str] | None:
	"""The academic units a user works on (their User Permissions on Department); None: every unit"""
	allowed = frappe.get_all("User Permission", filters={"user": user, "allow": "Department"}, pluck="for_value")
	return set(allowed) if allowed else None


def _in_faculty(user: str, department: str | None) -> bool:
	"""Whether the department is in the user's faculty: a unit they are given, or one inside it"""
	allowed = _units_of(user)
	if allowed is None:
		return True
	unit = department
	while unit:
		if unit in allowed:
			return True
		unit = frappe.get_cached_value("Department", unit, "parent_department")
	return False


def _exams_officer(user: str, campus: str | None) -> bool:
	return _has(EXAMS, user) and _on_campus(user, campus)


def exams_officers(campus: str | None) -> list[str]:
	users = frappe.get_all("Has Role", filters={"role": ("in", EXAMS), "parenttype": "User"}, pluck="parent", distinct=True)
	return [u for u in users if _on_campus(u, campus)]


def _tell(users, subject: str, message: str, link: str, doc):
	from educore import notifications

	for user in set(u for u in users if u and u != frappe.session.user):
		notifications.post(user, subject, message, link, doc)


# --- sitting registers -----------------------------------------------------------------------------------


def _invigilates(paper, user: str) -> bool:
	return user in {r.user for r in paper.invigilators}


def can_file(paper, user: str | None = None) -> bool:
	user = user or frappe.session.user
	return _invigilates(paper, user) or _exams_officer(user, paper.campus)


def _paper(name: str):
	if not frappe.db.exists("Examination Paper", name):
		frappe.throw(_("There is no such examination paper"))
	return frappe.get_doc("Examination Paper", name)


def due_on(exam_date) -> str:
	return str(add_days(getdate(exam_date), cint(rules.number("register_due_days"))))


def open_register(paper: str):
	"""The paper's register, started with everyone who sits it marked as having written it"""
	p = _paper(paper)
	if not can_file(p):
		frappe.throw(_("Only the paper's invigilators or the campus's Examinations Officer keep its register"), frappe.PermissionError)
	existing = frappe.db.get_value(REGISTER, {"paper": paper})
	if existing:
		return frappe.get_doc(REGISTER, existing)
	if getdate(p.exam_date) > getdate(nowdate()):
		frappe.throw(_("The register is kept on the day of the paper"))
	from educore.academics import exam_timetable

	sitting = sorted(exam_timetable.sitters(p.student_group, exam_timetable.kind_of(p.session)))
	names = dict(frappe.get_all("Student", filters={"name": ("in", sitting or [""])}, fields=["name", "student_name"], as_list=True))
	doc = frappe.get_doc(
		{
			"doctype": REGISTER,
			"paper": p.name,
			"session": p.session,
			"student_group": p.student_group,
			"course": p.course,
			"course_name": frappe.db.get_value("Course", p.course, "course_name") or p.course,
			"campus": p.campus,
			"exam_date": p.exam_date,
			"status": DRAFT,
			"entries": [{"student": s, "student_name": names.get(s) or s, "attendance": PRESENT} for s in sitting],
		}
	)
	return _save(doc)


def _register(name: str, *statuses):
	doc = frappe.get_doc(REGISTER, name)
	if not can_file(_paper(doc.paper)):
		frappe.throw(_("Only the paper's invigilators or the campus's Examinations Officer keep its register"), frappe.PermissionError)
	if statuses and doc.status not in statuses:
		frappe.throw(_("This register is {0}").format(doc.status.lower()))
	return doc


def save_register(name: str, entries=None, incidents=None, remarks: str | None = None):
	"""Attendance and incidents, while the register is a draft"""
	doc = _register(name, DRAFT)
	on_register = {e.student: e for e in doc.entries}
	for row in _rows(entries):
		entry = on_register.get(row.get("student"))
		if not entry:
			frappe.throw(_("{0} does not sit this paper").format(row.get("student")))
		if row.get("attendance") not in ATTENDANCE:
			frappe.throw(_("Choose present, absent, arrived late or left early"))
		entry.attendance = row["attendance"]
		entry.at = row.get("at") or None if row["attendance"] in (LATE, LEFT) else None
		entry.note = (row.get("note") or "").strip()
		if entry.attendance in (LATE, LEFT) and not entry.at:
			frappe.throw(_("Give the time {0} arrived or left").format(entry.student_name))
	if incidents is not None:
		kept = {i.name: i for i in doc.incidents if i.misconduct_case}
		rows = []
		for row in _rows(incidents):
			if row.get("name") in kept:
				rows.append(kept.pop(row["name"]).as_dict())
				continue
			if row.get("kind") not in INCIDENTS:
				frappe.throw(_("Choose what happened"))
			student = row.get("student") or None
			if student and student not in on_register:
				frappe.throw(_("{0} does not sit this paper").format(student))
			if row["kind"] == SUSPECTED:
				if not student:
					frappe.throw(_("Name the student suspected of misconduct"))
				if row.get("misconduct_kind") not in EXAM_KINDS:
					frappe.throw(_("Say what the student is suspected of"))
			rows.append(
				{
					"kind": row["kind"],
					"misconduct_kind": row.get("misconduct_kind") if row["kind"] == SUSPECTED else None,
					"student": student,
					"student_name": on_register[student].student_name if student else None,
					"at": row.get("at") or None,
					"description": _text(row.get("description"), _("Describe what happened")),
				}
			)
		# an incident that already opened a case stays on the register
		rows += [i.as_dict() for i in kept.values()]
		doc.set("incidents", [{k: r.get(k) for k in ("kind", "misconduct_kind", "student", "student_name", "at", "description", "misconduct_case")} for r in rows])
	if remarks is not None:
		doc.remarks = remarks.strip()
	return _save(doc)


def file_register(name: str):
	"""Filed by the chief invigilator: absences go to the mark sheet and suspected misconduct becomes a case"""
	doc = _register(name, DRAFT)
	doc.update(
		{
			"status": FILED,
			"chief_invigilator": frappe.session.user,
			"filed_on": now_datetime(),
			"absent": sum(1 for e in doc.entries if e.attendance == ABSENT),
			"present": sum(1 for e in doc.entries if e.attendance != ABSENT),
		}
	)
	_save(doc)
	marked = _absences_to_marks(doc) if rules.on("register_marks_absent") else 0
	opened = 0
	if rules.on("incidents_open_cases"):
		for incident in doc.incidents:
			if incident.kind == SUSPECTED and incident.student and not incident.misconduct_case:
				case = _open_case(
					student=incident.student,
					student_group=doc.student_group,
					assessment=EXAMINATION,
					kind=incident.misconduct_kind or "Other",
					description=incident.description,
					incident_date=doc.exam_date,
					paper=doc.paper,
					register=doc.name,
				)
				frappe.db.set_value("Examination Incident", incident.name, "misconduct_case", case.name)
				opened += 1
	_tell(
		exams_officers(doc.campus),
		_("Sitting register filed: {0}").format(doc.course_name),
		_("{0} wrote, {1} absent, {2} incidents").format(doc.present, doc.absent, len(doc.incidents)),
		f"/exam-registers?register={doc.name}",
		doc,
	)
	doc.reload()
	return {"register": doc, "marked_absent": marked, "cases": opened}


def _absences_to_marks(doc) -> int:
	"""Mark the absent students absent on the class's mark sheet while its marks are a draft (a main sitting only:
	a supplementary sitting's marks are entered by the examinations office)"""
	from educore.academics import exam_timetable

	if exam_timetable.kind_of(doc.session) != exam_timetable.MAIN:
		return 0
	sheet = frappe.db.get_value("Mark Sheet", {"student_group": doc.student_group}, ["name", "status"], as_dict=True)
	if not sheet or sheet.status != "Draft":
		return 0
	absent = {e.student for e in doc.entries if e.attendance == ABSENT}
	marked = 0
	for row in frappe.get_all("Mark Sheet Entry", filters={"parent": sheet.name, "student": ("in", list(absent) or [""])}, fields=["name", "exam_mark", "absent"]):
		if not row.absent and not (row.exam_mark or "").strip():
			frappe.db.set_value("Mark Sheet Entry", row.name, "absent", 1)
			marked += 1
	return marked


def reopen_register(name: str, note: str):
	"""The Examinations Officer reopens a filed register to correct it; cases it opened stay open"""
	doc = frappe.get_doc(REGISTER, name)
	if not _exams_officer(frappe.session.user, doc.campus):
		frappe.throw(_("Only the campus's Examinations Officer reopens a filed register"), frappe.PermissionError)
	if doc.status != FILED:
		frappe.throw(_("This register is not filed yet"))
	doc.update({"status": DRAFT, "reopen_note": _text(note, _("Say what needs correcting"))})
	_save(doc)
	invigilators = [r.user for r in _paper(doc.paper).invigilators]
	_tell([doc.chief_invigilator, *invigilators], _("Sitting register reopened: {0}").format(doc.course_name), doc.reopen_note, f"/exam-registers?register={doc.name}", doc)
	return doc


def describe_register(doc) -> dict:
	return {
		"name": doc.name,
		"paper": doc.paper,
		"course_name": doc.course_name,
		"student_group": doc.student_group,
		"campus": doc.campus,
		"exam_date": str(doc.exam_date),
		"due_on": due_on(doc.exam_date),
		"status": doc.status,
		"chief_invigilator": frappe.utils.get_fullname(doc.chief_invigilator) if doc.chief_invigilator else None,
		"filed_on": str(doc.filed_on) if doc.filed_on else None,
		"present": doc.present,
		"absent": doc.absent,
		"reopen_note": doc.reopen_note,
		"remarks": doc.remarks,
		"entries": [{"student": e.student, "student_name": e.student_name, "attendance": e.attendance, "at": str(e.at) if e.at else None, "note": e.note} for e in doc.entries],
		"incidents": [
			{
				"name": i.name, "kind": i.kind, "misconduct_kind": i.misconduct_kind, "student": i.student,
				"student_name": i.student_name, "at": str(i.at) if i.at else None, "description": i.description,
				"misconduct_case": i.misconduct_case,
			}
			for i in doc.incidents
		],
		"can_edit": doc.status == DRAFT and can_file(_paper(doc.paper)),
		"can_reopen": doc.status == FILED and _exams_officer(frappe.session.user, doc.campus),
	}


def _written_papers(filters: dict) -> list[dict]:
	from educore.academics import exam_timetable

	sessions = [s.name for s in exam_timetable.published_sessions()]
	if not sessions:
		return []
	rows = exam_timetable.papers({**filters, "session": ("in", sessions), "exam_date": ("<=", nowdate())})
	registers = {
		r.paper: r
		for r in frappe.get_all(REGISTER, filters={"paper": ("in", [p["name"] for p in rows] or [""])}, fields=["name", "paper", "status"])
	}
	today = getdate(nowdate())
	for p in rows:
		r = registers.get(p["name"])
		p["register"] = r.name if r else None
		p["register_status"] = r.status if r else None
		p["due_on"] = due_on(p["exam_date"])
		p["overdue"] = (not r or r.status != FILED) and getdate(p["due_on"]) < today
	return sorted(rows, key=lambda p: (p["register_status"] == FILED, p["exam_date"]), reverse=False)


def papers_to_register(user: str | None = None) -> dict:
	"""The written papers this user invigilated, and for the Examinations Officer every written paper on their campuses"""
	user = user or frappe.session.user
	mine = frappe.get_all("Examination Invigilator", filters={"user": user, "parenttype": "Examination Paper"}, pluck="parent")
	out = {"duties": _written_papers({"name": ("in", mine or [""])}), "campus": []}
	if _has(EXAMS, user):
		allowed = _campuses_of(user)
		out["campus"] = _written_papers({"campus": ("in", list(allowed))} if allowed is not None else {})
	return out


def to_file(user: str | None = None) -> int:
	return sum(1 for p in papers_to_register(user)["duties"] if p["register_status"] != FILED)


def overdue(user: str | None = None) -> int:
	return sum(1 for p in papers_to_register(user)["campus"] if p["overdue"])


# --- academic misconduct cases ---------------------------------------------------------------------------


def _group(name: str) -> dict:
	g = frappe.db.get_value("Student Group", name, ["name", "course", "campus"], as_dict=True)
	if not g:
		frappe.throw(_("There is no such class"))
	return g


def can_report(student_group: str, user: str | None = None) -> bool:
	"""The class's lecturer, the campus's Examinations Officer, or the faculty's Head of Department or Dean"""
	user = user or frappe.session.user
	g = _group(student_group)
	from educore.academics import lecturers, timetable

	if set(lecturers.instructors_of(user)) & set(timetable.lecturers(student_group)):
		return True
	if _exams_officer(user, g.campus):
		return True
	department = frappe.db.get_value("Course", g.course, "department")
	return _has(FACULTY, user) and _in_faculty(user, department)


def _open_case(student, student_group, assessment, kind, description, incident_date, paper=None, register=None):
	g = _group(student_group)
	from educore.academics import timetable

	if student not in timetable.students(student_group) and not register:
		frappe.throw(_("{0} is not in this class").format(student))
	if kind not in KINDS:
		frappe.throw(_("Say what the student is suspected of"))
	if getdate(incident_date) > getdate(nowdate()):
		frappe.throw(_("The date cannot be in the future"))
	doc = frappe.get_doc(
		{
			"doctype": CASE,
			"student": student,
			"student_name": frappe.db.get_value("Student", student, "student_name"),
			"campus": g.campus,
			"student_group": student_group,
			"course": g.course,
			"course_name": frappe.db.get_value("Course", g.course, "course_name") or g.course,
			"department": frappe.db.get_value("Course", g.course, "department"),
			"assessment": _text(assessment, _("Name the assessment")),
			"paper": paper,
			"register": register,
			"kind": kind,
			"status": REPORTED,
			"incident_date": incident_date,
			"reported_by": frappe.session.user,
			"reported_on": now_datetime(),
			"description": _text(description, _("Say what happened")),
		}
	)
	_save(doc)
	subject = _("Academic misconduct reported: {0}, {1}").format(doc.student_name, doc.course_name)
	_tell([*deciders(doc), *exams_officers(doc.campus)], subject, doc.description, f"/academic-misconduct?case={doc.name}", doc)
	if rules.on("misconduct_tell_student"):
		_tell(
			[frappe.db.get_value("Student", student, "user")],
			_("An academic misconduct case about {0}").format(doc.course_name),
			_("You are suspected of {0} in {1}. The faculty will look into it, and you may respond before it decides.").format(
				doc.kind.lower(), doc.assessment
			),
			f"/academic-misconduct?case={doc.name}",
			doc,
		)
	return doc


def report(student: str, student_group: str, assessment: str, kind: str, description: str, incident_date: str):
	if not can_report(student_group):
		frappe.throw(_("Academic misconduct is reported by the class's lecturer, the Examinations Officer or the faculty"), frappe.PermissionError)
	return _open_case(student, student_group, assessment, kind, description, incident_date)


def _case(name: str):
	if not frappe.db.exists(CASE, name):
		frappe.throw(_("There is no such case"))
	return frappe.get_doc(CASE, name)


def deciders(doc) -> list[str]:
	return [u for u in approvals.users_holding(APPROVAL) if _in_faculty(u, doc.department) and u != doc.reported_by]


def can_decide(doc, user: str | None = None) -> bool:
	user = user or frappe.session.user
	return doc.status in OPEN and user != doc.reported_by and approvals.can(APPROVAL, user) and _in_faculty(user, doc.department)


def can_investigate(doc, user: str | None = None) -> bool:
	user = user or frappe.session.user
	return doc.status in OPEN and (_exams_officer(user, doc.campus) or can_decide(doc, user))


def can_apply(doc, user: str | None = None) -> bool:
	user = user or frappe.session.user
	return doc.status == DECIDED and cint(doc.to_apply) and not doc.applied_on and _exams_officer(user, doc.campus)


def _student_user(doc) -> str | None:
	return frappe.db.get_value("Student", doc.student, "user")


def can_see(doc, user: str | None = None) -> bool:
	user = user or frappe.session.user
	if user == "Administrator" or _has(KEEPERS, user) or user == doc.reported_by:
		return True
	if user == _student_user(doc):
		return bool(rules.on("misconduct_tell_student")) or doc.status in (DECIDED, DISMISSED)
	if _exams_officer(user, doc.campus):
		return True
	return (approvals.can(APPROVAL, user) or _has(FACULTY, user)) and _in_faculty(user, doc.department)


def investigate(name: str, note: str | None = None, student_response: str | None = None):
	doc = _case(name)
	if not can_investigate(doc):
		frappe.throw(_("The Examinations Officer or the faculty looks into this case"), frappe.PermissionError)
	stamp = f"{frappe.utils.get_fullname(frappe.session.user)}, {nowdate()}"
	if (note or "").strip():
		doc.investigation_note = "\n".join(x for x in (doc.investigation_note, f"{stamp}: {note.strip()}") if x)
	if (student_response or "").strip():
		doc.student_response = student_response.strip()
	if not (note or "").strip() and not (student_response or "").strip():
		frappe.throw(_("Record what was found or the student's response"))
	doc.status = INVESTIGATING
	return _save(doc)


def sanctions() -> list[str]:
	"""The sanctions the university allows (Institution Settings)"""
	out = [WARNING, ZERO]
	if rules.on("misconduct_fail_module"):
		out.append(FAILED)
	if rules.on("misconduct_withhold"):
		out.append(WITHHELD)
	return out + [REFERRED]


def decide(name: str, finding: str, sanction: str | None, reasons: str):
	doc = _case(name)
	if not can_decide(doc):
		frappe.throw(_("This case is decided by the faculty, never by whoever reported it"), frappe.PermissionError)
	reasons = _text(reasons, _("Give the reasons for the decision"))
	if finding == NOT_RESPONSIBLE:
		doc.update({"status": DISMISSED, "sanction": None})
	elif finding == RESPONSIBLE:
		if sanction not in sanctions():
			frappe.throw(_("Choose one of the sanctions the university allows"))
		doc.update({"status": DECIDED, "sanction": sanction, "to_apply": 1 if sanction in CHANGES_RESULTS else 0})
	else:
		frappe.throw(_("Choose the finding"))
	doc.update({"finding": finding, "decision_note": reasons, "decided_by": frappe.session.user, "decided_on": now_datetime()})
	_save(doc)
	if doc.sanction == REFERRED:
		from educore.academics import discipline

		referral = discipline.report(
			doc.student,
			str(doc.incident_date),
			_("Referred by the faculty from academic misconduct case {0} ({1}, {2}): {3}\n\nReasons: {4}").format(
				doc.name, doc.course_name, doc.assessment, doc.description, reasons
			),
		)
		doc.db_set("disciplinary_case", referral.name)
	if cint(doc.to_apply):
		_tell(
			exams_officers(doc.campus),
			_("Apply an academic sanction: {0}, {1}").format(doc.student_name, doc.course_name),
			_("{0} for {1}").format(doc.sanction, doc.assessment),
			f"/academic-misconduct?tab=apply&case={doc.name}",
			doc,
		)
	_tell(
		[_student_user(doc), doc.reported_by],
		_("Academic misconduct decision: {0}").format(doc.course_name),
		_("Not responsible: the case is closed.") if doc.status == DISMISSED else _("Responsible: {0}. {1}").format(doc.sanction, reasons),
		f"/academic-misconduct?case={doc.name}",
		doc,
	)
	return doc


def mark_applied(name: str, note: str):
	doc = _case(name)
	if not can_apply(doc):
		frappe.throw(_("The campus's Examinations Officer applies this sanction"), frappe.PermissionError)
	doc.update({"applied_by": frappe.session.user, "applied_on": now_datetime(), "applied_note": _text(note, _("Say how the results were changed"))})
	return _save(doc)


def _published_sheet(doc):
	name = frappe.db.get_value("Mark Sheet", {"student_group": doc.student_group, "status": "Published"}, "name")
	return frappe.get_doc("Mark Sheet", name) if name else None


def can_amend(doc, user: str | None = None) -> bool:
	"""A zero for an examination, once the class's results are published, goes through a result amendment"""
	return bool(can_apply(doc, user) and doc.sanction == ZERO and doc.paper and _published_sheet(doc))


def raise_amendment(name: str):
	"""Raise the correction that gives the student a zero for the examination; the department and the examination
	board then decide it the way every change to a published result is decided"""
	from educore.academics import amendments

	doc = _case(name)
	if not can_amend(doc):
		frappe.throw(_("Only a zero for an examination whose results are published is raised as a result amendment"), frappe.PermissionError)
	sheet = _published_sheet(doc)
	amendment = amendments.request(
		sheet,
		doc.student,
		amendments.CORRECTION,
		amendments.MAIN,
		_("Academic misconduct case {0}: zero for {1} ({2})").format(doc.name, doc.assessment, doc.decision_note or ""),
		exam=0,
	)
	sheet.add_comment("Workflow", _("Correction of {0}'s result raised from academic misconduct case {1}").format(doc.student_name, doc.name))
	doc.update(
		{
			"result_amendment": amendment.name,
			"applied_by": frappe.session.user,
			"applied_on": now_datetime(),
			"applied_note": _("Result amendment {0} raised for the examination board").format(amendment.name),
		}
	)
	return _save(doc)


def describe(doc) -> dict:
	user = frappe.session.user
	student_view = user == _student_user(doc) and not _has((*EXAMS, *FACULTY, *KEEPERS), user)
	out = {
		"name": doc.name,
		"student": doc.student,
		"student_name": doc.student_name,
		"campus": doc.campus,
		"student_group": doc.student_group,
		"course_name": doc.course_name,
		"assessment": doc.assessment,
		"paper": doc.paper,
		"register": doc.register,
		"kind": doc.kind,
		"status": doc.status,
		"incident_date": str(doc.incident_date),
		"reported_by": frappe.utils.get_fullname(doc.reported_by) if doc.reported_by else None,
		"reported_on": str(doc.reported_on) if doc.reported_on else None,
		"description": doc.description,
		"student_response": doc.student_response,
		"finding": doc.finding,
		"sanction": doc.sanction,
		"decision_note": doc.decision_note,
		"decided_by": frappe.utils.get_fullname(doc.decided_by) if doc.decided_by else None,
		"decided_on": str(doc.decided_on) if doc.decided_on else None,
		"disciplinary_case": doc.disciplinary_case,
		"to_apply": cint(doc.to_apply),
		"applied_on": str(doc.applied_on) if doc.applied_on else None,
		"applied_note": doc.applied_note,
		"result_amendment": doc.result_amendment,
		"can_amend": can_amend(doc),
		"can_investigate": can_investigate(doc),
		"can_decide": can_decide(doc),
		"can_apply": can_apply(doc),
	}
	if not student_view:
		out["investigation_note"] = doc.investigation_note
	return out


def cases(tab: str = "all") -> list[dict]:
	"""decide: open cases this user decides; apply: sanctions to apply; all: every case this user may see"""
	user = frappe.session.user
	filters = {}
	if tab == "decide":
		filters["status"] = ("in", OPEN)
	elif tab == "apply":
		filters.update({"status": DECIDED, "to_apply": 1, "applied_on": ("is", "not set")})
	names = frappe.get_all(CASE, filters=filters, pluck="name", order_by="reported_on desc", limit=0)
	out = []
	for name in names:
		doc = frappe.get_doc(CASE, name)
		if not can_see(doc, user):
			continue
		if tab == "decide" and not can_decide(doc, user):
			continue
		if tab == "apply" and not can_apply(doc, user):
			continue
		out.append(describe(doc))
	return out


def to_decide() -> int:
	return len(cases("decide"))


def to_apply() -> int:
	return len(cases("apply"))


def classes_to_report() -> list[dict]:
	"""The classes of the latest academic year this user may report misconduct in"""
	year = frappe.db.get_value("Student Group", {"group_based_on": "Course"}, "academic_year", order_by="academic_year desc")
	rows = frappe.get_all(
		"Student Group",
		filters={"academic_year": year, "group_based_on": "Course"} if year else {"group_based_on": "Course"},
		fields=["name", "course", "campus"],
		limit=0,
	)
	out = []
	for g in rows:
		if can_report(g.name):
			out.append({"name": g.name, "course_name": frappe.db.get_value("Course", g.course, "course_name") or g.course, "campus": g.campus})
	return sorted(out, key=lambda g: g["name"])


def class_students(student_group: str) -> list[dict]:
	if not can_report(student_group):
		frappe.throw(_("Academic misconduct is reported by the class's lecturer, the Examinations Officer or the faculty"), frappe.PermissionError)
	from educore.academics import timetable

	students = list(timetable.students(student_group))
	return frappe.get_all("Student", filters={"name": ("in", students or [""])}, fields=["name", "student_name"], order_by="student_name asc")
