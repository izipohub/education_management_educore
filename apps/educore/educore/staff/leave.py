"""Staff leave, on HRMS's Leave Application and Leave Allocation.

- Leave types follow the Namibian Labour Act (2007): annual leave of 20 working days a year, sick leave of 30
  working days in each three-year cycle from the date of joining, compassionate leave of 5 working days a year,
  maternity leave of twelve weeks (84 calendar days), and unpaid leave. HR may raise the days, never below the Act
  (Staff Leave Settings).
- Annual and sick leave run in cycles from the date of joining (the Act's "annual leave cycle": 12 months from
  joining, then from the end of each cycle); compassionate leave by calendar year. Maternity leave is per
  confinement (Staff Leave Settings, default): the full leave for each confinement, taken within twelve months of
  its first day and free to cross 31 December, so splitting it never gives a second allocation; the university can
  choose the calendar year instead. Each staff member's allocation for a cycle is made when it is first needed.
- Annual leave not taken in its cycle is carried into the next, to be taken within four months of the cycle's end,
  or six if the staff member agrees in writing before the four months are up (s23(5)); it is never paid out
  while they are employed (s23(10)). A month before the deadline the staff member and their line manager are
  warned in writing; carried leave lapses at the deadline only if that warning went at least a month before
  it, otherwise the deadline moves to a month after the warning (the university's choice; the Act is silent).
- Working days: weekends and the university calendar's holidays are not counted (the staff holiday list, rebuilt
  whenever a holiday changes).
- The staff member's line manager (Employee "reports to") decides; with no manager, HR does. Nobody decides their
  own leave.
"""

import frappe
from frappe import _
from frappe.utils import add_days, add_months, add_years, cint, date_diff, flt, getdate, nowdate

ANNUAL, SICK, COMPASSIONATE, MATERNITY, UNPAID = "Annual Leave", "Sick Leave", "Compassionate Leave", "Maternity Leave", "Unpaid Leave"
#: leave type: (Labour Act minimum, setting, years in a cycle, counts every calendar day, unpaid, only for)
TYPES = {
	ANNUAL: (20, "annual_days", 1, 0, 0, None),
	SICK: (30, "sick_days", 3, 0, 0, None),
	COMPASSIONATE: (5, "compassionate_days", 1, 0, 0, None),
	MATERNITY: (84, "maternity_days", 1, 1, 0, "Female"),
	UNPAID: (0, None, 1, 0, 1, None),
}
HOLIDAY_LIST = "EduCore Staff"
HOLIDAYS_FROM = "2025-01-01"
HR_ROLES = ("HR Manager", "HR User")
#: cycles from the date of joining (others: the calendar year)
FROM_JOINING = (ANNUAL, SICK)
#: months after the cycle's end to take carried annual leave: by law, and with the staff member's written agreement
CARRY_MONTHS, CARRY_MONTHS_AGREED = 4, 6
#: the written warning comes this many days before carried leave lapses
WARN_DAYS = 30
OPEN, APPROVED, REJECTED, CANCELLED = "Open", "Approved", "Rejected", "Cancelled"
#: leave given per event (a confinement), not per year, unless the university chooses the calendar year (Staff Leave
#: Settings: the setting that turns it off, stored so that an unsaved setting means per event)
PER_EVENT = {MATERNITY: "maternity_by_calendar_year"}
EVENT_NOTE = "per confinement"


# --- setup ----------------------------------------------------------------------------------------------


def ensure_defaults():
	for name, (_minimum, _setting, _years, every_day, unpaid, _only) in TYPES.items():
		doc = frappe.get_doc("Leave Type", name) if frappe.db.exists("Leave Type", name) else frappe.new_doc("Leave Type")
		doc.leave_type_name = name
		doc.include_holiday = every_day
		doc.is_lwp = unpaid
		doc.is_carry_forward = 1 if name == ANNUAL else 0
		# EduCore sets each staff member's deadline itself (carry_until)
		doc.expire_carry_forwarded_leaves_after_days = 0
		doc.maximum_carry_forwarded_leaves = 0
		doc.save(ignore_permissions=True)
	# HRMS's own notices need templates the university has not set; EduCore emails staff itself (educore.staff.notify)
	frappe.db.set_single_value("HR Settings", "send_leave_notification", 0)
	frappe.db.set_single_value("HR Settings", "prevent_self_leave_approval", 1)
	_remove_self_permissions()
	sync_holidays()


