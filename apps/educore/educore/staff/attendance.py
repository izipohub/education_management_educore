"""Staff check-in, on HRMS's Employee Checkin.

- Administrative staff check in when they arrive and out when they leave, from their phone or computer. Positions
  HR exempts do not (by default the lecturers and academic leaders: their teaching shows in the class registers
  and the timetable).
- On campus: the browser's location must lie within the campus's radius of the point HR sets for it (Campus), with
  an accuracy no worse than that radius, at the staff member's own campus (Employee branch, where it is a campus).
  Away from campus (fieldwork, a meeting elsewhere), or when the device gives no location, they check in with
  a reason their line manager sees. Until HR sets a campus location, check-ins are recorded without the test.
- The working day and the grace are HR's (Staff Attendance Settings). From the day checking in begins, each
  working day (no weekend, university holiday or approved full-day leave) is judged: arriving after the start
  and grace is "Late", leaving before the end less the grace "Left early", a day without checking out "No
  check-out", and a working day without any check-in "Absent".
- The staff member may explain a flagged day; their line manager (HR without one) decides it: excused, not
  excused, or, for an absence, unpaid leave. Check-ins never change pay on their own: only that unpaid leave
  does, through payroll, and not once the month's payroll is submitted. Nobody decides their own day.
"""

import math

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, get_datetime, get_first_day, get_last_day, get_time, getdate, now_datetime, nowdate

from educore.staff import leave

SETTINGS = "Staff Attendance Settings"
NOTE = "Staff Attendance Note"
IN, OUT = "IN", "OUT"
LATE, EARLY, NO_OUT, ABSENT = "Late", "Left early", "No check-out", "Absent"
EXCUSED, NOT_EXCUSED, UNPAID = "Excused", "Not excused", "Unpaid leave"
#: positions that do not check in, until HR changes them
DEFAULT_EXEMPT = ("Lecturer", "Head of Department", "Dean", "Pro-Vice-Chancellor", "Vice-Chancellor")
#: flagged days stay open for review this long
REVIEW_DAYS = 31
DEVICE = "EduCore"


# --- setup ----------------------------------------------------------------------------------------------


def ensure_defaults():
	doc = frappe.get_single(SETTINGS)
	if doc.checking_from:
		return
	doc.checking_from = nowdate()
	doc.starts_at = doc.starts_at or "08:00:00"
	doc.ends_at = doc.ends_at or "17:00:00"
	doc.grace_minutes = 15 if doc.grace_minutes is None else doc.grace_minutes
	for position in DEFAULT_EXEMPT:
		if frappe.db.exists("Role Profile", position):
			doc.append("exempt_positions", {"position": position})
	doc.flags.ignore_permissions = True
	doc.save()


def validate_settings(doc):
	start, end = _seconds(doc.starts_at), _seconds(doc.ends_at)
	if end <= start:
		frappe.throw(_("The working day must end after it starts"))
	if cint(doc.grace_minutes) * 60 * 2 >= end - start:
		frappe.throw(_("The grace is too long for the working day"))


def _seconds(t) -> int:
	t = get_time(t)
	return t.hour * 3600 + t.minute * 60 + t.second


def settings():
	return frappe.get_cached_doc(SETTINGS)


# --- who ------------------------------------------------------------------------------------------------


def exempt_positions() -> set[str]:
	return set(frappe.get_all("Staff Attendance Exempt Position", filters={"parent": SETTINGS}, pluck="position"))


def checking(employees: list[str]) -> set[str]:
	"""Those of these staff members who check in: active, with a login, holding no exempt position"""
	if not employees:
		return set()
	rows = frappe.get_all("Employee", filters={"name": ("in", employees), "status": "Active", "user_id": ("is", "set")}, fields=["name", "user_id"], limit=0)
	exempt = exempt_positions()
	held: dict[str, set] = {}
	if rows and exempt:
		for r in frappe.get_all("User Role Profile", filters={"parent": ("in", [r.user_id for r in rows]), "parenttype": "User"}, fields=["parent", "role_profile"], limit=0):
			held.setdefault(r.parent, set()).add(r.role_profile)
	return {r.name for r in rows if not (held.get(r.user_id, set()) & exempt)}


