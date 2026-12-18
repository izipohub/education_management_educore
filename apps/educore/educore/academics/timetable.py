"""Timetables: each class's weekly times in a semester, in a room on its campus.

A class is a course's Student Group on a campus for the year (educore.api.v1.teaching_allocation). The Timetable
Officer gives it its weekly times for a semester (Timetable Slot: day, hours, room, lecture, practical or tutorial); a
full-year course has times in both semesters. Rooms are Education's Room, with EduCore's campus and room type
(lecture room, laboratory, computer laboratory, hall), kept by the Timetable Officer and the Facilities Manager.

A time is refused when it puts anyone in two places at once in that semester: the room booked by another class, a
lecturer of the class teaching another class, a student registered for both classes, or (Institution Settings) two
required modules of the same programme and year of study on the campus, so a new year's timetable keeps a cohort's core
modules apart before anyone has registered. A room with fewer seats than the class has students is a warning, not a
refusal (a class may meet in parts).

A student registering or changing courses is shown the chosen courses that meet at the same time on their campus
(between_courses); the university decides whether that warns or refuses (educore.registration.rules). Once the semester
has started, a class that moves, is added or is taken off the timetable is told to its students and lecturers.
"""

import frappe
from frappe import _
from frappe.utils import cint, get_time, nowdate

DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday")
SEMESTERS = ("Semester 1", "Semester 2")
KINDS = ("Lecture", "Practical", "Tutorial")
ROOM_TYPES = ("Lecture room", "Laboratory", "Computer laboratory", "Hall")
EARLIEST, LATEST = "07:00", "21:00"


def _t(value) -> str:
	"""HH:MM"""
	return get_time(value).strftime("%H:%M")


def _overlapping(doc) -> list:
	"""Other slots on the same day and semester of the year whose hours overlap this one's"""
	return frappe.db.sql(
		"""select ts.name, ts.student_group, ts.course, ts.campus, ts.room, ts.start_time, ts.end_time
		from `tabTimetable Slot` ts
		where ts.academic_year = %(year)s and ts.semester = %(semester)s and ts.day = %(day)s and ts.name != %(name)s
		and ts.start_time < %(end)s and ts.end_time > %(start)s""",
		{
			"year": doc.academic_year,
			"semester": doc.semester,
			"day": doc.day,
			"name": doc.name or "",
			"start": doc.start_time,
			"end": doc.end_time,
		},
		as_dict=True,
	)


def lecturers(group: str) -> list[str]:
	return frappe.get_all("Student Group Instructor", filters={"parent": group}, pluck="instructor")


def students(group: str) -> set[str]:
	return set(frappe.get_all("Student Group Student", filters={"parent": group, "active": 1}, pluck="student"))


def room_name(room: str | None) -> str:
	return (frappe.db.get_value("Room", room, "room_name") if room else None) or room or ""


def code(course: str | None) -> str:
	return (frappe.get_cached_value("Course", course, "educore_course_code") if course else None) or course or ""


def cohort_courses(course: str) -> dict[str, str]:
	"""The other required modules taken in the same year of study as this one, where it is required too: course:
	the programme they share (the programmes' current curricula)"""
	rows = frappe.db.sql(
		"""select b.course, a.parent as program
		from `tabProgram Course` a
		join `tabProgram Course` b on b.parent = a.parent and b.parenttype = 'Program' and b.course != a.course
			and b.required = 1 and ifnull(b.educore_year, 1) = ifnull(a.educore_year, 1)
		where a.parenttype = 'Program' and a.course = %s and a.required = 1""",
		course,
		as_dict=True,
	)
	out: dict[str, str] = {}
	for r in rows:
		out.setdefault(r.course, r.program)
	return out


def clashes(doc) -> list[str]:
	"""Who would be in two places at once, in plain words (empty: none)"""
	from educore.institution import rules as institution

	found = []
	others = _overlapping(doc)
	if not others:
		return found
	mine_lecturers = set(lecturers(doc.student_group))
	mine_students = students(doc.student_group)
	cohort = cohort_courses(doc.course) if doc.course and institution.on("timetable_cohort_clashes") else {}
	for other in others:
		hours = f"{_t(other.start_time)}–{_t(other.end_time)}"
		if other.room == doc.room:
			found.append(_("{0} is booked for {1} on {2}, {3}").format(room_name(doc.room), other.student_group, doc.day, hours))
		if other.student_group == doc.student_group:
			found.append(_("{0} already meets on {1}, {2}").format(doc.student_group, doc.day, hours))
			continue
		both = mine_lecturers & set(lecturers(other.student_group))
		for instructor in sorted(both):
			name = frappe.db.get_value("Instructor", instructor, "instructor_name") or instructor
			found.append(_("{0} teaches {1} on {2}, {3}").format(name, other.student_group, doc.day, hours))
		shared = mine_students & students(other.student_group)
		if shared:
			found.append(
				_("{0} students are also in {1} on {2}, {3}").format(len(shared), other.student_group, doc.day, hours)
				if len(shared) > 1
				else _("A student is also in {0} on {1}, {2}").format(other.student_group, doc.day, hours)
			)
		if other.campus == doc.campus and other.course in cohort:
			found.append(
				_("{0} meets on {1}, {2}, and both are core modules of the same year of {3}").format(
					code(other.course), doc.day, hours, cohort[other.course]
				)
			)
	return list(dict.fromkeys(found))


