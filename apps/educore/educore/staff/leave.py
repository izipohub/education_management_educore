"""Staff leave, on HRMS's Leave Application and Leave Allocation.

- Leave types follow the Namibian Labour Act (2007): annual leave of 20 working days a year, sick leave of 30
  working days in each three-year cycle from the date of joining, compassionate leave of 5 working days a year,
  maternity leave of twelve weeks (84 calendar days), and unpaid leave. HR may raise the days, never below the Act
  (Staff Leave Settings).
- Each staff member's allocation for the year (or the sick-leave cycle) is made when it is first needed.
- Working days: weekends and the university calendar's holidays are not counted (the staff holiday list, rebuilt
  whenever a holiday changes).
- The staff member's line manager (Employee "reports to") decides; with no manager, HR does. Nobody decides their
  own leave.
"""

import frappe
from frappe import _
from frappe.utils import add_days, add_years, cint, flt, getdate, nowdate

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
HR_ROLES = ("HR Manager", "HR User", "System Manager")
OPEN, APPROVED, REJECTED, CANCELLED = "Open", "Approved", "Rejected", "Cancelled"


# --- setup ----------------------------------------------------------------------------------------------


def ensure_defaults():
	for name, (_minimum, _setting, _years, every_day, unpaid, _only) in TYPES.items():
		doc = frappe.get_doc("Leave Type", name) if frappe.db.exists("Leave Type", name) else frappe.new_doc("Leave Type")
		doc.leave_type_name = name
		doc.include_holiday = every_day
		doc.is_lwp = unpaid
		doc.is_carry_forward = 0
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
		filters={"category": "Holiday", "cancelled": 0, "starts_on": ("between", (start, end))},
		fields=["title", "starts_on", "ends_on"],
	):
		day = getdate(e.starts_on)
		while day <= getdate(e.ends_on or e.starts_on) and day <= end:
			days[day] = (e.title, 0)
			day = add_days(day, 1)
	day = start
	while day <= end:
		if day.weekday() >= 5 and day not in days:
			days[day] = (_("Saturday") if day.weekday() == 5 else _("Sunday"), 1)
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
	employee = employee_of(user)
	return bool(employee and frappe.db.exists("Employee", {"reports_to": employee, "status": "Active"}))


def can_decide(doc, user: str | None = None) -> bool:
	user = user or frappe.session.user
	if doc.status != OPEN or doc.docstatus != 0:
		return False
	if frappe.db.get_value("Employee", doc.employee, "user_id") == user:
		return False  # never one's own
	if doc.leave_approver:
		return doc.leave_approver == user
	return is_hr(user)


# --- allocations ----------------------------------------------------------------------------------------


def cycle(employee: str, leave_type: str, on) -> tuple:
	on = getdate(on)
	years = TYPES[leave_type][2]
	if years == 1:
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
	existing = frappe.db.get_value(
		"Leave Allocation",
		{"employee": employee, "leave_type": leave_type, "docstatus": 1, "from_date": ("<=", getdate(on)), "to_date": (">=", getdate(on))},
	)
	if existing:
		return existing
	joined = frappe.db.get_value("Employee", employee, "date_of_joining")
	if joined and getdate(joined) > end:
		return None
	doc = frappe.get_doc(
		{
			"doctype": "Leave Allocation",
			"employee": employee,
			"leave_type": leave_type,
			"from_date": max(start, getdate(joined)) if joined else start,
			"to_date": end,
			"new_leaves_allocated": entitlement(leave_type),
			"description": _("{0} under the university's leave rules").format(_(leave_type)),
		}
	)
	doc.flags.ignore_permissions = True
	doc.insert()
	doc.submit()
	return doc.name


def ensure_allocations(employee: str, on=None):
	for leave_type in TYPES:
		ensure_allocation(employee, leave_type, on or nowdate())


def balances(employee: str, on=None) -> list[dict]:
	"""Each leave type the staff member has: allocated for the cycle, taken or approved, waiting, left"""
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
			out.append({"leave_type": leave_type, "unpaid": True, "from": str(start), "to": str(end), "allocated": None, "taken": taken, "pending": 0, "left": None})
			continue
		allocated = flt(frappe.db.get_value(
			"Leave Allocation",
			{"employee": employee, "leave_type": leave_type, "docstatus": 1, "from_date": ("<=", on), "to_date": (">=", on)},
			"total_leaves_allocated",
		))
		left = flt(get_leave_balance_on(employee, leave_type, on, consider_all_leaves_in_the_allocation_period=True))
		pending = flt(get_leaves_pending_approval_for_period(employee, leave_type, start, end))
		out.append({
			"leave_type": leave_type, "unpaid": False, "from": str(start), "to": str(end),
			"allocated": allocated, "taken": flt(allocated - left), "pending": pending, "left": flt(left - pending),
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
		if cycle(employee, leave_type, from_date) != cycle(employee, leave_type, to_date):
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