def no_self_permission(doc, method=None):
	"""Employee validate: HRMS would limit the staff member to their own record in every DocType linking to
	Employee; EduCore scopes staff by campus and faculty itself (educore.access.scope), and the self-service
	endpoints find the staff member's own record by their login"""
	doc.create_user_permission = 0


def _remove_self_permissions():
	for p in frappe.db.sql(
		"""select up.name from `tabUser Permission` up join tabEmployee e on e.name = up.for_value and e.user_id = up.user
		where up.allow = 'Employee'""",
		pluck=True,
	):
		frappe.delete_doc("User Permission", p, ignore_permissions=True, force=True)


def validate_settings(doc):
	for name, (minimum, setting, *_rest) in TYPES.items():
		if setting and flt(doc.get(setting)) < minimum:
			frappe.throw(_("{0}: at least {1} days, the Labour Act's minimum").format(_(name), minimum))


def entitlement(leave_type: str) -> float:
	minimum, setting = TYPES[leave_type][:2]
	if not setting:
		return 0
	return max(flt(frappe.get_cached_doc("Staff Leave Settings").get(setting)), minimum)


def sync_holidays():
	"""The staff holiday list: every weekend, and the university calendar's holidays, to the end of three years ahead"""
	start, end = getdate(HOLIDAYS_FROM), getdate(f"{getdate().year + 3}-12-31")
	doc = frappe.get_doc("Holiday List", HOLIDAY_LIST) if frappe.db.exists("Holiday List", HOLIDAY_LIST) else frappe.new_doc("Holiday List")
	doc.holiday_list_name = HOLIDAY_LIST
	doc.from_date, doc.to_date = start, end
	doc.holidays = []
	days = {}
	for e in frappe.get_all(
		"Calendar Event",
		# the university's own holidays: one for a campus or a mode of study only is not every member of staff's
		filters={"category": "Holiday", "cancelled": 0, "starts_on": ("between", (start, end)), "campus": ("is", "not set"), "mode_of_study": ("is", "not set")},
		fields=["title", "starts_on", "ends_on"],
	):
		day = getdate(e.starts_on)
		while day <= getdate(e.ends_on or e.starts_on) and day <= end:
			days[day] = (e.title, 0)
			day = add_days(day, 1)
	from educore.institution import rules

	weekend = rules.weekend()
	day = start
	while day <= end:
		if day.weekday() in weekend and day not in days:
			days[day] = (_(rules.DAYS[day.weekday()]), 1)
		day = add_days(day, 1)
	for day in sorted(days):
		title, weekly = days[day]
		doc.append("holidays", {"holiday_date": day, "description": title, "weekly_off": weekly})
	doc.save(ignore_permissions=True)
	for company in frappe.get_all("Company", pluck="name"):
		if not frappe.db.exists("Holiday List Assignment", {"assigned_to": company, "holiday_list": HOLIDAY_LIST, "docstatus": 1}):
			assignment = frappe.get_doc(
				{
					"doctype": "Holiday List Assignment",
					"applicable_for": "Company",
					"assigned_to": company,
					"holiday_list": HOLIDAY_LIST,
					"from_date": start,
				}
			)
			assignment.flags.ignore_permissions = True
			assignment.submit()


# --- who ------------------------------------------------------------------------------------------------


def employee_of(user: str | None = None) -> str | None:
	return frappe.db.get_value("Employee", {"user_id": user or frappe.session.user, "status": "Active"})


def approver(employee: str) -> str | None:
	"""The line manager's login, if they have one and are still here; otherwise HR decides"""
	manager = frappe.db.get_value("Employee", employee, "reports_to")
	if not manager:
		return None
	user, status = frappe.db.get_value("Employee", manager, ["user_id", "status"])
	return user if user and status == "Active" else None


