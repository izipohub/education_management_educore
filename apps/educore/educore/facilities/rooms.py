"""Rooms and laboratories: what each has, who looks after it, how it is booked, when it is out of service; and
whether a room is free at a time.

- A room (Education's Room, with EduCore's campus and type; educore.academics.timetable) records its facilities
  (projector, computers, whiteboard, air conditioning, wheelchair access), the member of staff responsible for it
  (a laboratory's technician, told of its bookings and faults), whether bookings need the Facilities Manager's
  approval, its safety rules (a booker confirms reading them), and whether it is hired out and at what rate.
- A room is closed for a period (Room Closure): no bookings or examinations in it then.
- A room is busy when the timetable has a class in it that day (a week of the semester; not on a calendar day
  without classes), an examination paper is written in it, it is booked, or it is closed.
"""

import frappe
from frappe import _
from frappe.utils import add_days, cint, get_datetime, getdate, now_datetime

from educore.academics.timetable import meets_on

FACILITIES = {
	"educore_projector": "Projector",
	"educore_computers": "Computers",
	"educore_whiteboard": "Whiteboard",
	"educore_air_conditioning": "Air conditioning",
	"educore_accessible": "Wheelchair access",
}
KEEP_ROLES = ("Facilities Manager", "Timetable Officer")
BUSY = ("Waiting", "Confirmed", "Out")
DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def facilities_of(room) -> list[str]:
	out = []
	for field, label in FACILITIES.items():
		value = room.get(field)
		if field == "educore_computers":
			if cint(value):
				out.append(_("{0} computers").format(cint(value)))
		elif value:
			out.append(_(label))
	return out


# --- closures -------------------------------------------------------------------------------------------


def validate_closure(doc):
	if getdate(doc.to_date) < getdate(doc.from_date):
		frappe.throw(_("The closure ends before it starts"))
	if not doc.recorded_by:
		doc.recorded_by = frappe.session.user


def closures(room: str, start, end) -> list:
	return frappe.get_all(
		"Room Closure",
		filters={"room": room, "from_date": ("<=", getdate(end)), "to_date": (">=", getdate(start))},
		fields=["name", "from_date", "to_date", "reason"],
		order_by="from_date asc",
	)


# --- busy -----------------------------------------------------------------------------------------------


def _term(day):
	return frappe.db.get_value(
		"Academic Term", {"term_start_date": ("<=", day), "term_end_date": (">=", day)}, ["academic_year", "term_name"], as_dict=True
	)


def _no_classes(day, room: str | None = None) -> bool:
	"""No classes that day on the university calendar, for everyone or the room's campus"""
	from educore.institution.calendar import no_classes_on

	campus = frappe.get_cached_value("Room", room, "campus") if room else None
	return bool(no_classes_on(day, campus))


def _days(start, end):
	day = getdate(start)
	while day <= getdate(end):
		yield day
		day = add_days(day, 1)


def _window(day, start, end) -> tuple[str, str]:
	"""The hours of [start, end] that fall on this day, HH:MM:SS"""
	s = get_datetime(start)
	e = get_datetime(end)
	from_t = s.strftime("%H:%M:%S") if getdate(s) == day else "00:00:00"
	to_t = e.strftime("%H:%M:%S") if getdate(e) == day else "23:59:59"
	return from_t, to_t


