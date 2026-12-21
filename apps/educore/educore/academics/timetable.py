"""Timetables: each class's weekly times in a semester, in a room on its campus.

A class is a course's Student Group on a campus for the year (educore.api.v1.teaching_allocation). The Timetable
Officer gives it its weekly times for a semester (Timetable Slot: day, hours, room, lecture, practical or tutorial); a
full-year course has times in both semesters. Rooms are Education's Room, with EduCore's campus and room type
(lecture room, laboratory, computer laboratory, hall), kept by the Timetable Officer and the Facilities Manager.

A time is refused when it puts anyone in two places at once in that semester: the room booked by another class, a
lecturer of the class teaching another class, or a student registered for both classes. A room with fewer seats than
the class has students is a warning, not a refusal (a class may meet in parts).

Each university sets (Institution Settings, Timetable): the days classes are held (default Monday to Saturday), the
earliest and latest hours (07:00 and 21:00), and whether a practical in a room of the wrong kind is a warning, refused
or not checked. The semesters are the academic year's terms on the calendar, whatever they are called. A slot may
meet in some teaching weeks only (1-7, odd, even, a list); two slots in different weeks do not clash.
"""

import frappe
from frappe import _
from frappe.utils import cint, get_time

DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
#: the semesters a year has when its terms are not yet on the calendar
SEMESTERS = ("Semester 1", "Semester 2")
PRACTICAL_ROOMS = ("Laboratory", "Computer laboratory")
KINDS = ("Lecture", "Practical", "Tutorial")
ROOM_TYPES = ("Lecture room", "Laboratory", "Computer laboratory", "Hall")
EARLIEST, LATEST = "07:00", "21:00"


def _t(value) -> str:
	"""HH:MM"""
	return get_time(value).strftime("%H:%M")


def teaching_days() -> tuple[str, ...]:
	"""The days classes are held, in week order (Institution Settings)"""
	from educore.institution import rules

	given = {d.strip().capitalize() for d in rules.text("teaching_days").split(",") if d.strip()}
	return tuple(d for d in DAYS if d in given) or DAYS[:6]


def hours() -> tuple[str, str]:
	"""The earliest and latest class hours (Institution Settings)"""
	from educore.institution import rules

	return (rules.text("classes_from") or EARLIEST).strip(), (rules.text("classes_until") or LATEST).strip()


def semesters_of(academic_year: str | None) -> list[str]:
	"""The academic year's terms on the calendar, in order; the default two while there are none"""
	names = frappe.get_all("Academic Term", filters={"academic_year": academic_year}, pluck="term_name", order_by="term_start_date asc") if academic_year else []
	return names or list(SEMESTERS)


def weeks_of(text: str | None) -> set[int] | None:
	"""The teaching weeks a slot meets in: None for every week"""
	text = (text or "").strip().lower()
	if not text:
		return None
	if text in ("odd", "even"):
		return {w for w in range(1, 53) if (w % 2 == 1) == (text == "odd")}
	weeks: set[int] = set()
	for part in text.replace(" ", "").split(","):
		if "-" in part:
			a, b = part.split("-", 1)
			if not a.isdigit() or not b.isdigit() or int(b) < int(a):
				frappe.throw(_("Weeks are numbers or ranges, e.g. 1-7, 9, 11"))
			weeks |= set(range(int(a), int(b) + 1))
		elif part.isdigit():
			weeks.add(int(part))
		else:
			frappe.throw(_("Weeks are numbers or ranges, e.g. 1-7, 9, 11, or odd or even"))
	return weeks


def week_number(academic_year: str, semester: str, day) -> int | None:
	"""The teaching week of the semester a day falls in (week 1 starts on the semester's first day)"""
	start = frappe.db.get_value("Academic Term", {"academic_year": academic_year, "term_name": semester}, "term_start_date")
	if not start:
		return None
	return (frappe.utils.getdate(day) - frappe.utils.getdate(start)).days // 7 + 1


def meets_on(slot, day) -> bool:
	"""Whether a slot meets on a day of its weekday: in its weeks (every week when none are set)"""
	weeks = weeks_of(slot.get("weeks"))
	if weeks is None:
		return True
	week = week_number(slot.academic_year, slot.semester, day)
	return week is None or week in weeks


def _share_weeks(a: str | None, b: str | None) -> bool:
	wa, wb = weeks_of(a), weeks_of(b)
	return wa is None or wb is None or bool(wa & wb)