def hr_scope(user: str | None = None) -> list[str]:
	"""The staff an HR officer looks after: those of their campuses (HR branch), and the university-wide staff
	(no campus) only for HR without a campus limit"""
	from educore.access.scope import campuses

	user = user or frappe.session.user
	limited = frappe.get_all("User Permission", filters={"user": user, "allow": "Campus"}, pluck="for_value")
	if not limited:
		return frappe.get_all("Employee", pluck="name", limit=0)
	branches = [b for b in (frappe.db.get_value("Campus", c, "branch") for c in campuses()) if b]
	return frappe.get_all("Employee", filters={"branch": ("in", branches or [""])}, pluck="name", limit=0)


def is_hr(user: str | None = None) -> bool:
	return bool(set(frappe.get_roles(user)) & set(HR_ROLES))


def manages(user: str | None = None) -> bool:
	"""Has staff reporting to them, or acts today for someone who does (educore.staff.acting)"""
	from educore.staff import acting

	user = user or frappe.session.user
	for who in (user, *acting.acted_for(user)):
		employee = employee_of(who)
		if employee and frappe.db.exists("Employee", {"reports_to": employee, "status": "Active"}):
			return True
	return False


def can_decide(doc, user: str | None = None) -> bool:
	user = user or frappe.session.user
	if doc.status != OPEN or doc.docstatus != 0:
		return False
	if frappe.db.get_value("Employee", doc.employee, "user_id") == user:
		return False  # never one's own
	if doc.leave_approver:
		from educore.staff import acting

		# the manager, someone HR named to act for them, or HR once it has waited too long
		return (
			doc.leave_approver == user
			or acting.covers(user, doc.leave_approver)
			or (is_hr(user) and acting.waited_too_long(doc.creation))
		)
	return is_hr(user)


# --- allocations ----------------------------------------------------------------------------------------


def per_event(leave_type: str) -> bool:
	"""Given per event (a confinement), not per year: unless the university chose the calendar year"""
	setting = PER_EVENT.get(leave_type)
	if not setting:
		return False
	return not cint(frappe.db.get_single_value("Staff Leave Settings", setting))


def _event_allocation(employee: str, leave_type: str, on):
	"""The per-event allocation covering this day, if any"""
	return frappe.db.get_value(
		"Leave Allocation",
		{
			"employee": employee,
			"leave_type": leave_type,
			"docstatus": 1,
			"from_date": ("<=", getdate(on)),
			"to_date": (">=", getdate(on)),
			"description": ("like", f"%{EVENT_NOTE}%"),
		},
		["name", "from_date", "to_date"],
		as_dict=True,
	)


def cycle(employee: str, leave_type: str, on) -> tuple:
	on = getdate(on)
	years = TYPES[leave_type][2]
	if per_event(leave_type):
		event = _event_allocation(employee, leave_type, on)
		if event:
			return getdate(event.from_date), getdate(event.to_date)
		return on, add_days(add_years(on, 1), -1)  # a new event starts on its first day, for twelve months
	if leave_type not in FROM_JOINING:
		return getdate(f"{on.year}-01-01"), getdate(f"{on.year}-12-31")
	start = getdate(frappe.db.get_value("Employee", employee, "date_of_joining") or "2020-01-01")
	while add_years(start, years) <= on:
		start = add_years(start, years)
	while start > on:
		start = add_years(start, -years)
	return start, add_days(add_years(start, years), -1)


def applies_to(employee: str, leave_type: str) -> bool:
	only = TYPES[leave_type][5]
	return not only or frappe.db.get_value("Employee", employee, "gender") == only


