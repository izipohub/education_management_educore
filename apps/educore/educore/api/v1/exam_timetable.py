"""Examination timetables (educore.academics.exam_timetable): the Examinations Officer schedules each class's paper in
a session (date, hours, rooms, invigilators); the Registrar publishes the session; students then see their papers and
invigilators their duties."""

import frappe
from frappe import _
from frappe.utils import cint, getdate

from educore.academics import exam_permits
from educore.academics import exam_timetable as et
from educore.academics.timetable import semesters_of
from educore.access import approvals
from educore.access.scope import campuses

EDIT_ROLES = ("Examinations Officer",)
#: who publishes a session: the approval matrix's "exam_timetable" (educore.access.approvals; the Registrar by default)
READ_ROLES = (*EDIT_ROLES, "Registrar", "Registry Officer", "Head of Department", "Dean", "Faculty Officer", "Campus Director", "Timetable Officer")


def _has(roles) -> bool:
	return bool(set(frappe.get_roles()) & set(roles))


def _require(roles, message=None):
	if not _has(roles):
		frappe.throw(message or _("Examination timetables are the Examinations Officer's"), frappe.PermissionError)


def _in_scope(campus: str | None):
	if campus not in campuses():
		frappe.throw(_("Not permitted on {0}").format(campus), frappe.PermissionError)


def _sessions(year: str) -> list[dict]:
	rows = frappe.get_all(
		"Examination Session",
		filters={"academic_year": year},
		fields=["name", "academic_year", "semester", "kind", "starts_on", "ends_on", "status"],
		order_by="starts_on asc",
	)
	return [{**r, "starts_on": str(r.starts_on), "ends_on": str(r.ends_on), "papers": frappe.db.count("Examination Paper", {"session": r.name})} for r in rows]


def _to_schedule(session: dict, campus: str, scheduled: set[str]) -> list[dict]:
	"""The campus's classes examined in the session that have no paper yet; a full-year course at the end of the year"""
	from educore.api.v1.teaching_allocation import _semester_of

	rows = []
	for g in frappe.get_all(
		"Student Group",
		filters={"group_based_on": "Course", "campus": campus, "academic_year": session["academic_year"], "disabled": 0},
		fields=["name", "course"],
		order_by="name asc",
	):
		if g.name in scheduled:
			continue
		runs = _semester_of(g.course)
		if runs != session["semester"] and not (runs == "Year" and session["semester"] == semesters_of(session["academic_year"])[-1]):
			continue
		sitting = len(et.sitters(g.name, session["kind"]))
		if not sitting:
			continue
		code, course_name = frappe.db.get_value("Course", g.course, ["educore_course_code", "course_name"])
		rows.append({"group": g.name, "code": code or g.course, "course_name": course_name, "sitting": sitting})
	return rows


def _rooms(campus: str) -> list[dict]:
	return [
		{"name": r.name, "room_name": r.room_name, "seating_capacity": cint(r.seating_capacity)}
		for r in frappe.get_all(
			"Room", filters={"campus": campus, "educore_disabled": 0}, fields=["name", "room_name", "seating_capacity"], order_by="room_name asc"
		)
	]


def _invigilators(campus: str) -> list[dict]:
	"""Who may invigilate: the lecturers on the campus"""
	from educore.academics.lecturers import user_of

	names = frappe.get_all("Unit Campus", filters={"parenttype": "Instructor", "campus": campus}, pluck="parent")
	out = {}
	for i in frappe.get_all("Instructor", filters={"name": ("in", names or [""]), "status": ("!=", "Left")}, fields=["name", "instructor_name"]):
		user = user_of(i.name)
		if user:
			out[user] = {"user": user, "full_name": i.instructor_name}
	return sorted(out.values(), key=lambda r: r["full_name"])


@frappe.whitelist(methods=["GET"])
def page(academic_year: str | None = None, session: str | None = None, campus: str | None = None) -> dict:
	_require((*READ_ROLES, *approvals.holders("exam_timetable")))
	from educore.api.v1.teaching_allocation import _years

	years = _years()
	if session and frappe.db.exists("Examination Session", session):
		academic_year = frappe.db.get_value("Examination Session", session, "academic_year")
	academic_year = academic_year if academic_year in years else (years[0] if years else None)
	sessions = _sessions(academic_year) if academic_year else []
	chosen = next((s for s in sessions if s["name"] == session), None)
	if not chosen and sessions:
		# the first session not yet over, else the last
		today = getdate()
		chosen = next((s for s in sessions if getdate(s["ends_on"]) >= today), sessions[-1])
	mine = sorted(campuses())
	campus = campus if campus in mine else (mine[0] if mine else None)
	papers = et.papers({"session": chosen["name"], "campus": campus}) if chosen and campus else []
	return {
		"academic_year": academic_year,
		"academic_years": years,
		"sessions": sessions,
		"session": chosen,
		"campus": campus,
		"campuses": mine,
		"papers": papers,
		"to_schedule": _to_schedule(chosen, campus, {p["student_group"] for p in papers}) if chosen and campus else [],
		"rooms": _rooms(campus) if campus else [],
		"invigilators": _invigilators(campus) if campus else [],
		"semesters": semesters_of(academic_year),
		"kinds": (et.MAIN, et.SECOND),
		"can_edit": _has(EDIT_ROLES),
		"can_publish": approvals.can("exam_timetable"),
	}


