"""Announcements: a message to a group of students, sent within the sender's own reach.

- Who sends to whom: the Registrar and the executive to any group; Student Affairs to all students, a campus, a
  programme or a year group on their campuses; a Dean, Faculty Officer or Head of Department to their faculty, or a
  programme, year group or class in it; a lecturer to their own classes (a rule the university can switch off).
  Whatever the group, only students the sender may reach receive it: their campuses, their faculty, their classes.
- A draft shows how many students it reaches. Publishing puts it in each student's EduCore inbox and on their
  Announcements page, by email when the sender chooses, and by text when the university allows texts for
  announcements (each text is charged, Institution Settings). Guardians see it on their page when the sender
  chooses and the university allows it.
- The sender sees how many students have read it, and may withdraw it: it leaves the students' pages and unread
  inbox notices are taken back. Published announcements are never edited, so what students read is what was sent.
"""

import json

import frappe
from frappe import _
from frappe.utils import add_days, cint, escape_html, getdate, now_datetime, nowdate

from educore.institution import rules

DOCTYPE = "Announcement"
DRAFT, PUBLISHED, WITHDRAWN = "Draft", "Published", "Withdrawn"
EVERYONE, CAMPUS, FACULTY, PROGRAMME, YEAR, CLASS = "All students", "Campus", "Faculty", "Programme", "Year group", "Class"
AUDIENCES = (EVERYONE, CAMPUS, FACULTY, PROGRAMME, YEAR, CLASS)
#: who sends announcements, and to which groups; the first position that allows a group sets the sender's reach
SENDERS = {
	"Registrar": AUDIENCES,
	"Executive Management": AUDIENCES,
	"Student Affairs Officer": (EVERYONE, CAMPUS, PROGRAMME, YEAR),
	"Dean": (FACULTY, PROGRAMME, YEAR, CLASS),
	"Faculty Officer": (FACULTY, PROGRAMME, YEAR, CLASS),
	"Head of Department": (FACULTY, PROGRAMME, YEAR, CLASS),
	"Lecturer": (CLASS,),
}
#: positions whose announcements reach every student of their campuses
WIDE = ("Registrar", "Executive Management", "Student Affairs Officer")
FACULTY_ROLES = ("Dean", "Faculty Officer", "Head of Department")
SEND_ROLES = tuple(SENDERS)


def _roles(user: str | None = None) -> list[str]:
	roles = set(frappe.get_roles(user))
	out = [r for r in SENDERS if r in roles]
	if "Lecturer" in out and not rules.on("announcements_lecturers"):
		out.remove("Lecturer")
	return out


def can_send(user: str | None = None) -> bool:
	return bool(_roles(user))


def audiences(user: str | None = None) -> list[str]:
	allowed = {a for r in _roles(user) for a in SENDERS[r]}
	return [a for a in AUDIENCES if a in allowed]


def _basis(audience: str, user: str) -> str | None:
	"""The position whose reach applies to this group"""
	for role in _roles(user):
		if audience in SENDERS[role]:
			return role
	return None


def _save(doc):
	doc.flags.educore_write = True
	doc.insert(ignore_permissions=True) if doc.is_new() else doc.save(ignore_permissions=True)
	return doc


# --- who a group is --------------------------------------------------------------------------------------


def _population() -> dict[str, dict]:
	"""Every enabled student with their campus, current programme, its department and their year of study"""
	students = {
		s.name: {"name": s.name, "campus": s.campus, "user": s.user, "program": None, "department": None, "year": 0}
		for s in frappe.get_all("Student", filters={"enabled": 1}, fields=["name", "campus", "user"], limit=0)
	}
	years: dict[str, set] = {}
	for e in frappe.get_all(
		"Program Enrollment", filters={"docstatus": 1}, fields=["student", "program", "academic_year"], order_by="academic_year asc", limit=0
	):
		if e.student in students:
			students[e.student]["program"] = e.program
			years.setdefault(e.student, set()).add(e.academic_year)
	departments = dict(frappe.get_all("Program", fields=["name", "department"], as_list=True, limit=0))
	for s in students.values():
		s["department"] = departments.get(s["program"])
		s["year"] = len(years.get(s["name"], ()))
	return students


def _faculty_of(department: str | None) -> str | None:
	from educore.academics.assessment_types import faculty_of

	return faculty_of(department)


