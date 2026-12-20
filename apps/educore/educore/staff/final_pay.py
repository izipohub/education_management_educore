"""A leaver's final pay: the annual leave they are owed, paid with their last payroll.

When someone leaves, the payroll pays the last month up to the relieving date. Unused annual leave is paid out on
leaving (most countries' labour law, Namibia's included), so the payroll that holds a leaver's last day adds a
Payroll Adjustment "Leave paid on leaving": the annual leave balance at the relieving date times a daily rate. HR
confirms the days before that payroll can go for approval, because a balance can be wrong (leave taken and not
recorded, or days agreed in the exit).

Each university's rules (Institution Settings, Payroll corrections):
- pay_leave_on_leaving: pay it at all (default on)
- leave_payout_pro_rata: only the share of this cycle's leave earned by the relieving date, plus carried leave
  (default on); off pays the whole cycle's balance
- leave_payout_day_rate: the basic salary divided by the working days in the month (default), or by 21.67, 26 or 30
- leave_payout_cap_days: at most this many days (0: no cap)
- leave_payout_needs_hr: HR confirms the days before the payroll goes for approval (default on)
Notice pay, severance and gratuity depend on the country and the contract: they are added by hand (kind Final pay).
"""

import frappe
from frappe import _
from frappe.utils import cint, date_diff, flt, get_first_day, get_last_day, getdate, now_datetime

from educore.institution import rules
from educore.staff import leave

KIND, SOURCE = "Leave paid on leaving", "Leave payout"
PAY, PRO_RATA, DAY_RATE, CAP, NEEDS_HR = (
	"pay_leave_on_leaving",
	"leave_payout_pro_rata",
	"leave_payout_day_rate",
	"leave_payout_cap_days",
	"leave_payout_needs_hr",
)
DIVISORS = {"21.67 days a month": 21.67, "26 days a month": 26, "30 days a month": 30}


def leave_owed(employee: str, on) -> float:
	"""Annual leave days owed at the relieving date: what is left, less the part of this cycle not yet earned"""
	on = getdate(on)
	row = next((r for r in leave.balances(employee, on) if r["leave_type"] == leave.ANNUAL), None)
	if not row:
		return 0.0
	owed = flt(row["left"])
	if rules.on(PRO_RATA):
		allocation = frappe.db.get_value(
			"Leave Allocation",
			{"employee": employee, "leave_type": leave.ANNUAL, "docstatus": 1, "from_date": ("<=", on), "to_date": (">=", on)},
			["from_date", "to_date", "new_leaves_allocated"],
			as_dict=True,
		)
		if allocation:
			cycle_days = date_diff(allocation.to_date, allocation.from_date) + 1
			served = date_diff(on, allocation.from_date) + 1
			unearned = flt(allocation.new_leaves_allocated) * (1 - served / cycle_days) if cycle_days > 0 else 0
			owed -= unearned
	cap = cint(rules.number(CAP))
	owed = max(owed, 0)
	if cap > 0:
		owed = min(owed, cap)
	return round(owed * 2) / 2  # to the half day, as leave is taken


def day_rate(employee: str, on) -> float:
	"""The basic salary for a day: divided by the month's working days, or by the university's fixed number"""
	from educore.staff import payroll

	salary = payroll.salary_of(employee, on)
	if not salary:
		return 0.0
	divisor = DIVISORS.get(rules.text(DAY_RATE))
	if not divisor:
		start, end = get_first_day(on), get_last_day(on)
		divisor = len(payroll._working(start, end, payroll._holidays(start, end))) or 21.67
	return flt(flt(salary.basic) / divisor, 2)


def existing(employee: str) -> str | None:
	return frappe.db.get_value("Payroll Adjustment", {"employee": employee, "kind": KIND, "status": ("!=", "Cancelled")})


def ensure_payouts(staff: list, period):
	"""For each leaver whose last day falls in this payroll's month, the leave owed as an adjustment (once)"""
	if not rules.on(PAY):
		return
	start, end = get_first_day(period), get_last_day(period)
	for e in staff:
		relieved = e.get("relieving_date")
		if not relieved or not (start <= getdate(relieved) <= end) or existing(e["name"]):
			continue
		_add(e["name"], getdate(relieved))


def _add(employee: str, relieved) -> str | None:
	days = leave_owed(employee, relieved)
	rate = day_rate(employee, relieved)
	if days <= 0 or rate <= 0:
		return None
	doc = frappe.get_doc(
		{
			"doctype": "Payroll Adjustment",
			"employee": employee,
			"kind": KIND,
			"amount": flt(days * rate, 2),
			"basic_amount": 0,
			"for_period": get_first_day(relieved),
			"reason": _reason(days, rate),
			"source": SOURCE,
			"leave_days": days,
			"daily_rate": rate,
			"added_by": "Administrator",
			"added_on": now_datetime(),
		}
	)
	doc.flags.ignore_permissions = True
	return doc.insert().name


def _reason(days: float, rate: float) -> str:
	return _("Annual leave paid on leaving: {0} days at {1} a day").format(f"{flt(days):g}", frappe.format(rate, "Currency"))


def can_confirm(doc, user: str | None = None) -> bool:
	user = user or frappe.session.user
	return (
		doc.kind == KIND
		and doc.status in ("Pending", "In payroll")
		and "HR Manager" in frappe.get_roles(user)
		and frappe.db.get_value("Employee", doc.employee, "user_id") != user
	)


def confirm(name: str, days=None):
	"""HR confirms (or corrects) the leave days owed; a draft payroll holding it is worked out again"""
	from educore.staff import payroll

	doc = frappe.get_doc("Payroll Adjustment", name)
	if not can_confirm(doc):
		frappe.throw(_("HR confirms a leaver's leave days, never their own"), frappe.PermissionError)
	draft = doc.payroll_run if doc.status == "In payroll" else None
	if draft and frappe.db.get_value("Payroll Run", draft, "status") not in (payroll.DRAFT, payroll.RETURNED):
		frappe.throw(_("This adjustment is in a payroll waiting for approval: ask the approver to return it first"))
	if days is not None:
		days = flt(days)
		if days < 0:
			frappe.throw(_("Enter the days owed: 0 or more"))
		doc.leave_days = days
		doc.amount = flt(days * flt(doc.daily_rate), 2)
		doc.reason = _reason(days, flt(doc.daily_rate))
	doc.confirmed_by, doc.confirmed_on = frappe.session.user, now_datetime()
	doc.flags.ignore_permissions = True
	if not flt(doc.amount):
		doc.status, doc.payroll_run = "Cancelled", None  # nothing owed after all
	doc.save()
	if draft:
		payroll.prepare(frappe.db.get_value("Payroll Run", draft, "period"), draft)
	return doc


def unconfirmed(run: str) -> list[str]:
	"""Leave payouts in this payroll HR has not confirmed (the payroll cannot go for approval while there are any)"""
	if not rules.on(NEEDS_HR):
		return []
	return frappe.get_all(
		"Payroll Adjustment",
		filters={"payroll_run": run, "kind": KIND, "status": "In payroll", "confirmed_by": ("is", "not set")},
		pluck="employee_name",
	)
