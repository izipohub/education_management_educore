"""Working days and hours: the university's working week and holidays, as the staff holiday list holds them
(educore.staff.leave.sync_holidays: every weekend day and every holiday on the calendar). Used to count a
service request's working days and a fault's working hours."""

import datetime

import frappe
from frappe.utils import add_days, add_to_date, get_datetime, get_time, getdate


def off_days(start, end) -> set:
	"""The days off from start to end: the staff holiday list's, else Saturdays and Sundays"""
	from educore.staff import leave

	start, end = getdate(start), getdate(end)
	if frappe.db.exists("Holiday List", leave.HOLIDAY_LIST):
		return set(
			frappe.get_all(
				"Holiday",
				filters={"parent": leave.HOLIDAY_LIST, "parenttype": "Holiday List", "holiday_date": ("between", (start, end))},
				pluck="holiday_date",
			)
		)
	out, day = set(), start
	while day <= end:
		if day.weekday() >= 5:
			out.add(day)
		day = add_days(day, 1)
	return out


def add_working_days(start, days: int):
	"""The date that many working days after start (start itself not counted)"""
	day = getdate(start)
	off = off_days(day, add_days(day, days * 3 + 30))
	left = days
	while left > 0:
		day = add_days(day, 1)
		if day not in off:
			left -= 1
	return day


def _window(starts, ends):
	starts, ends = get_time(starts or "08:00:00"), get_time(ends or "17:00:00")
	return (starts, ends) if ends > starts else None


def add_working_hours(start, hours: float, starts="08:00:00", ends="17:00:00"):
	"""The moment that many working hours (between starts and ends on working days) after start"""
	start = get_datetime(start)
	window = _window(starts, ends)
	if not window:
		return add_to_date(start, hours=hours)
	left = hours * 3600
	off = off_days(start, add_days(start, int(hours / 4) + 60))
	day, moment = start.date(), start
	for _ in range(800):
		if day not in off:
			opens, closes = datetime.datetime.combine(day, window[0]), datetime.datetime.combine(day, window[1])
			now = max(moment, opens)
			if now < closes:
				room = (closes - now).total_seconds()
				if left <= room:
					return now + datetime.timedelta(seconds=left)
				left -= room
		day = add_days(day, 1)
		moment = datetime.datetime.combine(day, window[0])
	return add_to_date(start, hours=hours)


def working_hours_between(start, end, starts="08:00:00", ends="17:00:00") -> float:
	"""The working hours from start to end"""
	start, end = get_datetime(start), get_datetime(end)
	if end <= start:
		return 0.0
	window = _window(starts, ends)
	if not window:
		return (end - start).total_seconds() / 3600
	off = off_days(start, end)
	total, day = 0.0, start.date()
	while day <= end.date():
		if day not in off:
			opens = max(datetime.datetime.combine(day, window[0]), start)
			closes = min(datetime.datetime.combine(day, window[1]), end)
			if closes > opens:
				total += (closes - opens).total_seconds()
		day = add_days(day, 1)
	return total / 3600