def between_courses(courses: list[str], campus: str | None, academic_year: str | None) -> list[str]:
	"""The chosen courses that meet at the same time on the campus in the year, in plain words (empty: none, or no
	timetable yet)"""
	if not courses or not campus or not academic_year:
		return []
	groups = {
		g.name: g.course
		for g in frappe.get_all(
			"Student Group",
			filters={"group_based_on": "Course", "course": ("in", courses), "campus": campus, "academic_year": academic_year, "disabled": 0},
			fields=["name", "course"],
		)
	}
	if len(set(groups.values())) < 2:
		return []
	rows = frappe.get_all(
		"Timetable Slot",
		filters={"student_group": ("in", list(groups))},
		fields=["student_group", "semester", "day", "start_time", "end_time"],
		limit=0,
	)
	found = []
	for i, a in enumerate(rows):
		for b in rows[i + 1 :]:
			if groups[a.student_group] == groups[b.student_group] or a.semester != b.semester or a.day != b.day:
				continue
			if get_time(a.start_time) < get_time(b.end_time) and get_time(b.start_time) < get_time(a.end_time):
				first, second = sorted((code(groups[a.student_group]), code(groups[b.student_group])))
				start = max(get_time(a.start_time), get_time(b.start_time)).strftime("%H:%M")
				end = min(get_time(a.end_time), get_time(b.end_time)).strftime("%H:%M")
				found.append(_("{0} and {1} both meet on {2}, {3}–{4} ({5})").format(first, second, a.day, start, end, a.semester))
	return list(dict.fromkeys(found))


def warnings(doc) -> list[str]:
	seats = cint(frappe.db.get_value("Room", doc.room, "seating_capacity"))
	size = len(students(doc.student_group))
	if seats and size > seats:
		return [_("{0} has {1} seats for {2} students").format(room_name(doc.room), seats, size)]
	return []


def validate_slot(doc, method=None):
	if doc.day not in DAYS:
		frappe.throw(_("Choose the day"))
	if doc.semester not in SEMESTERS:
		frappe.throw(_("Choose the semester"))
	if not doc.start_time or not doc.end_time or get_time(doc.end_time) <= get_time(doc.start_time):
		frappe.throw(_("The class ends after it starts"))
	if get_time(doc.start_time) < get_time(EARLIEST) or get_time(doc.end_time) > get_time(LATEST):
		frappe.throw(_("Classes are between {0} and {1}").format(EARLIEST, LATEST))
	group = frappe.db.get_value("Student Group", doc.student_group, ["campus", "academic_year", "course"], as_dict=True)
	if not group:
		frappe.throw(_("Unknown class {0}").format(doc.student_group))
	doc.campus, doc.academic_year, doc.course = group.campus, group.academic_year, group.course
	room_campus, disabled = frappe.db.get_value("Room", doc.room, ["campus", "educore_disabled"]) or (None, None)
	if room_campus != doc.campus:
		frappe.throw(_("{0} is not on {1}").format(room_name(doc.room), doc.campus))
	if disabled and doc.has_value_changed("room"):
		frappe.throw(_("{0} is not in use").format(room_name(doc.room)))
	found = clashes(doc)
	if found:
		frappe.throw(_("Two places at once:") + "<br>" + "<br>".join(f"• {c}" for c in found), title=_("Clash"))


# --- reading ---------------------------------------------------------------------------------------------