def _members(doc) -> set[str]:
	if doc.audience == CLASS:
		return set(frappe.get_all("Student Group Student", filters={"parent": doc.student_group, "active": 1}, pluck="student"))
	return set(_population())


def reach(doc, user: str | None = None) -> list[str]:
	"""The students this announcement reaches, sent by this user"""
	from educore.academics import integrity, lecturers, timetable

	user = user or frappe.session.user
	basis = _basis(doc.audience, user)
	if not basis:
		return []
	people = _population()
	chosen = _members(doc)
	out = []
	campuses = integrity._campuses_of(user)
	unit_wide = bool(set(frappe.get_roles(user)) & {"Dean", "Head of Department"})
	teaches = set(lecturers.instructors_of(user)) & set(timetable.lecturers(doc.student_group)) if doc.audience == CLASS and doc.student_group else set()
	for name in chosen:
		s = people.get(name)
		if not s:
			continue
		if doc.audience == CAMPUS and s["campus"] != doc.campus:
			continue
		if doc.audience == FACULTY and _faculty_of(s["department"]) != doc.faculty:
			continue
		if doc.audience in (PROGRAMME, YEAR) and s["program"] != doc.program:
			continue
		if doc.audience == YEAR and s["year"] != cint(doc.year):
			continue
		if doc.audience in (EVERYONE, PROGRAMME, YEAR) and doc.campus and s["campus"] != doc.campus:
			continue
		# the sender's own reach
		if basis == "Lecturer":
			if not teaches:
				continue
		else:
			if campuses is not None and not (basis in FACULTY_ROLES and unit_wide) and s["campus"] not in campuses:
				continue
			if basis in FACULTY_ROLES:
				department = s["department"]
				if doc.audience == CLASS:
					department = frappe.db.get_value("Course", frappe.db.get_value("Student Group", doc.student_group, "course"), "department")
				if not integrity._in_faculty(user, department):
					continue
		out.append(name)
	return sorted(out)


# --- drafting, publishing, withdrawing -------------------------------------------------------------------


def _clean(doc, data: dict):
	audience = data.get("audience")
	if audience not in audiences():
		frappe.throw(_("You cannot send announcements to this group"), frappe.PermissionError)
	doc.update(
		{
			"title": (data.get("title") or "").strip(),
			"message": (data.get("message") or "").strip(),
			"audience": audience,
			"campus": data.get("campus") or None,
			"faculty": data.get("faculty") if audience == FACULTY else None,
			"program": data.get("program") if audience in (PROGRAMME, YEAR) else None,
			"year": cint(data.get("year")) if audience == YEAR else 0,
			"student_group": data.get("student_group") if audience == CLASS else None,
			"by_email": 1 if data.get("by_email") else 0,
			"by_text": 1 if data.get("by_text") and rules.on("announcements_by_text") else 0,
			"to_guardians": 1 if data.get("to_guardians") and rules.on("announcements_to_guardians") else 0,
			"shown_until": data.get("shown_until") or None,
		}
	)
	if audience not in (CAMPUS, EVERYONE, PROGRAMME, YEAR):
		doc.campus = None
	if not doc.title:
		frappe.throw(_("Give the announcement a title"))
	if not doc.message:
		frappe.throw(_("Write the message"))
	needs = {CAMPUS: ("campus", _("Choose the campus")), FACULTY: ("faculty", _("Choose the faculty")), PROGRAMME: ("program", _("Choose the programme")),
		YEAR: ("program", _("Choose the programme")), CLASS: ("student_group", _("Choose the class"))}
	if audience in needs and not doc.get(needs[audience][0]):
		frappe.throw(needs[audience][1])
	if audience == YEAR and not 1 <= cint(doc.year) <= 10:
		frappe.throw(_("Give the year of study"))
	if doc.shown_until and getdate(doc.shown_until) < getdate(nowdate()):
		frappe.throw(_("The last day it is shown cannot be in the past"))


def _mine(name: str):
	doc = frappe.get_doc(DOCTYPE, name)
	if doc.owner != frappe.session.user and frappe.session.user != "Administrator":
		frappe.throw(_("Only whoever wrote this announcement can change it"), frappe.PermissionError)
	return doc