def clashes(room: str, start, end, exclude: str | None = None, statuses=BUSY) -> list[str]:
	"""Why the room is not free from start to end (nothing: free)"""
	from educore.academics.timetable import _t

	found = []
	for c in closures(room, start, end):
		found.append(_("Closed {0} to {1}: {2}").format(frappe.format(c.from_date, "Date"), frappe.format(c.to_date, "Date"), c.reason))
	for day in _days(start, end):
		from_t, to_t = _window(day, start, end)
		term = _term(day)
		if term and not _no_classes(day, room):
			for s in frappe.get_all(
				"Timetable Slot",
				filters={
					"room": room, "academic_year": term.academic_year, "semester": term.term_name, "day": DAYS[day.weekday()],
					"start_time": ("<", to_t), "end_time": (">", from_t),
				},
				fields=["student_group", "start_time", "end_time", "weeks", "academic_year", "semester"],
			):
				if not meets_on(s, day):
					continue
				found.append(_("{0} {1} to {2}: class {3}").format(frappe.format(day, "Date"), _t(s.start_time), _t(s.end_time), s.student_group))
		for p in frappe.db.sql(
			"""select p.student_group, p.start_time, p.end_time from `tabExamination Paper` p
			join `tabExamination Paper Room` r on r.parent = p.name
			where r.room = %s and p.exam_date = %s and p.start_time < %s and p.end_time > %s""",
			(room, day, to_t, from_t),
			as_dict=True,
		):
			found.append(_("{0} {1} to {2}: examination of {3}").format(frappe.format(day, "Date"), _t(p.start_time), _t(p.end_time), p.student_group))
	found += booked("room", room, start, end, exclude, statuses)
	return found


def booked(field: str, value: str, start, end, exclude: str | None = None, statuses=BUSY) -> list[str]:
	out = []
	for b in frappe.get_all(
		"Facility Booking",
		filters={field: value, "status": ("in", statuses), "starts_on": ("<", get_datetime(end)), "ends_on": (">", get_datetime(start)), "name": ("!=", exclude or "")},
		fields=["title", "starts_on", "ends_on", "booker_name", "organisation"],
	):
		out.append(
			_("{0} to {1}: booked by {2} for {3}").format(
				frappe.format(b.starts_on, "Datetime")[:-3], frappe.format(b.ends_on, "Datetime")[:-3], b.organisation or b.booker_name, b.title
			)
		)
	return out


def check_paper(doc, method=None):
	"""Examination Paper validate: not in a closed room, nor one booked then"""
	if not doc.exam_date or not doc.start_time or not doc.end_time:
		return
	start, end = f"{doc.exam_date} {doc.start_time}", f"{doc.exam_date} {doc.end_time}"
	for r in doc.rooms:
		problems = [f"{c.reason}" for c in closures(r.room, doc.exam_date, doc.exam_date)] + booked("room", r.room, start, end)
		if problems:
			name = frappe.db.get_value("Room", r.room, "room_name") or r.room
			frappe.throw(_("{0} is not free: {1}. The Facilities Manager can move the booking.").format(name, "; ".join(problems)))


def close_affecting(room: str, from_date, to_date, reason: str) -> list[str]:
	"""A room closed from to: its bookings then are cancelled (each booker told why); what else is in it then, as
	lines for the Facilities Manager to pass on (classes for the Timetable Officer, papers for Examinations)"""
	from educore.academics.timetable import _t
	from educore.facilities import bookings

	name = frappe.db.get_value("Room", room, "room_name") or room
	out = []
	for b in frappe.get_all(
		"Facility Booking",
		filters={"room": room, "status": ("in", (bookings.WAITING, bookings.CONFIRMED)), "starts_on": ("<=", f"{to_date} 23:59:59"), "ends_on": (">=", f"{from_date} 00:00:00")},
		fields=["name", "title", "starts_on", "booker_name"],
	):
		if get_datetime(b.starts_on) > now_datetime():
			bookings.cancel(b.name, _("{0} is closed: {1}").format(name, reason))
			out.append(_("Booking cancelled, {0} told: {1}, {2}").format(b.booker_name, b.title, frappe.format(b.starts_on, "Datetime")))
	for day in _days(from_date, to_date):
		term = _term(day)
		if not term or _no_classes(day, room):
			continue
		for s in frappe.get_all(
			"Timetable Slot",
			filters={"room": room, "academic_year": term.academic_year, "semester": term.term_name, "day": DAYS[day.weekday()]},
			fields=["student_group", "start_time", "end_time", "weeks", "academic_year", "semester"],
		):
			if not meets_on(s, day):
				continue
			line = _("Class to move: {0}, {1} {2} to {3}").format(s.student_group, _(DAYS[day.weekday()]), _t(s.start_time), _t(s.end_time))
			if line not in out:
				out.append(line)
	for p in frappe.get_all(
		"Examination Paper",
		filters={"exam_date": ("between", (getdate(from_date), getdate(to_date)))},
		fields=["name", "student_group", "exam_date"],
	):
		if frappe.db.exists("Examination Paper Room", {"parent": p.name, "room": room}):
			out.append(_("Examination to move: {0} on {1}").format(p.student_group, frappe.format(p.exam_date, "Date")))
	return out