def checks_in(employee: str | None) -> bool:
	return bool(employee) and employee in checking([employee])


def can_review(employee: str, user: str | None = None) -> bool:
	"""The line manager, or HR for staff without one (in their scope); never one's own"""
	user = user or frappe.session.user
	if frappe.db.get_value("Employee", employee, "user_id") == user:
		return False
	manager = leave.approver(employee)
	if manager:
		from educore.staff import acting

		return manager == user or acting.covers(user, manager)
	return leave.is_hr(user) and employee in leave.hr_scope(user)


def team(user: str | None = None) -> list[str]:
	"""The staff whose attendance this person sees: those reporting to them, and HR's scope; only those who
	check in"""
	user = user or frappe.session.user
	mine = leave.employee_of(user)
	names = set(frappe.get_all("Employee", filters={"reports_to": mine, "status": "Active"}, pluck="name")) if mine else set()
	if leave.is_hr(user):
		names |= set(leave.hr_scope(user))
	names.discard(mine)
	return sorted(checking(list(names)))


# --- where ----------------------------------------------------------------------------------------------


def _metres(lat1, lon1, lat2, lon2) -> float:
	"""The distance over the earth's surface (haversine)"""
	r = 6_371_000
	p1, p2 = math.radians(lat1), math.radians(lat2)
	dp, dl = p2 - p1, math.radians(lon2 - lon1)
	a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
	return 2 * r * math.asin(math.sqrt(a))


def located_campuses() -> list:
	return [
		c
		for c in frappe.get_all("Campus", filters={"disabled": 0}, fields=["name", "campus_name", "latitude", "longitude", "check_in_radius"], limit=0)
		if flt(c.latitude) or flt(c.longitude)
	]


def nearest(latitude, longitude):
	"""(campus, metres from its point, within its radius) for the nearest located campus, or None"""
	best = None
	for c in located_campuses():
		d = _metres(flt(latitude), flt(longitude), flt(c.latitude), flt(c.longitude))
		if best is None or d < best[1]:
			best = (c.name, d, d <= (cint(c.check_in_radius) or 300))
	return best


# --- checking in and out --------------------------------------------------------------------------------


def _today_logs(employee: str, on=None) -> list:
	day = getdate(on or nowdate())
	return frappe.get_all(
		"Employee Checkin",
		filters={"employee": employee, "time": ("between", (f"{day} 00:00:00", f"{day} 23:59:59"))},
		fields=["name", "log_type", "time", "educore_campus", "educore_off_campus", "educore_reason"],
		order_by="time asc",
		limit=0,
	)


def next_log(employee: str) -> str:
	logs = _today_logs(employee)
	return OUT if logs and logs[-1].log_type == IN else IN