def save_draft(data: dict, name: str | None = None):
	if not can_send():
		frappe.throw(_("You cannot send announcements"), frappe.PermissionError)
	doc = _mine(name) if name else frappe.new_doc(DOCTYPE)
	if doc.status != DRAFT:
		frappe.throw(_("A published announcement is not changed: withdraw it and send a new one"))
	_clean(doc, data)
	doc.status = DRAFT
	doc.recipients = len(reach(doc))
	return _save(doc)


def publish(name: str):
	doc = _mine(name)
	if doc.status != DRAFT:
		frappe.throw(_("This announcement is {0}").format(doc.status.lower()))
	if doc.audience not in audiences():
		frappe.throw(_("You cannot send announcements to this group"), frappe.PermissionError)
	students = reach(doc)
	if not students:
		frappe.throw(_("This announcement reaches no students you may write to"))
	doc.update(
		{
			"status": PUBLISHED,
			"published_by": frappe.session.user,
			"published_on": now_datetime(),
			"recipients": len(students),
			"students": json.dumps(students),
			"shown_until": doc.shown_until or add_days(nowdate(), cint(rules.number("announcement_days")) or 30),
		}
	)
	_save(doc)
	frappe.enqueue("educore.institution.announcements.deliver", name=doc.name, queue="long", enqueue_after_commit=True, now=frappe.flags.in_test)
	return doc


def deliver(name: str):
	"""Every student's inbox notice (and email), texts where allowed, and the guardians' notices"""
	from educore import notifications

	doc = frappe.get_doc(DOCTYPE, name)
	students = json.loads(doc.students or "[]")
	users = dict(frappe.get_all("Student", filters={"name": ("in", students or [""])}, fields=["name", "user"], as_list=True, limit=0))
	link = f"/announcements?id={doc.name}"
	texting = doc.by_text and rules.on("announcements_by_text")
	if texting:
		from educore import sms

		texting = sms.enabled()
	for student in students:
		user = users.get(student)
		if not user:
			continue
		if doc.by_email:
			_email(user, doc, link)
		else:
			notifications.post(user, doc.title, doc.message, link, doc)
		if texting:
			try:
				number = sms.number_for(user)
				if number:
					sms.send(number, sms.text_for(doc.title, link))
			except Exception:
				frappe.log_error(title=f"Announcement text to {user}")
	if doc.to_guardians and rules.on("announcements_to_guardians"):
		from educore.academics.student_access import guardian_sees

		told = set()
		for row in frappe.get_all("Student Guardian", filters={"parenttype": "Student", "parent": ("in", students or [""])}, fields=["parent", "guardian"], limit=0):
			guardian_user = frappe.db.get_value("Guardian", row.guardian, "user")
			if guardian_user and guardian_user not in told and guardian_sees(row.parent, row.guardian):
				told.add(guardian_user)
				notifications.post(guardian_user, doc.title, doc.message, "/guardian", doc)


def _email(user: str, doc, link: str):
	from educore.academics.notify import app_url
	from educore.admissions.notify import _deliver, university

	first = frappe.db.get_value("User", user, "first_name") or user
	body = f"<p>{escape_html(_('Dear {0},').format(first))}</p>"
	body += "".join(f"<p>{escape_html(p)}</p>" for p in doc.message.split("\n\n") if p.strip())
	body += f'<p><a href="{app_url(link)}">{_("Open EduCore")}</a></p>'
	body += f"<p>{escape_html(frappe.utils.get_fullname(doc.published_by))}<br>{escape_html(university())}</p>"
	_deliver(user, doc.title, body, doc)


def withdraw(name: str):
	doc = _mine(name)
	if doc.status != PUBLISHED:
		frappe.throw(_("Only a published announcement is withdrawn"))
	doc.status = WITHDRAWN
	_save(doc)
	frappe.db.delete("EduCore Notification", {"reference_doctype": DOCTYPE, "reference_name": doc.name, "read": 0})
	return doc


def discard(name: str):
	doc = _mine(name)
	if doc.status != DRAFT:
		frappe.throw(_("Only a draft is discarded"))
	frappe.delete_doc(DOCTYPE, doc.name, ignore_permissions=True, force=True)


# --- reading ---------------------------------------------------------------------------------------------


def read_count(name: str) -> int:
	return frappe.db.count("EduCore Notification", {"reference_doctype": DOCTYPE, "reference_name": name, "read": 1})