def ensure_allocation(employee: str, leave_type: str, on) -> str | None:
	"""The submitted allocation of this type covering this day, made now if there is none"""
	if TYPES[leave_type][4] or not applies_to(employee, leave_type):
		return None
	start, end = cycle(employee, leave_type, on)
	if per_event(leave_type):
		event = _event_allocation(employee, leave_type, on)
		if event:
			return event.name
		_drop_unused_yearly(employee, leave_type, start, end)
	existing = frappe.db.get_value(
		"Leave Allocation",
		{"employee": employee, "leave_type": leave_type, "docstatus": 1, "from_date": ("<=", getdate(on)), "to_date": (">=", getdate(on))},
	)
	if existing:
		if leave_type == ANNUAL:
			carry_into(existing)  # the daily job may not have run since the cycle began
		return existing
	joined = frappe.db.get_value("Employee", employee, "date_of_joining")
	if joined and getdate(joined) > end:
		return None
	begin = max(start, getdate(joined)) if joined else start
	days = entitlement(leave_type)
	# an allocation made under earlier rules may still cover the start of this cycle: this one starts after it,
	# with the share of the cycle left
	earlier = frappe.db.get_value(
		"Leave Allocation",
		{"employee": employee, "leave_type": leave_type, "docstatus": 1, "to_date": (">=", begin), "from_date": ("<=", end)},
		"to_date",
		order_by="to_date desc",
	)
	if earlier:
		clipped = add_days(getdate(earlier), 1)
		if clipped > getdate(on):
			return None
		days = round(days * (date_diff(end, clipped) + 1) / (date_diff(end, start) + 1) * 2) / 2
		begin = clipped
	doc = frappe.get_doc(
		{
			"doctype": "Leave Allocation",
			"employee": employee,
			"leave_type": leave_type,
			"from_date": begin,
			"to_date": end,
			"new_leaves_allocated": days,
			"description": _("{0} under the university's leave rules").format(_(leave_type)) + (f", {EVENT_NOTE}" if per_event(leave_type) else ""),
		}
	)
	doc.flags.ignore_permissions = True
	doc.insert()
	doc.submit()
	if leave_type == ANNUAL:
		carry_into(doc.name)
	return doc.name


def _drop_unused_yearly(employee: str, leave_type: str, start, end):
	"""A calendar-year allocation made before the university chose per-event leave, overlapping a new event and
	never used, is cancelled so the event can have its own"""
	for name in frappe.get_all(
		"Leave Allocation",
		filters={
			"employee": employee,
			"leave_type": leave_type,
			"docstatus": 1,
			"to_date": (">=", start),
			"from_date": ("<=", end),
			"description": ("not like", f"%{EVENT_NOTE}%"),
		},
		pluck="name",
	):
		used = frappe.db.exists(
			"Leave Application", {"employee": employee, "leave_type": leave_type, "docstatus": ("<", 2), "status": ("!=", CANCELLED), "to_date": (">=", start), "from_date": ("<=", end)}
		)
		if not used:
			doc = frappe.get_doc("Leave Allocation", name)
			doc.flags.ignore_permissions = True
			doc.cancel()


def _previous(employee: str, leave_type: str, before):
	from hrms.hr.doctype.leave_allocation.leave_allocation import get_previous_allocation

	return get_previous_allocation(getdate(before), leave_type, employee)


# --- carried annual leave (Labour Act s23(5)) -------------------------------------------------------------


def _set_carry_deadline(allocation: str, until):
	"""The carried days' ledger entry runs to the deadline: HRMS lapses them the day after (its daily job)"""
	until = getdate(until)
	frappe.db.set_value("Leave Allocation", allocation, "educore_carry_until", until)
	for entry in frappe.get_all(
		"Leave Ledger Entry",
		filters={"transaction_type": "Leave Allocation", "transaction_name": allocation, "is_carry_forward": 1, "is_expired": 0, "docstatus": 1},
		pluck="name",
	):
		frappe.db.set_value("Leave Ledger Entry", entry, "to_date", until)