def check(employee: str, latitude=None, longitude=None, accuracy=None, reason: str | None = None) -> dict:
	"""Check in, or out if checked in; away from campus (or without a location) only with a reason"""
	if not checks_in(employee):
		frappe.throw(_("Your position does not check in"), frappe.PermissionError)
	now = now_datetime().replace(microsecond=0)
	logs = _today_logs(employee)
	log_type = OUT if logs and logs[-1].log_type == IN else IN
	if logs and (now - get_datetime(logs[-1].time)).total_seconds() < 60:
		frappe.throw(_("You checked {0} a moment ago").format(_("in") if logs[-1].log_type == IN else _("out")))
	located = latitude not in (None, "") and longitude not in (None, "")
	campus, distance, away = None, None, False
	if located_campuses():
		found = nearest(latitude, longitude) if located else None
		if found:
			campus, distance, inside = found
			away = not inside
			# a reading less precise than the campus's radius does not confirm the place (a browser's location is
			# self-reported, and a rough fix from far away can land inside the circle)
			radius = cint(frappe.db.get_value("Campus", campus, "check_in_radius")) or 300
			if accuracy not in (None, "") and flt(accuracy) > radius:
				away = True
			# another campus than their own: allowed, with a reason their manager sees
			own = frappe.db.get_value("Employee", employee, "branch")
			if own and frappe.db.exists("Campus", own) and own != campus:
				away = True
		else:
			away = True  # no location from the device: it cannot be confirmed
	reason = (reason or "").strip()
	if away and not reason:
		return {
			"needs_reason": True,
			"log_type": log_type,
			"located": located,
			"campus": frappe.db.get_value("Campus", campus, "campus_name") if campus else None,
			"distance": round(distance) if distance is not None else None,
		}
	doc = frappe.get_doc(
		{
			"doctype": "Employee Checkin",
			"employee": employee,
			"log_type": log_type,
			"time": now,
			"device_id": DEVICE,
			"latitude": flt(latitude) if located else None,
			"longitude": flt(longitude) if located else None,
			"educore_campus": campus,
			"educore_distance": round(distance) if distance is not None else None,
			"educore_accuracy": round(flt(accuracy)) if accuracy not in (None, "") else None,
			"educore_off_campus": 1 if away else 0,
			"educore_reason": reason if away else None,
		}
	)
	doc.flags.ignore_permissions = True
	doc.insert()
	return {"needs_reason": False, "log_type": log_type, "time": str(doc.time), "off_campus": away}


# --- judging days ---------------------------------------------------------------------------------------


def _holidays(start, end) -> dict:
	return {
		getdate(h.holiday_date): h.description
		for h in frappe.get_all(
			"Holiday",
			filters={"parent": leave.HOLIDAY_LIST, "parenttype": "Holiday List", "holiday_date": ("between", (start, end))},
			fields=["holiday_date", "description"],
			limit=0,
		)
	}


def _leave(employees, start, end) -> dict:
	"""(employee, day): (leave type, half day) for approved leave"""
	out = {}
	for a in frappe.get_all(
		"Leave Application",
		filters={"employee": ("in", employees), "docstatus": 1, "status": leave.APPROVED, "from_date": ("<=", end), "to_date": (">=", start)},
		fields=["employee", "leave_type", "from_date", "to_date", "half_day", "half_day_date"],
		limit=0,
	):
		day = max(getdate(a.from_date), getdate(start))
		while day <= min(getdate(a.to_date), getdate(end)):
			half = bool(a.half_day) and (getdate(a.half_day_date or a.from_date) == day)
			out[(a.employee, day)] = (a.leave_type, half)
			day = add_days(day, 1)
	return out


def _logs(employees, start, end) -> dict:
	out = {}
	for c in frappe.get_all(
		"Employee Checkin",
		filters={"employee": ("in", employees), "time": ("between", (f"{start} 00:00:00", f"{end} 23:59:59"))},
		fields=["employee", "log_type", "time", "educore_off_campus", "educore_reason"],
		order_by="time asc",
		limit=0,
	):
		out.setdefault((c.employee, getdate(c.time)), []).append(c)
	return out


def _notes(employees, start, end) -> dict:
	return {
		(n.employee, getdate(n.date)): n
		for n in frappe.get_all(
			NOTE,
			filters={"employee": ("in", employees), "date": ("between", (start, end))},
			fields=["name", "employee", "date", "explanation", "outcome", "decision_note", "decided_by"],
			limit=0,
		)
	}