def current_semester(academic_year: str | None = None) -> tuple[str | None, str]:
	"""The academic year and semester today falls in. Between semesters (a holiday): the next one once its timetable
	is set, else the one just ended. Else the first semester of the year asked for."""
	today = frappe.utils.nowdate()
	year = {"academic_year": academic_year} if academic_year else {}
	fields = ["academic_year", "term_name"]
	term = frappe.db.get_value(
		"Academic Term", {"term_start_date": ("<=", today), "term_end_date": (">=", today), **year}, fields, as_dict=True
	)
	if not term or term.term_name not in SEMESTERS:
		upcoming = frappe.db.get_value(
			"Academic Term", {"term_start_date": (">", today), "term_name": ("in", SEMESTERS), **year}, fields,
			as_dict=True, order_by="term_start_date asc",
		)
		ended = frappe.db.get_value(
			"Academic Term", {"term_end_date": ("<", today), "term_name": ("in", SEMESTERS), **year}, fields,
			as_dict=True, order_by="term_end_date desc",
		)
		ready = upcoming and frappe.db.exists("Timetable Slot", {"academic_year": upcoming.academic_year, "semester": upcoming.term_name})
		term = upcoming if ready or not ended else ended
	if term and term.term_name in SEMESTERS:
		return term.academic_year, term.term_name
	return academic_year, SEMESTERS[0]


def slots(filters: dict) -> list[dict]:
	rows = frappe.get_all(
		"Timetable Slot",
		filters=filters,
		fields=["name", "student_group", "course", "campus", "academic_year", "semester", "day", "start_time", "end_time", "room", "kind"],
		limit=0,
	)
	codes = {
		c.name: c
		for c in frappe.get_all(
			"Course", filters={"name": ("in", list({r.course for r in rows}) or [""])}, fields=["name", "educore_course_code", "course_name"]
		)
	}
	out = []
	for r in rows:
		names = frappe.get_all("Student Group Instructor", filters={"parent": r.student_group}, pluck="instructor_name")
		course = codes.get(r.course) or frappe._dict()
		out.append(
			{
				**r,
				"start_time": _t(r.start_time),
				"end_time": _t(r.end_time),
				"code": course.get("educore_course_code") or r.course,
				"course_name": course.get("course_name") or r.course,
				"lecturers": names,
				"room_name": room_name(r.room),
			}
		)
	return sorted(out, key=lambda s: (DAYS.index(s["day"]), s["start_time"], s["code"]))


def week_of_groups(groups: list[str], academic_year: str | None, semester: str) -> list[dict]:
	if not groups:
		return []
	return slots({"student_group": ("in", groups), "semester": semester, **({"academic_year": academic_year} if academic_year else {})})


# --- moves during the semester ----------------------------------------------------------------------------


def semester_running(academic_year: str | None, semester: str | None) -> bool:
	"""Today is inside the semester (its Academic Term)"""
	today = nowdate()
	return bool(
		academic_year
		and frappe.db.exists(
			"Academic Term",
			{"academic_year": academic_year, "term_name": semester, "term_start_date": ("<=", today), "term_end_date": (">=", today)},
		)
	)


def snapshot(doc) -> dict | None:
	"""What students and lecturers rely on about a weekly time, as it stands (None: not saved yet)"""
	if not doc or doc.is_new():
		return None
	source = doc
	return {
		"student_group": source.student_group,
		"course": source.course,
		"academic_year": source.academic_year,
		"semester": source.semester,
		"day": source.day,
		"start_time": _t(source.start_time),
		"end_time": _t(source.end_time),
		"room": source.room,
		"kind": source.kind,
	}


def _when(s: dict) -> str:
	return _("{0} {1}–{2} in {3}").format(s["day"], _t(s["start_time"]), _t(s["end_time"]), room_name(s["room"]))


def change_note(before: dict | None, after: dict | None) -> str | None:
	"""The change in one sentence (None: nothing students or lecturers rely on changed)"""
	slot = after or before
	if not slot:
		return None
	what = f"{code(slot['course'])} {(slot.get('kind') or _('class')).lower()}"
	if before and after:
		keys = ("semester", "day", "start_time", "end_time", "room")
		if all(str(before[k]) == str(after[k]) for k in keys):
			return None
		return _("The {0} on {1} moves to {2}.").format(what, _when(before), _when(after))
	if after:
		return _("A new {0} is added on {1}.").format(what, _when(after))
	return _("The {0} on {1} no longer takes place.").format(what, _when(before))


def tell_moved(before: dict | None, after: dict | None, record=None):
	"""Once the semester has started: the class's students and lecturers hear that a weekly time moved, was added or
	was taken off (Institution Settings timetable_tell_changes); the change is noted on the class"""
	from educore import notifications
	from educore.academics import notify
	from educore.institution import rules as institution

	slot = after or before
	note = change_note(before, after)
	if not note or not institution.on("timetable_tell_changes") or not semester_running(slot["academic_year"], slot["semester"]):
		return
	group = frappe.get_doc("Student Group", slot["student_group"])
	group.add_comment("Info", note)
	for student in sorted(students(slot["student_group"])):
		notify.send(student, "class_moved", record or group, code=code(slot["course"]), change=note)
	notifications.to_lecturers(
		slot["student_group"], _("Timetable change: {0}").format(code(slot["course"])), [note], record or group, page="attendance"
	)