def _overlapping(doc) -> list:
	"""Other slots on the same day and semester of the year whose hours overlap this one's"""
	return frappe.db.sql(
		"""select ts.name, ts.student_group, ts.room, ts.start_time, ts.end_time, ts.weeks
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


def clashes(doc) -> list[str]:
	"""Who would be in two places at once, in plain words (empty: none)"""
	found = []
	# a slot in other weeks of the semester (odd weeks against even weeks) is not at the same time
	others = [o for o in _overlapping(doc) if _share_weeks(doc.get("weeks"), o.weeks)]
	if not others:
		return found
	mine_lecturers = set(lecturers(doc.student_group))
	mine_students = students(doc.student_group)
	# every other class's lecturers and students in two queries, not two per overlapping slot
	groups = list({o.student_group for o in others})
	their_lecturers: dict[str, set] = {}
	for r in frappe.get_all("Student Group Instructor", filters={"parent": ("in", groups)}, fields=["parent", "instructor"]):
		their_lecturers.setdefault(r.parent, set()).add(r.instructor)
	their_students: dict[str, set] = {}
	for r in frappe.get_all("Student Group Student", filters={"parent": ("in", groups), "active": 1}, fields=["parent", "student"]):
		their_students.setdefault(r.parent, set()).add(r.student)
	for other in others:
		hours = f"{_t(other.start_time)}–{_t(other.end_time)}"
		if other.room == doc.room:
			found.append(_("{0} is booked for {1} on {2}, {3}").format(room_name(doc.room), other.student_group, doc.day, hours))
		if other.student_group == doc.student_group:
			found.append(_("{0} already meets on {1}, {2}").format(doc.student_group, doc.day, hours))
			continue
		both = mine_lecturers & their_lecturers.get(other.student_group, set())
		for instructor in sorted(both):
			name = frappe.db.get_value("Instructor", instructor, "instructor_name") or instructor
			found.append(_("{0} teaches {1} on {2}, {3}").format(name, other.student_group, doc.day, hours))
		shared = mine_students & their_students.get(other.student_group, set())
		if shared:
			found.append(
				_("{0} students are also in {1} on {2}, {3}").format(len(shared), other.student_group, doc.day, hours)
				if len(shared) > 1
				else _("A student is also in {0} on {1}, {2}").format(other.student_group, doc.day, hours)
			)
	return list(dict.fromkeys(found))


def room_kind(doc) -> str | None:
	"""A practical in a room of the wrong kind, in words (nothing: the right kind, or not a practical)"""
	if doc.get("kind") != "Practical" or not doc.room:
		return None
	needed = frappe.db.get_value("Course", doc.course, "educore_practical_room") if doc.get("course") else None
	room_type = frappe.db.get_value("Room", doc.room, "educore_room_type")
	if (needed and room_type != needed) or (not needed and room_type not in PRACTICAL_ROOMS):
		return _("{0} is a {1}; this practical needs a {2}").format(room_name(doc.room), (room_type or _("room")).lower(), (needed or _("laboratory")).lower())
	return None


def warnings(doc) -> list[str]:
	from educore.institution import rules

	out = []
	seats = cint(frappe.db.get_value("Room", doc.room, "seating_capacity"))
	size = len(students(doc.student_group))
	if seats and size > seats:
		out.append(_("{0} has {1} seats for {2} students").format(room_name(doc.room), seats, size))
	if rules.text("room_type_check") == "Warn" and (wrong := room_kind(doc)):
		out.append(wrong)
	return out


def validate_slot(doc, method=None):
	from educore.institution import rules

	if doc.day not in teaching_days():
		frappe.throw(_("Classes are held on {0}").format(", ".join(_(d) for d in teaching_days())))
	if not doc.start_time or not doc.end_time or get_time(doc.end_time) <= get_time(doc.start_time):
		frappe.throw(_("The class ends after it starts"))
	earliest, latest = hours()
	if get_time(doc.start_time) < get_time(earliest) or get_time(doc.end_time) > get_time(latest):
		frappe.throw(_("Classes are between {0} and {1}").format(earliest, latest))
	group = frappe.db.get_value("Student Group", doc.student_group, ["campus", "academic_year", "course"], as_dict=True)
	if not group:
		frappe.throw(_("Unknown class {0}").format(doc.student_group))
	doc.campus, doc.academic_year, doc.course = group.campus, group.academic_year, group.course
	if doc.semester not in semesters_of(doc.academic_year):
		frappe.throw(_("Choose the semester: {0}").format(", ".join(semesters_of(doc.academic_year))))
	doc.weeks = (doc.get("weeks") or "").strip() or None
	weeks_of(doc.weeks)  # refused when not understood
	if rules.text("room_type_check") == "Refuse" and (wrong := room_kind(doc)):
		frappe.throw(wrong)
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
	if not term:
		upcoming = frappe.db.get_value(
			"Academic Term", {"term_start_date": (">", today), **year}, fields,
			as_dict=True, order_by="term_start_date asc",
		)
		ended = frappe.db.get_value(
			"Academic Term", {"term_end_date": ("<", today), **year}, fields,
			as_dict=True, order_by="term_end_date desc",
		)
		ready = upcoming and frappe.db.exists("Timetable Slot", {"academic_year": upcoming.academic_year, "semester": upcoming.term_name})
		term = upcoming if ready or not ended else ended
	if term:
		return term.academic_year, term.term_name
	return academic_year, semesters_of(academic_year)[0]


def slots(filters: dict) -> list[dict]:
	rows = frappe.get_all(
		"Timetable Slot",
		filters=filters,
		fields=["name", "student_group", "course", "campus", "academic_year", "semester", "day", "start_time", "end_time", "room", "kind", "weeks"],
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