def carry_into(allocation: str):
	"""Bring the last cycle's unused annual leave into this cycle, once the last cycle has ended and nothing in it
	is still waiting for a decision (until then the last cycle's leave is still its own). Done once: the
	allocation is then marked as carrying forward (with 0 days if none were left)."""
	from hrms.hr.doctype.leave_allocation.leave_allocation import get_unused_leaves
	from hrms.hr.doctype.leave_ledger_entry.leave_ledger_entry import create_leave_ledger_entry, get_remaining_leaves

	doc = frappe.get_doc("Leave Allocation", allocation)
	if doc.carry_forward or doc.docstatus != 1 or doc.leave_type != ANNUAL:
		return
	previous = _previous(doc.employee, ANNUAL, doc.from_date)
	today = getdate(nowdate())
	if not previous or getdate(previous.to_date) >= today:
		return
	if frappe.db.exists(
		"Leave Application",
		{"employee": doc.employee, "leave_type": ANNUAL, "status": OPEN, "docstatus": 0, "from_date": ("<=", previous.to_date), "to_date": (">=", previous.from_date)},
	):
		return
	unused = max(flt(get_unused_leaves(doc.employee, ANNUAL, previous.from_date, previous.to_date)), 0)
	until = min(add_months(getdate(previous.to_date), CARRY_MONTHS), getdate(doc.to_date))
	if unused:
		create_leave_ledger_entry(doc, {"leaves": unused, "from_date": doc.from_date, "to_date": until, "is_carry_forward": 1})
		# the days have moved: the last cycle's allocation no longer holds them (as HRMS does on carrying forward)
		prev = frappe.get_doc("Leave Allocation", previous.name)
		remaining = flt(get_remaining_leaves(prev))
		if remaining > 0:
			create_leave_ledger_entry(
				prev,
				{"leaves": -remaining, "from_date": prev.to_date, "to_date": prev.to_date, "is_carry_forward": 0, "is_expired": 1},
			)
		frappe.db.set_value("Leave Allocation", prev.name, {"expired": 1, "carry_forwarded_leaves_count": unused})
	frappe.db.set_value(
		"Leave Allocation",
		doc.name,
		{
			"carry_forward": 1,
			"unused_leaves": unused,
			"total_leaves_allocated": flt(doc.new_leaves_allocated) + unused,
			"educore_carry_until": until if unused else None,
		},
	)
	if unused:
		# the deadline may already be near (an allocation made late): a month's warning all the same
		_warn(frappe.get_doc("Leave Allocation", doc.name))


def carried_left(allocation) -> float:
	"""Carried days not yet used: leave taken in the cycle uses the carried days first"""
	from hrms.hr.doctype.leave_application.leave_application import get_leaves_for_period

	if not flt(allocation.unused_leaves):
		return 0
	taken = -flt(get_leaves_for_period(allocation.employee, allocation.leave_type, allocation.from_date, allocation.educore_carry_until))
	return max(flt(allocation.unused_leaves) - taken, 0)


def carried(employee: str | None = None) -> list:
	"""Allocations with carried annual leave whose deadline has not passed"""
	filters = {"leave_type": ANNUAL, "docstatus": 1, "unused_leaves": (">", 0), "educore_carry_until": (">=", nowdate())}
	if employee:
		filters["employee"] = employee
	return frappe.get_all(
		"Leave Allocation",
		filters=filters,
		fields=["name", "employee", "employee_name", "leave_type", "from_date", "to_date", "unused_leaves", "educore_carry_until",
			"educore_carry_extended", "educore_carry_agreement", "educore_carry_warned_on"],
		order_by="educore_carry_until",
	)


def extend_carry(allocation: str, upload: tuple[bytes, str] | None):
	"""Six months instead of four, on the staff member's written agreement given before the four months are up"""
	from educore.academics.service_requests import _check_file
	from educore.staff.details import _file

	if not is_hr():
		frappe.throw(_("HR records the agreement to extend"), frappe.PermissionError)
	doc = frappe.get_doc("Leave Allocation", allocation)
	if doc.leave_type != ANNUAL or not flt(doc.unused_leaves) or doc.docstatus != 1:
		frappe.throw(_("No carried annual leave to extend"))
	if doc.educore_carry_extended:
		frappe.throw(_("Already extended to six months"))
	if frappe.db.get_value("Employee", doc.employee, "user_id") == frappe.session.user:
		frappe.throw(_("Another member of HR records your own extension"), frappe.PermissionError)
	previous_end = getdate(_previous(doc.employee, ANNUAL, doc.from_date).to_date)
	if getdate(nowdate()) > add_months(previous_end, CARRY_MONTHS):
		frappe.throw(_("The staff member must agree before the four months are up: {0}").format(frappe.utils.formatdate(add_months(previous_end, CARRY_MONTHS))))
	if not upload:
		frappe.throw(_("Attach the staff member's signed agreement"))
	_check_file(upload)
	doc.db_set({"educore_carry_extended": 1, "educore_carry_agreement": _file(upload, doc.name, "Leave Allocation")})
	until = max(getdate(doc.educore_carry_until), min(add_months(previous_end, CARRY_MONTHS_AGREED), getdate(doc.to_date)))
	_set_carry_deadline(doc.name, until)
	return frappe.get_doc("Leave Allocation", allocation)