def days(employees: list[str], start, end) -> dict:
	"""Each staff member's days from start to end, judged: {employee: [day, …]}"""
	start, end = getdate(start), getdate(end)
	if not employees:
		return {}
	s = settings()
	begin, finish, grace = _seconds(s.starts_at), _seconds(s.ends_at), cint(s.grace_minutes) * 60
	since = getdate(s.checking_from or nowdate())
	today = getdate()
	holidays, leaves, logs, notes = _holidays(start, end), _leave(employees, start, end), _logs(employees, start, end), _notes(employees, start, end)
	people = {
		e.name: e
		for e in frappe.get_all("Employee", filters={"name": ("in", employees)}, fields=["name", "date_of_joining", "relieving_date"], limit=0)
	}
	out = {}
	for employee in employees:
		e = people.get(employee)
		rows = []
		day = start
		while day <= end:
			entries = logs.get((employee, day), [])
			on_leave, half = leaves.get((employee, day), (None, False))
			judged = (
				day >= since
				and day <= today
				and day not in holidays
				and not (on_leave and not half)
				and (not e or not e.date_of_joining or day >= getdate(e.date_of_joining))
				and (not e or not e.relieving_date or day <= getdate(e.relieving_date))
			)
			ins = [c for c in entries if c.log_type == IN]
			outs = [c for c in entries if c.log_type == OUT]
			first_in = get_datetime(ins[0].time) if ins else None
			last_out = get_datetime(outs[-1].time) if outs else None
			still_in = bool(entries) and entries[-1].log_type == IN
			flags = []
			if judged:
				if not entries:
					if day < today:
						flags.append(ABSENT)
				else:
					if first_in and not half and _seconds(first_in.time()) > begin + grace:
						flags.append(LATE)
					if day < today:
						if still_in:
							flags.append(NO_OUT)
						elif last_out and not half and _seconds(last_out.time()) < finish - grace:
							flags.append(EARLY)
			note = notes.get((employee, day))
			rows.append(
				{
					"date": str(day),
					"holiday": holidays.get(day),
					"leave": on_leave,
					"half_day": half,
					"judged": judged,
					"first_in": first_in.strftime("%H:%M") if first_in else None,
					"last_out": last_out.strftime("%H:%M") if last_out else None,
					"in_now": still_in and day == today,
					"away": [c.educore_reason for c in entries if c.educore_off_campus],
					"flags": flags,
					"explanation": note.explanation if note else None,
					"outcome": note.outcome if note else None,
					"decision_note": note.decision_note if note else None,
				}
			)
			day = add_days(day, 1)
		out[employee] = rows
	return out


def flagged(employees: list[str], days_back: int = REVIEW_DAYS) -> list[dict]:
	"""The flagged days of these staff not yet decided, newest first"""
	end = getdate()
	start = add_days(end, -days_back)
	out = []
	for employee, rows in days(employees, start, end).items():
		out += [{**r, "employee": employee} for r in rows if r["flags"] and not r["outcome"]]
	return sorted(out, key=lambda r: r["date"], reverse=True)


def to_review(user: str | None = None) -> list[dict]:
	user = user or frappe.session.user
	return [r for r in flagged(team(user)) if can_review(r["employee"], user)]


# --- explaining and deciding ------------------------------------------------------------------------------


def _day(employee: str, on) -> dict:
	on = getdate(on)
	return days([employee], on, on)[employee][0]


def _note(employee: str, on):
	name = frappe.db.get_value(NOTE, {"employee": employee, "date": getdate(on)})
	return frappe.get_doc(NOTE, name) if name else frappe.get_doc({"doctype": NOTE, "employee": employee, "date": getdate(on)})


def explain(employee: str, on, explanation: str):
	"""The staff member's explanation of a flagged day, until it is decided"""
	explanation = (explanation or "").strip()
	if not explanation:
		frappe.throw(_("Write the explanation"))
	day = _day(employee, on)
	if not day["flags"]:
		frappe.throw(_("This day is not flagged"))
	doc = _note(employee, on)
	if doc.outcome:
		frappe.throw(_("This day is already decided"))
	doc.set("flagged", ", ".join(day["flags"]))
	doc.explanation, doc.explained_on = explanation, now_datetime()
	doc.flags.ignore_permissions = True
	doc.save()
	from educore import notifications

	manager = leave.approver(employee)
	if manager:
		name = frappe.db.get_value("Employee", employee, "employee_name")
		notifications.post(
			manager,
			_("{0} explains {1}").format(name, frappe.utils.formatdate(on, "d MMMM")),
			f"{doc.flagged}: {explanation}",
			"/staff-attendance",
			doc,
		)
	return doc