def check_slot(doc, method=None):
	"""Timetable Slot validate: no confirmed booking in the room at those hours on any day of the semester ahead"""
	from educore.academics.timetable import _t

	if not doc.room or not doc.day:
		return
	term = frappe.db.get_value("Academic Term", {"academic_year": doc.academic_year, "term_name": doc.semester}, ["term_start_date", "term_end_date"], as_dict=True)
	if not term:
		return
	start = max(getdate(term.term_start_date), getdate(now_datetime()))
	weekday = DAYS.index(doc.day)
	# a closure of the room: refused when it covers every week left, a warning when only some
	weeks = [d for d in _days(start, term.term_end_date) if d.weekday() == weekday and meets_on(doc, d)]
	closed = [d for d in weeks if closures(doc.room, d, d)]
	if weeks and len(closed) == len(weeks):
		frappe.throw(_("{0} is closed for the rest of the semester").format(frappe.db.get_value("Room", doc.room, "room_name")))
	if closed:
		frappe.msgprint(
			_("{0} is closed on {1}: move the class those weeks").format(
				frappe.db.get_value("Room", doc.room, "room_name"), ", ".join(frappe.format(d, "Date") for d in closed[:5])
			),
			alert=True,
		)
	for b in frappe.get_all(
		"Facility Booking",
		filters={"room": doc.room, "status": ("in", BUSY), "starts_on": ("<=", f"{term.term_end_date} 23:59:59"), "ends_on": (">=", f"{start} 00:00:00")},
		fields=["title", "starts_on", "ends_on", "booker_name", "organisation"],
	):
		for day in _days(max(getdate(b.starts_on), start), min(getdate(b.ends_on), getdate(term.term_end_date))):
			if day.weekday() != weekday or _no_classes(day, doc.room) or not meets_on(doc, day):
				continue
			from_t, to_t = _window(day, b.starts_on, b.ends_on)
			if f"{_t(doc.start_time)}:00" < to_t and f"{_t(doc.end_time)}:00" > from_t:
				frappe.throw(
					_("{0} is booked on {1} by {2} for {3}: the Facilities Manager can move the booking").format(
						frappe.db.get_value("Room", doc.room, "room_name"), frappe.format(day, "Date"), b.organisation or b.booker_name, b.title
					)
				)


def free_rooms(campus: str, start, end, seats: int = 0, needs: list[str] | None = None) -> list[dict]:
	"""The campus's rooms in use that are free from start to end, with the seats and facilities asked for"""
	needs = needs or []
	out = []
	for r in frappe.get_all(
		"Room",
		filters={"campus": campus, "educore_disabled": 0},
		fields=["name", "room_name", "room_number", "seating_capacity", "educore_room_type", "educore_needs_approval", "educore_safety_rules", *FACILITIES],
		order_by="room_name asc",
	):
		if cint(r.seating_capacity) < cint(seats):
			continue
		if any(not r.get(f) for f in needs if f in FACILITIES):
			continue
		if clashes(r.name, start, end):
			continue
		out.append(
			{
				"name": r.name,
				"room_name": r.room_name,
				"room_number": r.room_number,
				"seats": cint(r.seating_capacity),
				"room_type": r.educore_room_type,
				"facilities": facilities_of(r),
				"needs_approval": bool(r.educore_needs_approval),
				"safety_rules": r.educore_safety_rules,
			}
		)
	return out