@frappe.whitelist(methods=["POST"])
def save_session(session: dict | str) -> dict:
	_require(EDIT_ROLES)
	data = frappe.parse_json(session)
	doc = frappe.get_doc("Examination Session", data["name"]) if data.get("name") else frappe.new_doc("Examination Session")
	fields = ("starts_on", "ends_on") if not doc.is_new() else ("session_name", "academic_year", "semester", "kind", "starts_on", "ends_on")
	for field in fields:
		if field in data:
			doc.set(field, data[field])
	doc.save(ignore_permissions=True)
	return page(doc.academic_year, doc.name, data.get("campus"))


@frappe.whitelist(methods=["POST"])
def save_paper(paper: dict | str) -> dict:
	"""A class's paper, new or moved; refused on a clash"""
	_require(EDIT_ROLES)
	data = frappe.parse_json(paper)
	doc = frappe.get_doc("Examination Paper", data["name"]) if data.get("name") else frappe.new_doc("Examination Paper")
	if doc.is_new():
		doc.session, doc.student_group = data.get("session"), data.get("student_group")
	_in_scope(frappe.db.get_value("Student Group", doc.student_group, "campus"))
	for field in ("exam_date", "start_time", "end_time"):
		if field in data:
			doc.set(field, data[field])
	if "rooms" in data:
		doc.set("rooms", [{"room": r} for r in data["rooms"] or []])
	if "invigilators" in data:
		doc.set("invigilators", [{"user": u, "full_name": frappe.utils.get_fullname(u)} for u in data["invigilators"] or []])
	doc.save(ignore_permissions=True)
	return page(None, doc.session, doc.campus)


@frappe.whitelist(methods=["POST"])
def delete_paper(name: str) -> dict:
	_require(EDIT_ROLES)
	doc = frappe.get_doc("Examination Paper", name)
	_in_scope(doc.campus)
	if frappe.db.get_value("Examination Session", doc.session, "status") == "Published":
		frappe.throw(_("Students and invigilators have this paper on their timetable: move it to another date or room instead"))
	frappe.delete_doc("Examination Paper", name, ignore_permissions=True)
	return page(None, doc.session, doc.campus)


@frappe.whitelist(methods=["POST"])
def publish(session: str, campus: str | None = None) -> dict:
	"""The Registrar publishes the session: students see their papers, invigilators their duties"""
	_require(approvals.holders("exam_timetable"), _("You may not publish the examination timetable"))
	et.publish(session)
	return page(None, session, campus)


@frappe.whitelist(methods=["GET"])
def mine() -> dict:
	"""The signed-in student's papers and the signed-in member of staff's invigilation, in published sessions"""
	student = frappe.db.get_value("Student", {"user": frappe.session.user})
	papers = et.of_student(student) if student else []
	sitting = exam_permits.of_student(student, papers) if student else None
	return {
		# each paper says whether the student may sit it (fee clearance, educore.academics.exam_permits)
		"papers": sitting["papers"] if sitting else [],
		"sitting": {k: v for k, v in sitting.items() if k != "papers"} if sitting else None,
		"duties": et.duties_of(frappe.session.user),
	}


@frappe.whitelist(methods=["GET"])
def permit(session: str):
	"""The signed-in student's examination permit for the session, as PDF"""
	from educore.api.v1 import documents

	student = frappe.db.get_value("Student", {"user": frappe.session.user})
	if not student:
		frappe.throw(_("Only a student has an examination permit"), frappe.PermissionError)
	papers = exam_permits.permit_papers(student, session)
	s = frappe.db.get_value("Student", student, ["student_name", "image"], as_dict=True)
	e = documents._e
	rows = "".join(
		f"<tr><td>{e(frappe.format(p['exam_date'], 'Date'))}</td><td>{e(p['start_time'])} to {e(p['end_time'])}</td>"
		f"<td>{e(p['code'])} {e(p['course_name'])}</td><td>{e(', '.join(r['room_name'] for r in p['rooms']))}</td></tr>"
		for p in papers
	)
	photo = f"<img src='{e(frappe.utils.get_url(s.image))}' style='height:32mm;float:right'>" if s.image else ""
	body = (
		f"<h1>{e(_('Examination permit'))}</h1>{photo}"
		f"<p><b>{e(s.student_name)}</b><br>{e(_('Student number'))}: {e(student)}<br>{e(session)}</p>"
		f"<table class='list'><tr><th>{e(_('Date'))}</th><th>{e(_('Time'))}</th><th>{e(_('Module'))}</th><th>{e(_('Room'))}</th></tr>{rows}</table>"
		f"<p>{e(_('Not valid without your student card.'))}</p>"
	)
	documents._send(f"permit-{student}-{session}.pdf", documents._page(_("Examinations Office"), body))


@frappe.whitelist(methods=["GET"])
def not_cleared(paper: str) -> list[dict]:
	"""For the Examinations Office: the paper's sitters not cleared to sit, and why"""
	return exam_permits.not_cleared(paper)


@frappe.whitelist(methods=["POST"])
def grant_sitting(student: str, paper: str, reason: str) -> list[dict]:
	"""The Examinations Office lets one student sit one paper though not cleared"""
	exam_permits.grant(student, paper, reason)
	return exam_permits.not_cleared(paper)