def decide(employee: str, on, outcome: str, note: str | None = None):
	"""The line manager's (or HR's) decision on a flagged day"""
	if not can_review(employee):
		frappe.throw(_("This staff member's attendance is not yours to decide"), frappe.PermissionError)
	if outcome not in (EXCUSED, NOT_EXCUSED, UNPAID):
		frappe.throw(_("Choose excused, not excused or unpaid leave"))
	note = (note or "").strip()
	if outcome != EXCUSED and not note:
		frappe.throw(_("Say why: the staff member reads it"))
	day = _day(employee, on)
	if not day["flags"]:
		frappe.throw(_("This day is not flagged"))
	doc = _note(employee, on)
	if doc.outcome:
		frappe.throw(_("This day is already decided"))
	if outcome == UNPAID:
		if ABSENT not in day["flags"]:
			frappe.throw(_("Only an absence can become unpaid leave"))
		from educore.staff import payroll

		payroll.check_change(employee, on, on)  # a paid month is corrected in the next payroll
		doc.leave_application = _unpaid_leave(employee, on, note).name
	doc.set("flagged", ", ".join(day["flags"]))
	doc.outcome, doc.decision_note = outcome, note or None
	doc.decided_by, doc.decided_on = frappe.session.user, now_datetime()
	doc.flags.ignore_permissions = True
	doc.save()
	_tell(employee, on, doc)
	return doc


def _unpaid_leave(employee: str, on, note: str):
	doc = frappe.get_doc(
		{
			"doctype": "Leave Application",
			"employee": employee,
			"leave_type": leave.UNPAID,
			"from_date": getdate(on),
			"to_date": getdate(on),
			"description": _("Absent without leave (staff check-in)"),
			"leave_approver": leave.approver(employee),
			"status": leave.APPROVED,
			"posting_date": nowdate(),
			"follow_via_email": 0,
			"educore_decision_note": note,
		}
	)
	doc.flags.ignore_permissions = True
	doc.insert()
	doc.submit()
	return doc


def _tell(employee: str, on, doc):
	from educore import notifications

	user = frappe.db.get_value("Employee", employee, "user_id")
	if not user:
		return
	when = frappe.utils.formatdate(on, "d MMMM yyyy")
	if doc.outcome == UNPAID:
		notifications.email(
			user,
			_("Your absence on {0} is unpaid leave").format(when),
			[
				_("You did not check in on {0} and had no approved leave. The day is recorded as unpaid leave and is deducted from that month's pay.").format(when),
				doc.decision_note,
			],
			"check-in",
			doc,
			_("Human Resources"),
			formal=True,  # it is deducted from pay
		)
	else:
		subject = (_("{0}: excused") if doc.outcome == EXCUSED else _("{0}: not excused")).format(when)
		notifications.post(user, subject, f"{doc.flagged}" + (f"\n\n{doc.decision_note}" if doc.decision_note else ""), "/check-in", doc)


# --- summaries ------------------------------------------------------------------------------------------


def month_report(employees: list[str], month) -> list[dict]:
	"""Per staff member, the month so far: working days, present, late, left early, no check-out, absent, on leave,
	away from campus"""
	start = get_first_day(month)
	end = min(get_last_day(month), getdate())
	out = []
	if end < start:
		return out
	names = dict(frappe.get_all("Employee", filters={"name": ("in", employees or [""])}, fields=["name", "employee_name"], as_list=True, limit=0))
	for employee, rows in days(employees, start, end).items():
		judged = [r for r in rows if r["judged"]]
		count = lambda flag: sum(1 for r in judged if flag in r["flags"])  # noqa: E731
		out.append(
			{
				"employee": employee,
				"employee_name": names.get(employee, employee),
				"working_days": len(judged),
				"present": sum(1 for r in judged if r["first_in"]),
				"late": count(LATE),
				"left_early": count(EARLY),
				"no_check_out": count(NO_OUT),
				"absent": count(ABSENT),
				"unpaid": sum(1 for r in rows if r["outcome"] == UNPAID),
				"on_leave": sum(1 for r in rows if r["leave"] and not r["holiday"]),
				"away": sum(1 for r in rows if r["away"]),
			}
		)
	return sorted(out, key=lambda r: r["employee_name"])