def describe(doc, counts: bool = False) -> dict:
	out = {
		"name": doc.name,
		"title": doc.title,
		"message": doc.message,
		"audience": doc.audience,
		"campus": doc.campus,
		"faculty": doc.faculty,
		"program": doc.program,
		"year": doc.year,
		"student_group": doc.student_group,
		"status": doc.status,
		"by_email": doc.by_email,
		"by_text": doc.by_text,
		"to_guardians": doc.to_guardians,
		"shown_until": str(doc.shown_until) if doc.shown_until else None,
		"published_by": frappe.utils.get_fullname(doc.published_by) if doc.published_by else None,
		"published_on": str(doc.published_on) if doc.published_on else None,
		"recipients": doc.recipients,
	}
	if counts:
		out["read"] = read_count(doc.name) if doc.status != DRAFT else 0
	return out


def sent(user: str | None = None) -> list[dict]:
	"""What this user wrote; the Registrar and the Internal Auditor see every announcement"""
	user = user or frappe.session.user
	filters = {} if set(frappe.get_roles(user)) & {"Registrar", "Internal Auditor"} else {"owner": user}
	names = frappe.get_all(DOCTYPE, filters=filters, pluck="name", order_by="creation desc", limit=200)
	return [describe(frappe.get_doc(DOCTYPE, n), counts=True) for n in names]


def _shown(student: str, extra: dict | None = None) -> list[dict]:
	rows = frappe.get_all(
		DOCTYPE,
		filters={"status": PUBLISHED, "students": ("like", f'%"{student}"%'), "shown_until": (">=", nowdate()), **(extra or {})},
		fields=["name", "title", "message", "published_by", "published_on"],
		order_by="published_on desc",
		limit=50,
	)
	return [
		{"name": r.name, "title": r.title, "message": r.message, "published_by": frappe.utils.get_fullname(r.published_by), "published_on": str(r.published_on)}
		for r in rows
	]


def for_student(user: str | None = None) -> list[dict]:
	"""The announcements reaching the signed-in student, newest first, while they are shown"""
	student = frappe.db.get_value("Student", {"user": user or frappe.session.user}, "name")
	return _shown(student) if student else []


def for_guardians_of(student: str) -> list[dict]:
	"""The announcements reaching this student that their guardians may see"""
	if not rules.on("announcements_to_guardians"):
		return []
	return _shown(student, {"to_guardians": 1})


def options() -> dict:
	"""What the compose form offers this sender"""
	from educore.academics import integrity, lecturers

	user = frappe.session.user
	campuses = integrity._campuses_of(user)
	out = {
		"audiences": audiences(),
		"campuses": sorted(c for c in frappe.get_all("Campus", pluck="name") if campuses is None or c in campuses),
		"faculties": [],
		"programmes": [],
		"classes": [],
		"by_text": rules.on("announcements_by_text"),
		"to_guardians": rules.on("announcements_to_guardians"),
		"days": cint(rules.number("announcement_days")) or 30,
	}
	from educore.academics.assessment_types import faculties

	out["faculties"] = [f for f in faculties() if integrity._in_faculty(user, f) or (_basis(FACULTY, user) in WIDE)]
	wide = any(r in WIDE for r in _roles(user))
	out["programmes"] = [
		p.name for p in frappe.get_all("Program", fields=["name", "department"], order_by="name asc", limit=0) if wide or integrity._in_faculty(user, p.department)
	]
	if CLASS in out["audiences"]:
		year = frappe.db.get_value("Student Group", {"group_based_on": "Course"}, "academic_year", order_by="academic_year desc")
		mine = set(lecturers.instructors_of(user))
		for g in frappe.get_all("Student Group", filters={"academic_year": year, "group_based_on": "Course"}, fields=["name", "course", "campus"], limit=0):
			from educore.academics import timetable

			basis_ok = (
				any(r in WIDE for r in _roles(user)) and (campuses is None or g.campus in campuses)
			) or (
				any(r in FACULTY_ROLES for r in _roles(user)) and integrity._in_faculty(user, frappe.db.get_value("Course", g.course, "department"))
			) or ("Lecturer" in _roles(user) and mine & set(timetable.lecturers(g.name)))
			if basis_ok:
				out["classes"].append(g.name)
		out["classes"].sort()
	return out