def warn_carried_leave():
	"""Daily: carry each started cycle's leave in (educore.staff.leave.carry_into), then a written warning to the
	staff member and their line manager a month before carried leave lapses. Leave never lapses without a
	month's warning: a late warning moves the deadline to a month after it."""
	for name in frappe.get_all(
		"Leave Allocation",
		filters={"leave_type": ANNUAL, "docstatus": 1, "carry_forward": 0, "from_date": ("<=", nowdate())},
		pluck="name",
	):
		carry_into(name)
	for a in carried():
		_warn(a)


def _warn(a):
	from educore.staff import notify

	today = getdate(nowdate())
	if a.educore_carry_warned_on or getdate(a.educore_carry_until) > add_days(today, WARN_DAYS):
		return
	left = carried_left(a)
	if not left:
		return
	until = getdate(a.educore_carry_until)
	if until < add_days(today, WARN_DAYS):
		until = min(add_days(today, WARN_DAYS), getdate(a.to_date))
		_set_carry_deadline(a.name, until)
	frappe.db.set_value("Leave Allocation", a.name, "educore_carry_warned_on", today)
	notify.carried_leave_warning(a.employee, left, until)


def ensure_allocations(employee: str, on=None):
	for leave_type in TYPES:
		if per_event(leave_type):
			continue  # made when leave for an event is applied for, never by looking at the balance
		ensure_allocation(employee, leave_type, on or nowdate())


def balances(employee: str, on=None) -> list[dict]:
	"""Each leave type the staff member has: allocated for the cycle (with any carried annual leave and when it
	must be taken by), taken or approved, waiting, left"""
	from hrms.hr.doctype.leave_application.leave_application import get_leave_balance_on, get_leaves_pending_approval_for_period

	on = getdate(on or nowdate())
	ensure_allocations(employee, on)
	out = []
	for leave_type in TYPES:
		if not applies_to(employee, leave_type):
			continue
		start, end = cycle(employee, leave_type, on)
		if TYPES[leave_type][4]:
			taken = sum(
				flt(d)
				for d in frappe.get_all(
					"Leave Application",
					filters={"employee": employee, "leave_type": leave_type, "status": APPROVED, "docstatus": 1, "from_date": ("between", (start, end))},
					pluck="total_leave_days",
				)
			)
			out.append({"leave_type": leave_type, "unpaid": True, "from": str(start), "to": str(end), "allocated": None, "taken": taken, "pending": 0, "left": None, "carried": None, "carried_until": None})
			continue
		if per_event(leave_type) and not _event_allocation(employee, leave_type, on):
			# no event under way: the full leave for the next one
			days = entitlement(leave_type)
			out.append({"leave_type": leave_type, "unpaid": False, "from": None, "to": None, "allocated": days, "taken": 0, "pending": 0, "left": days, "carried": None, "carried_until": None, "per_event": True})
			continue
		allocation = frappe.db.get_value(
			"Leave Allocation",
			{"employee": employee, "leave_type": leave_type, "docstatus": 1, "from_date": ("<=", on), "to_date": (">=", on)},
			["name", "employee", "leave_type", "from_date", "to_date", "total_leaves_allocated", "unused_leaves", "educore_carry_until"],
			as_dict=True,
		)
		allocated = flt(allocation.total_leaves_allocated) if allocation else 0
		carry = carry_until = None
		if allocation and flt(allocation.unused_leaves):
			if allocation.educore_carry_until and getdate(allocation.educore_carry_until) >= on:
				carry, carry_until = carried_left(allocation), str(allocation.educore_carry_until)
			else:
				# the carried days have lapsed: no longer part of what the cycle gives
				allocated = flt(allocated - flt(allocation.unused_leaves))
		left = flt(get_leave_balance_on(employee, leave_type, on, consider_all_leaves_in_the_allocation_period=True))
		pending = flt(get_leaves_pending_approval_for_period(employee, leave_type, start, end))
		out.append({
			"leave_type": leave_type, "unpaid": False, "from": str(start), "to": str(end),
			"allocated": allocated, "taken": flt(allocated - left), "pending": pending, "left": flt(left - pending),
			"carried": carry, "carried_until": carry_until,
		})
	return out


