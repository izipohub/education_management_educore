"""Approvals that wait on one person, when that person is away.

Leave applications, flagged attendance and purchase requests go to one person: the line manager or the unit's budget
holder. When they are on leave or have left, the queue would be stuck. Two ways out, both recorded:

- an acting appointment (Acting Appointment: who acts for whom, from and to), set by HR: the acting person decides
  what waits on the person they act for, for those days;
- after the university's number of working days (Institution Settings, payroll: stuck_approval_days, default 5),
  HR may decide a waiting leave application and the Bursar a waiting purchase request (0: never).
"""

import frappe
from frappe.utils import cint, getdate, nowdate


def covers(user: str | None, approver: str | None, on=None) -> bool:
	"""user acts for approver on this day"""
	if not user or not approver or user == approver:
		return False
	on = getdate(on or nowdate())
	return bool(
		frappe.db.exists("Acting Appointment", {"acting": user, "acts_for": approver, "from_date": ("<=", on), "to_date": (">=", on)})
	)


def acted_for(user: str | None, on=None) -> list[str]:
	"""The people this user acts for on this day"""
	if not user:
		return []
	on = getdate(on or nowdate())
	return frappe.get_all("Acting Appointment", filters={"acting": user, "from_date": ("<=", on), "to_date": (">=", on)}, pluck="acts_for")


def waited_too_long(since) -> bool:
	"""Waiting more than the university's number of working days (0: never overridden)"""
	from educore.institution import rules
	from educore.staff import payroll

	days = cint(rules.number("stuck_approval_days"))
	if days <= 0 or not since:
		return False
	return len(payroll._working(getdate(since), getdate(nowdate()), payroll._holidays(getdate(since), getdate(nowdate())))) - 1 > days