# --- applications ---------------------------------------------------------------------------------------


def apply(employee: str, leave_type: str, from_date, to_date, reason: str, half_day: bool = False):
	if leave_type not in TYPES or not applies_to(employee, leave_type):
		frappe.throw(_("Choose one of your leave types"))
	from_date, to_date = getdate(from_date), getdate(to_date)
	if to_date < from_date:
		frappe.throw(_("The last day is before the first"))
	if half_day and from_date != to_date:
		frappe.throw(_("A half day is a single day"))
	if not TYPES[leave_type][4]:
		if per_event(leave_type):
			if to_date > cycle(employee, leave_type, from_date)[1]:
				frappe.throw(_("{0} is taken within twelve months of its first day").format(_(leave_type)))
		elif cycle(employee, leave_type, from_date) != cycle(employee, leave_type, to_date):
			frappe.throw(_("The leave runs into the next leave year: apply for each year separately"))
		ensure_allocation(employee, leave_type, from_date)
	doc = frappe.get_doc(
		{
			"doctype": "Leave Application",
			"employee": employee,
			"leave_type": leave_type,
			"from_date": from_date,
			"to_date": to_date,
			"half_day": 1 if half_day else 0,
			"half_day_date": from_date if half_day else None,
			"description": (reason or "").strip(),
			"leave_approver": approver(employee),
			"status": OPEN,
			"posting_date": nowdate(),
			"follow_via_email": 0,
		}
	)
	doc.flags.ignore_permissions = True
	doc.insert()
	from educore.staff import notify

	notify.leave_applied(doc)
	return doc


def decide(name: str, approve: bool, note: str | None = None):
	doc = frappe.get_doc("Leave Application", name)
	if not can_decide(doc):
		frappe.throw(_("This application is not yours to decide"), frappe.PermissionError)
	note = (note or "").strip()
	if not approve and not note:
		frappe.throw(_("Say why the leave is not approved"))
	doc.status = APPROVED if approve else REJECTED
	doc.educore_decision_note = note or None
	doc.flags.ignore_permissions = True
	doc.submit()
	from educore.staff import notify

	notify.leave_decided(doc)
	return doc


def withdraw(name: str, employee: str):
	"""The staff member takes back an application not yet decided, or approved leave not yet begun"""
	doc = frappe.get_doc("Leave Application", name)
	if doc.employee != employee:
		frappe.throw(_("Not your application"), frappe.PermissionError)
	doc.flags.ignore_permissions = True
	if doc.docstatus == 0 and doc.status == OPEN:
		doc.status = CANCELLED
		doc.save()
	elif doc.docstatus == 1 and doc.status == APPROVED and getdate(doc.from_date) > getdate():
		doc.cancel()
	else:
		frappe.throw(_("Only leave not yet decided, or approved leave not yet begun, can be withdrawn"))
	return doc


def days(employee: str, leave_type: str, from_date, to_date, half_day: bool = False) -> float:
	from hrms.hr.doctype.leave_application.leave_application import get_number_of_leave_days

	return flt(get_number_of_leave_days(employee, leave_type, getdate(from_date), getdate(to_date), cint(half_day), getdate(from_date) if half_day else None))
