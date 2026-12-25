"""Namibian payroll: a month's pay for every member of staff, prepared by the Payroll Officer and approved by the
holder of the "Payroll" approval (the Bursar by default; educore.access.approvals), never by the person who
prepared it. Once approved, the payslips are released to My HR and Finance downloads the bank payment list.

The month's pay, per staff member (their Staff Salary in force at the end of the month):
- Pay is for the working days worked: a month's salary is reduced for unpaid leave, and for joining or leaving
  during the month, in proportion to the month's working days (weekends and university holidays not counted).
- Pension fund: the employee's and the employer's percentages of basic salary (Staff Payroll Settings).
- Social Security (Social Security Act 1994): a percentage of basic salary up to the ceiling in force that
  month, deducted from the employee and paid again by the employer.
- PAYE (Income Tax Act 1981): the month's taxable income (gross pay less the employee's pension contribution,
  up to the yearly limit) is annualised, taxed on the brackets, and a twelfth deducted.

Corrections (Institution Settings > Payroll corrections, on by default): a month once approved is never changed,
but when a salary is backdated into it, or unpaid leave in it is decided or withdrawn afterwards, the month is
recalculated and the difference becomes a Payroll Adjustment paid or deducted in the next payroll. The Payroll
Officer can add adjustments of their own (final pay, a correction), and once a month's regular payroll is approved
they can prepare an extra (off-cycle) payroll for chosen staff; it is approved like any other. Adjustments are
taxed as a once-off payment: at the rate of the staff member's income for that month, not annualised.

The brackets, rates and ceilings are shipped as published for the 2026/27 tax year and change with each budget:
Finance (Bursar or Finance Officer) confirms them, and no payroll can be submitted for approval until they have.
A change to them by anyone else needs Finance's confirmation again.
"""

import json

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, get_first_day, get_last_day, getdate, now_datetime

from educore.access import approvals
from educore.staff import leave
from educore.institution import money

DRAFT, SUBMITTED, APPROVED, RETURNED = "Draft", "Submitted", "Approved", "Returned"
REGULAR, OFF_CYCLE = "Regular", "Off-cycle"
#: a Payroll Adjustment: waiting for the next payroll, in a payroll not yet approved, paid, or cancelled
PENDING, IN_PAYROLL, PAID, CANCELLED = "Pending", "In payroll", "Paid", "Cancelled"
RECALCULATION = "Recalculation"
APPROVAL = "payroll"
#: a salary change someone asks for is made once another holder of this approval approves it (Institution Settings)
SALARY_APPROVAL = "salary_change"
CHANGE_PENDING, CHANGE_APPROVED, CHANGE_DECLINED, CHANGE_WITHDRAWN = "Pending", "Approved", "Declined", "Withdrawn"
PREPARE_ROLES = ("Payroll Officer", "HR Manager")
CONFIRM_ROLES = ("Bursar", "Finance Officer")
SETTINGS = "Staff Payroll Settings"

#: PAYE for the 2026/27 tax year (unchanged since 2024/25): annual taxable income over, rate on the excess
BRACKETS = [(0, 0), (100_000, 18), (150_000, 25), (350_000, 28), (550_000, 30), (850_000, 32), (1_550_000, 37)]
#: Social Security Commission ceilings on monthly basic wage (gazetted steps)
CEILINGS = [("2025-03-01", 11_000), ("2026-09-01", 12_500), ("2027-03-01", 14_000), ("2028-03-01", 15_000), ("2029-03-01", 16_000)]
STATUTORY = ("tax_year", "ssc_rate", "pension_employee_rate", "pension_employer_rate", "pension_tax_cap")
ALLOWANCES = ("housing_allowance", "transport_allowance", "other_allowance")


# --- settings ---------------------------------------------------------------------------------------------


def ensure_defaults():
	s = frappe.get_single(SETTINGS)
	if s.tax_brackets:
		return
	s.tax_year = "2026/27"
	s.ssc_rate = s.ssc_rate or 0.9
	s.pension_fund = s.pension_fund or "Government Institutions Pension Fund"
	s.pension_employee_rate = s.pension_employee_rate or 7
	s.pension_employer_rate = s.pension_employer_rate or 16
	s.pension_tax_cap = s.pension_tax_cap or 150_000
	for over, rate in BRACKETS:
		s.append("tax_brackets", {"over": over, "rate": rate})
	for from_date, ceiling in CEILINGS:
		s.append("ssc_ceilings", {"from_date": from_date, "ceiling": ceiling})
	s.flags.ignore_permissions = True
	s.flags.shipped = True
	s.save()


def _signature(doc) -> str:
	return json.dumps(
		{
			**{f: str(flt(doc.get(f))) if f != "tax_year" else doc.get(f) for f in STATUTORY},
			"brackets": sorted((flt(b.over), flt(b.rate)) for b in doc.get("tax_brackets") or []),
			"ceilings": sorted((str(getdate(c.from_date)), flt(c.ceiling)) for c in doc.get("ssc_ceilings") or []),
		}
	)


def validate_settings(doc):
	overs = [flt(b.over) for b in doc.tax_brackets]
	if not overs or min(overs) != 0:
		frappe.throw(_("The PAYE brackets must start at 0"))
	if len(set(overs)) != len(overs):
		frappe.throw(_("Two PAYE brackets start at the same amount"))
	if any(not 0 <= flt(b.rate) <= 100 for b in doc.tax_brackets):
		frappe.throw(_("A PAYE rate must be between 0% and 100%"))
	doc.tax_brackets.sort(key=lambda b: flt(b.over))
	for i, b in enumerate(doc.tax_brackets, 1):
		b.idx = i
	if not doc.ssc_ceilings:
		frappe.throw(_("Enter the Social Security ceiling"))
	doc.ssc_ceilings.sort(key=lambda c: getdate(c.from_date))
	for i, c in enumerate(doc.ssc_ceilings, 1):
		c.idx = i
	for field in ("ssc_rate", "pension_employee_rate", "pension_employer_rate"):
		if not 0 <= flt(doc.get(field)) <= 100:
			frappe.throw(_("A rate must be between 0% and 100%"))
	before = doc.get_doc_before_save()
	if doc.flags.shipped:
		doc.confirmed_by = doc.confirmed_on = None
	elif before is None or _signature(before) != _signature(doc):
		# Finance's own change is its confirmation; anyone else's needs Finance to confirm it
		if set(frappe.get_roles()) & set(CONFIRM_ROLES):
			doc.confirmed_by, doc.confirmed_on = frappe.session.user, now_datetime()
		else:
			doc.confirmed_by = doc.confirmed_on = None


def confirm_settings():
	if not set(frappe.get_roles()) & set(CONFIRM_ROLES):
		frappe.throw(_("Only Finance (the Bursar or a Finance Officer) confirms the tax tables"), frappe.PermissionError)
	frappe.db.set_single_value(SETTINGS, {"confirmed_by": frappe.session.user, "confirmed_on": now_datetime()})
	frappe.clear_document_cache(SETTINGS, SETTINGS)


def confirmed() -> bool:
	return bool(frappe.db.get_single_value(SETTINGS, "confirmed_by"))


# --- the law ----------------------------------------------------------------------------------------------


def annual_tax(taxable: float, settings=None) -> float:
	settings = settings or frappe.get_cached_doc(SETTINGS)
	brackets = sorted(((flt(b.over), flt(b.rate)) for b in settings.tax_brackets), reverse=True)
	tax, top = 0.0, flt(taxable)
	for over, rate in brackets:
		if top > over:
			tax += (top - over) * rate / 100
			top = over
	return tax


def ssc_ceiling(on, settings=None) -> float:
	settings = settings or frappe.get_cached_doc(SETTINGS)
	on = getdate(on)
	ceiling = 0.0
	for c in sorted(settings.ssc_ceilings, key=lambda c: getdate(c.from_date)):
		if getdate(c.from_date) <= on:
			ceiling = flt(c.ceiling)
	return ceiling


# --- salaries -----------------------------------------------------------------------------------------------


def validate_salary(doc):
	if flt(doc.basic) <= 0:
		frappe.throw(_("Enter the basic salary"))
	if any(flt(doc.get(f)) < 0 for f in ALLOWANCES):
		frappe.throw(_("An allowance cannot be negative"))
	if frappe.db.exists("Staff Salary", {"employee": doc.employee, "from_date": doc.from_date, "name": ("!=", doc.name)}):
		frappe.throw(_("{0} already has a salary from {1}").format(doc.employee_name or doc.employee, doc.from_date))
	# a month waiting for approval cannot change under the approver; a paid month is corrected in the next payroll
	check_change(doc.employee, doc.from_date, None, doc.employee_name)
	# through Frappe's REST API or the Desk as much as through Payroll: never one's own salary, and (when the
	# institution asks for it) only a change someone else approved
	no_own_salary(doc.employee)
	if changes_need_approval() and not doc.flags.approved_change and not _setting_up():
		frappe.throw(_("A salary change is made once someone else approves it: ask for it on Payroll > Salaries"), frappe.PermissionError)


def _setting_up() -> bool:
	return frappe.session.user == "Administrator" or bool(frappe.flags.in_install or frappe.flags.in_migrate or frappe.flags.in_patch)


def changes_need_approval() -> bool:
	from educore.institution import rules

	return rules.on("salary_changes_need_approval")


def own_salary(employee: str, user: str | None = None) -> bool:
	user = user or frappe.session.user
	return user != "Administrator" and frappe.db.get_value("Employee", employee, "user_id") == user


def no_own_salary(employee: str):
	if own_salary(employee):
		frappe.throw(_("Nobody changes their own salary: another member of HR or the Payroll Officer asks for it"), frappe.PermissionError)


def on_salary_change(doc):
	"""A salary saved from a date in a month already paid: the arrears (or the overpayment) go to the next payroll"""
	recalculate(doc.employee, doc.from_date)


def _any_day() -> bool:
	from educore.institution import rules

	return rules.on("salary_changes_any_day")


def _salary_days(employee: str, days: list) -> dict:
	"""The salary in force on each of these days ({day: Staff Salary}), read once per salary"""
	rows = frappe.get_all("Staff Salary", filters={"employee": employee}, fields=["name", "from_date"], order_by="from_date asc")
	docs, out = {}, {}
	for day in days:
		current = None
		for r in rows:
			if getdate(r.from_date) <= day:
				current = r.name
		if current:
			docs.setdefault(current, frappe.get_doc("Staff Salary", current))
			out[day] = docs[current]
	return out


def salary_of(employee: str, on):
	name = frappe.db.get_value("Staff Salary", {"employee": employee, "from_date": ("<=", getdate(on))}, "name", order_by="from_date desc")
	return frappe.get_doc("Staff Salary", name) if name else None


SALARY_FIELDS = ("basic", *ALLOWANCES)


def _clean(values: dict) -> dict:
	out = {f: flt(values.get(f)) for f in SALARY_FIELDS}
	out["pension_member"] = 1 if values.get("pension_member", 1) in (1, "1", True) else 0
	out["note"] = (values.get("note") or "").strip() or None
	return out


def set_salary(employee: str, from_date, values: dict):
	"""A new salary from a date (the same date: corrected); earlier salaries stay, for the months they paid. Where the
	institution asks for a second person (the default), this asks for the change (a Salary Change) and the salary is
	made only once someone else holding the salary change approval approves it; returns the Salary Change, or the
	Staff Salary when it is made at once."""
	_require_prepare()
	no_own_salary(employee)
	values = _clean(values)
	if flt(values["basic"]) <= 0:
		frappe.throw(_("Enter the basic salary"))
	if any(values[f] < 0 for f in ALLOWANCES):
		frappe.throw(_("An allowance cannot be negative"))
	who = frappe.db.get_value("Employee", employee, "employee_name") or employee
	if getdate(from_date).day != 1 and not _any_day():
		frappe.throw(_("A salary change starts on the 1st of a month (Institution Settings, payroll)"))
	check_change(employee, from_date, None, who)
	if not changes_need_approval() or frappe.session.user == "Administrator":
		return _apply(employee, from_date, values)
	if frappe.db.exists("Salary Change", {"employee": employee, "status": CHANGE_PENDING}):
		frappe.throw(_("A change to {0}'s salary is already waiting for approval: withdraw it first").format(who))
	current = salary_of(employee, from_date)
	change = frappe.get_doc(
		{
			"doctype": "Salary Change",
			"employee": employee,
			"from_date": getdate(from_date),
			**values,
			"status": CHANGE_PENDING,
			"current_basic": flt(current.basic) if current else 0,
			"current_allowances": sum(flt(current.get(f)) for f in ALLOWANCES) if current else 0,
			"requested_by": frappe.session.user,
			"requested_on": now_datetime(),
		}
	)
	change.flags.ignore_permissions = True
	change.insert()
	from educore.staff import notify

	notify.salary_change_asked(change)
	return change


def _apply(employee: str, from_date, values: dict):
	existing = frappe.db.get_value("Staff Salary", {"employee": employee, "from_date": getdate(from_date)})
	doc = frappe.get_doc("Staff Salary", existing) if existing else frappe.new_doc("Staff Salary")
	doc.update({"employee": employee, "from_date": getdate(from_date)})
	for f in SALARY_FIELDS:
		doc.set(f, flt(values.get(f)))
	doc.pension_member = values.get("pension_member", 1)
	doc.note = values.get("note")
	doc.flags.ignore_permissions = True
	doc.flags.approved_change = True
	doc.save()
	return doc


def can_decide_change(doc, user: str | None = None) -> bool:
	user = user or frappe.session.user
	return (
		doc.status == CHANGE_PENDING
		and approvals.can(SALARY_APPROVAL, user)
		and (doc.requested_by != user or user == "Administrator")
		and not own_salary(doc.employee, user)
	)


def decide_change(name: str, approve: bool, note: str | None = None):
	"""Approve (the salary is made) or decline a salary change someone else asked for"""
	approvals.require(SALARY_APPROVAL)
	doc = frappe.get_doc("Salary Change", name)
	if doc.status != CHANGE_PENDING:
		frappe.throw(_("This salary change is not waiting for approval"))
	if doc.requested_by == frappe.session.user and frappe.session.user != "Administrator":
		frappe.throw(_("You asked for this salary change: someone else approves it"), frappe.PermissionError)
	no_own_salary(doc.employee)
	note = (note or "").strip() or None
	if not approve and not note:
		frappe.throw(_("Say why the salary change is declined"))
	if approve:
		salary = _apply(doc.employee, doc.from_date, {f: doc.get(f) for f in (*SALARY_FIELDS, "pension_member", "note")})
		doc.staff_salary = salary.name
	doc.status = CHANGE_APPROVED if approve else CHANGE_DECLINED
	doc.decided_by, doc.decided_on, doc.decision_note = frappe.session.user, now_datetime(), note
	doc.flags.ignore_permissions = True
	doc.save()
	from educore.staff import notify

	notify.salary_change_decided(doc)
	return doc


def withdraw_change(name: str):
	doc = frappe.get_doc("Salary Change", name)
	if doc.status != CHANGE_PENDING:
		frappe.throw(_("This salary change is not waiting for approval"))
	if doc.requested_by != frappe.session.user and frappe.session.user != "Administrator":
		frappe.throw(_("Only the person who asked for a salary change withdraws it"), frappe.PermissionError)
	doc.status = CHANGE_WITHDRAWN
	doc.flags.ignore_permissions = True
	doc.save()
	return doc


def _money(v) -> str:
	return money.fmt(v)


def changes_since(doc) -> list[dict]:
	"""For the approver of a month's payroll: what changed since the last approved month. New and leaving staff,
	salary changes, and staff whose net pay moved by more than the set percentage (Institution Settings)."""
	from educore.institution import rules

	if doc.get("run_type") == OFF_CYCLE:
		return []
	before_run = frappe.db.get_value(
		"Payroll Run", {"period": ("<", doc.period), "status": APPROVED, "run_type": REGULAR}, ["name", "period"], as_dict=True, order_by="period desc"
	)
	if not before_run:
		return []
	before = {l.employee: l for l in frappe.get_doc("Payroll Run", before_run.name).lines}
	now = {l.employee: l for l in doc.lines}
	percent = flt(rules.number("payroll_change_flag_percent"))
	then_end, now_end = get_last_day(before_run.period), get_last_day(doc.period)
	total = lambda s: flt(s.basic) + sum(flt(s.get(f)) for f in ALLOWANCES) if s else 0
	out = []
	for employee, line in now.items():
		row = {"employee": employee, "employee_name": line.employee_name, "net": flt(line.net), "net_before": None}
		was = before.get(employee)
		if not was:
			out.append({**row, "kind": "new", "detail": _("Not paid the month before")})
			continue
		row["net_before"] = flt(was.net)
		old, new = salary_of(employee, then_end), salary_of(employee, now_end)
		if old and new and old.name != new.name and total(old) != total(new):
			out.append(
				{**row, "kind": "salary", "detail": _("Salary changed from {0} to {1} a month, from {2}").format(
					_money(total(old)), _money(total(new)), getdate(new.from_date).strftime("%d %B %Y")
				)}
			)
		elif percent > 0 and flt(was.net) and abs(flt(line.net) - flt(was.net)) * 100 / abs(flt(was.net)) > percent:
			out.append({**row, "kind": "net", "detail": _("Net pay moved by {0}%").format(round((flt(line.net) - flt(was.net)) * 100 / abs(flt(was.net))))})
	for employee, was in before.items():
		if employee not in now:
			out.append({"employee": employee, "employee_name": was.employee_name, "net": None, "net_before": flt(was.net), "kind": "left", "detail": _("Paid the month before, not this month")})
	order = {"salary": 0, "new": 1, "left": 2, "net": 3}
	return sorted(out, key=lambda r: (order[r["kind"]], r["employee_name"] or ""))


# --- the month ----------------------------------------------------------------------------------------------


def _holidays(start, end) -> set:
	return set(
		frappe.get_all(
			"Holiday",
			filters={"parent": leave.HOLIDAY_LIST, "holiday_date": ("between", (start, end))},
			pluck="holiday_date",
		)
	)


def _working(start, end, holidays: set) -> list:
	from educore.institution import rules

	weekend = rules.weekend()  # the university's own (Institution Settings), Saturday and Sunday by default
	out, day = [], getdate(start)
	while day <= getdate(end):
		if day not in holidays and day.weekday() not in weekend:
			out.append(day)
		day = add_days(day, 1)
	return out


def _unpaid_days(employee: str, working: list) -> float:
	if not working:
		return 0
	days = 0.0
	for a in frappe.get_all(
		"Leave Application",
		filters={"employee": employee, "leave_type": leave.UNPAID, "docstatus": 1, "status": leave.APPROVED,
			"from_date": ("<=", working[-1]), "to_date": (">=", working[0])},
		fields=["from_date", "to_date", "half_day"],
	):
		inside = [d for d in working if getdate(a.from_date) <= d <= getdate(a.to_date)]
		days += 0.5 if a.half_day and len(inside) == 1 else len(inside)
	return days


def paid_statuses() -> tuple:
	"""Suspended staff are paid unless the university says otherwise (suspension on full pay pending a hearing)"""
	from educore.institution import rules

	return ("Active",) if rules.on("suspended_staff_unpaid") else ("Active", "Suspended")


def staff_for(period) -> list[dict]:
	start, end = get_first_day(period), get_last_day(period)
	return frappe.db.sql(
		"""select name, employee_name, designation, department, branch, bank_name, bank_ac_no, date_of_joining,
		relieving_date from tabEmployee where date_of_joining <= %(end)s
		and (status in %(paid)s or (relieving_date is not null and relieving_date >= %(start)s))
		order by employee_name""",
		{"start": start, "end": end, "paid": paid_statuses()},
		as_dict=True,
	)


def left_off(period) -> list[dict]:
	"""Staff on the books this month whom the payroll leaves out because of their status (Suspended or Inactive),
	so nobody drops off the payroll without anyone seeing it"""
	start, end = get_first_day(period), get_last_day(period)
	return frappe.db.sql(
		"""select name as employee, employee_name, designation, status from tabEmployee
		where date_of_joining <= %(end)s and status not in %(paid)s and status != 'Left'
		and (relieving_date is null or relieving_date >= %(start)s)
		order by employee_name""",
		{"start": start, "end": end, "paid": paid_statuses()},
		as_dict=True,
	)


def line_for(
	employee: dict,
	period,
	settings=None,
	holidays: set | None = None,
	claims: float = 0,
	adjustments: list | None = None,
	earnings: bool = True,
	paid_before: dict | None = None,
) -> dict | None:
	"""The month's pay for one staff member, with their approved claims (educore.staff.claims) and Payroll Adjustments;
	None without a salary in force, a claim or an adjustment to pay. A part-time member of staff without a salary is
	paid their claims alone. earnings=False pays only the claims and adjustments (an extra payroll for someone the
	month's payroll already paid), and paid_before is what earlier payrolls of the month paid them (taxable, paye,
	ssc_base), so tax and Social Security are worked out on the month as a whole."""
	settings = settings or frappe.get_cached_doc(SETTINGS)
	adjustments = list(adjustments or [])
	before = frappe._dict({"taxable": 0, "paye": 0, "ssc_base": 0, "irregular": 0, **(paid_before or {})})
	start, end = get_first_day(period), get_last_day(period)
	salary = salary_of(employee["name"], end) if earnings else None
	if not salary and flt(claims) <= 0 and not adjustments:
		return None
	salary = salary or frappe._dict(basic=0, pension_member=0)
	holidays = _holidays(start, end) if holidays is None else holidays
	month = _working(start, end, holidays)
	if earnings:
		served = [d for d in month if d >= getdate(employee["date_of_joining"]) and (not employee.get("relieving_date") or d <= getdate(employee["relieving_date"]))]
		unpaid = _unpaid_days(employee["name"], served)
		paid = max(len(served) - unpaid, 0)
	else:
		unpaid = paid = 0
	factor = paid / len(month) if month else 0
	r = lambda v: flt(v, 2)
	pension_member = salary.pension_member if earnings else (salary_of(employee["name"], end) or frappe._dict(pension_member=0)).pension_member

	# a salary that changed during the month: each paid for the working days it was in force (where the university
	# lets a change start on any day); otherwise the month's salary on its last day
	by_day = _salary_days(employee["name"], served) if earnings and month and _any_day() else {}
	mixed = len({s.name for s in by_day.values()}) > 1

	def month_part(field):
		if not mixed:
			return flt(salary.get(field)) * factor
		share = paid / len(served) if served else 0
		return sum(flt(s.get(field)) for s in by_day.values()) / len(month) * share

	def work_out(adjs):
		basic = r(month_part("basic"))
		allowances = {f: r(month_part(f)) for f in ALLOWANCES}
		adj_total, adj_basic = r(sum(flt(a.get("amount")) for a in adjs)), r(sum(flt(a.get("basic_amount")) for a in adjs))
		gross = r(basic + sum(allowances.values()) + r(claims) + adj_total)
		pension_base = max(basic + adj_basic, 0)
		pension = r(pension_base * flt(settings.pension_employee_rate) / 100) if pension_member else 0
		pension_employer = r(pension_base * flt(settings.pension_employer_rate) / 100) if pension_member else 0
		ceiling = ssc_ceiling(start, settings)
		ssc_base = max(min(flt(before.ssc_base) + basic + adj_basic, ceiling) - flt(before.ssc_base), 0)
		ssc = r(ssc_base * flt(settings.ssc_rate) / 100)
		taxable = r(gross - min(pension, flt(settings.pension_tax_cap) / 12))
		# the month's usual income is annualised; claims and adjustments are once-off payments, taxed at that
		# income's rate (the tax on usual income plus them, less the tax on usual income alone), so a month of
		# marking claims is not taxed as if it were paid every month
		irregular = flt(before.irregular) + r(claims) + adj_total
		usual = max(flt(before.taxable) + taxable - irregular, 0)
		month_tax = annual_tax(usual * 12, settings) / 12 + annual_tax(usual * 12 + irregular, settings) - annual_tax(usual * 12, settings)
		paye = r(max(month_tax - flt(before.paye), 0))
		deductions = r(pension + ssc + paye)
		return {
			"basic": basic,
			**allowances,
			"claims": r(claims),
			"adjustments": adj_total,
			"adjustments_note": "\n".join(f"{a.get('reason')}: {flt(a.get('amount'), 2)}" for a in adjs) or None,
			"gross": gross,
			"pension_employee": pension,
			"ssc_employee": ssc,
			"paye": paye,
			"total_deductions": deductions,
			"net": r(gross - deductions),
			"pension_employer": pension_employer,
			"ssc_employer": ssc,
			"taxable": taxable,
			"ssc_base": ssc_base,
			"_adjustments": [a.get("name") for a in adjs if a.get("name")],
		}

	pay = work_out(adjustments)
	if pay["net"] < 0:
		# a deduction larger than the month's pay waits for a later payroll rather than leaving a negative payslip
		pay = work_out([a for a in adjustments if flt(a.get("amount")) >= 0])
	return {
		"employee": employee["name"],
		"employee_name": employee["employee_name"],
		"designation": employee.get("designation"),
		"department": employee.get("department"),
		"branch": employee.get("branch"),
		"bank_name": employee.get("bank_name"),
		"bank_ac_no": employee.get("bank_ac_no"),
		"working_days": len(month),
		"paid_days": paid,
		"unpaid_leave_days": unpaid,
		**pay,
	}


def without_salary(period) -> list[dict]:
	end = get_last_day(period)
	return [{"employee": e.name, "employee_name": e.employee_name, "designation": e.designation} for e in staff_for(period) if not salary_of(e.name, end)]


# --- the run ------------------------------------------------------------------------------------------------


def _require_prepare():
	if not set(frappe.get_roles()) & set(PREPARE_ROLES):
		frappe.throw(_("Only the Payroll Officer prepares payroll"), frappe.PermissionError)


def can_prepare() -> bool:
	return bool(set(frappe.get_roles()) & set(PREPARE_ROLES))


def run_name(period, off_cycle: bool = False) -> str:
	"""PAY-2026-12 for the month's payroll; PAY-2026-12-X1, -X2 for its extra payrolls"""
	base = f"PAY-{str(get_first_day(period))[:7]}"
	if not off_cycle:
		return base
	taken = frappe.get_all("Payroll Run", filters={"name": ("like", f"{base}-X%")}, pluck="name")
	return f"{base}-X{max((cint(n.rsplit('-X', 1)[1]) for n in taken), default=0) + 1}"


def prepare(period, name: str | None = None):
	"""Calculate (or recalculate) the month's payroll, or one of its extra payrolls by name; only while it is a draft
	or returned"""
	_require_prepare()
	period = get_first_day(period)
	name = name or run_name(period)
	doc = frappe.get_doc("Payroll Run", name) if frappe.db.exists("Payroll Run", name) else frappe.new_doc("Payroll Run")
	if doc.status in (SUBMITTED, APPROVED):
		frappe.throw(_("The payroll for {0} is {1}: it can no longer be recalculated").format(period.strftime("%B %Y"), _(doc.status).lower()))
	if doc.run_type == OFF_CYCLE:
		return _fill(doc, getdate(doc.period), [l.employee for l in doc.lines] or _off_cycle_staff(doc), doc.note)
	doc.run_type = REGULAR
	return _fill(doc, period, None)


def prepare_off_cycle(period, employees: list[str], note: str):
	"""An extra payroll for chosen staff once the month's payroll is approved: a late joiner the month's payroll left
	out (paid the month), or arrears, final pay or a correction that cannot wait for next month (their adjustments)"""
	_require_prepare()
	from educore.institution import rules

	if not rules.on("payroll_off_cycle_runs"):
		frappe.throw(_("Extra payrolls are switched off (Institution Settings > Payroll corrections)"))
	period = get_first_day(period)
	if frappe.db.get_value("Payroll Run", run_name(period), "status") != APPROVED:
		frappe.throw(_("The payroll for {0} is not approved yet: add the staff to it instead").format(period.strftime("%B %Y")))
	employees = list(dict.fromkeys(e for e in (employees or []) if e))
	if not employees:
		frappe.throw(_("Choose who this extra payroll pays"))
	if not (note or "").strip():
		frappe.throw(_("Say why this extra payroll is needed"))
	doc = frappe.new_doc("Payroll Run")
	doc.period, doc.run_type, doc.note = period, OFF_CYCLE, note.strip()
	doc.flags.educore_staff = employees
	return _fill(doc, period, employees, note)


def _off_cycle_staff(doc) -> list[str]:
	return list(doc.flags.educore_staff or [])


def _employee_rows(names: list[str]) -> list[dict]:
	if not names:
		return []
	return frappe.get_all(
		"Employee",
		filters={"name": ("in", names)},
		fields=["name", "employee_name", "designation", "department", "branch", "bank_name", "bank_ac_no", "date_of_joining", "relieving_date"],
		order_by="employee_name",
	)


def paid_in_month(employee: str, period, exclude: str | None = None) -> frappe._dict:
	"""What the approved payrolls of a month paid a staff member: their month's earnings (basic and allowances, not
	claims or adjustments) and, for tax and Social Security, the taxable income, PAYE and Social Security base"""
	lines = frappe.db.sql(
		"""select l.* from `tabPayroll Run Line` l join `tabPayroll Run` r on r.name = l.parent and l.parenttype = 'Payroll Run'
		where r.status = %s and r.period = %s and l.employee = %s and r.name != %s""",
		(APPROVED, get_first_day(period), employee, exclude or ""),
		as_dict=True,
	)
	settings = frappe.get_cached_doc(SETTINGS)
	ceiling = ssc_ceiling(get_first_day(period), settings)
	total = lambda f: flt(sum(flt(l.get(f)) for l in lines), 2)
	basic = total("basic")
	return frappe._dict(
		lines=len(lines),
		basic=basic,
		earnings=flt(basic + sum(total(f) for f in ALLOWANCES), 2),
		taxable=total("taxable"),
		paye=total("paye"),
		ssc_base=min(basic, ceiling) if lines else 0,
		# claims and adjustments paid: once-off income, taxed apart from the usual pay
		irregular=flt(total("claims") + total("adjustments"), 2),
	)


def _pending(employees: list[str] | None, run: str) -> dict[str, list]:
	"""The adjustments waiting for a payroll, by staff member (those already in this draft payroll included)"""
	filters = [["status", "in", (PENDING, IN_PAYROLL)]]
	if employees is not None:
		filters.append(["employee", "in", employees or [""]])
	out: dict[str, list] = {}
	for a in frappe.get_all("Payroll Adjustment", filters=filters, fields=["name", "employee", "amount", "basic_amount", "reason", "status", "payroll_run"], order_by="creation"):
		if a.status == IN_PAYROLL and a.payroll_run != run:
			continue  # in another payroll waiting for approval
		out.setdefault(a.employee, []).append(a)
	return out


def _fill(doc, period, employees: list[str] | None, note: str | None = None):
	"""Work out the payroll's lines: the month's staff (employees None) or the chosen staff of an extra payroll"""
	from educore.staff import claims as staff_claims

	settings = frappe.get_cached_doc(SETTINGS)
	holidays = _holidays(period, get_last_day(period))
	doc.period = period
	if not doc.name:
		doc.name = run_name(period, doc.run_type == OFF_CYCLE)
	name = doc.name
	# adjustments this draft held go back to waiting, and are taken again below where they still fit
	frappe.db.sql("update `tabPayroll Adjustment` set status = %s, payroll_run = null where payroll_run = %s and status = %s", (PENDING, name, IN_PAYROLL))
	# a leaver whose last day falls in this month is owed their leave (educore.staff.final_pay)
	from educore.staff import final_pay

	final_pay.ensure_payouts(staff_for(period) if employees is None else _employee_rows(employees), period)
	pending = _pending(employees, name)
	claimed = staff_claims.for_payroll(period, name)
	if employees is None:
		staff = staff_for(period)
		listed = {e.name for e in staff}
		# a leaver owed arrears or an approved claim is paid them too
		staff += _employee_rows([e for e in {*pending, *claimed} if e not in listed])
	else:
		staff = _employee_rows(employees)
	doc.set("lines", [])
	taken: list[str] = []
	for e in staff:
		total, names = claimed.get(e.name, (0, []))
		before = paid_in_month(e.name, period, exclude=name) if employees is not None else None
		earnings = not (before and before.lines)
		line = line_for(e, period, settings, holidays, total, pending.get(e.name), earnings=earnings, paid_before=before)
		if line and line["gross"] > 0:
			taken += line.pop("_adjustments")
			line.pop("ssc_base", None)
			doc.append("lines", line)
			staff_claims.take(names, name)
	doc.staff_count = len(doc.lines)
	doc.total_gross = flt(sum(flt(l.gross) for l in doc.lines), 2)
	doc.total_paye = flt(sum(flt(l.paye) for l in doc.lines), 2)
	doc.total_ssc = flt(sum(flt(l.ssc_employee) + flt(l.ssc_employer) for l in doc.lines), 2)
	doc.total_pension = flt(sum(flt(l.pension_employee) + flt(l.pension_employer) for l in doc.lines), 2)
	doc.total_net = flt(sum(flt(l.net) for l in doc.lines), 2)
	doc.prepared_by, doc.prepared_on = frappe.session.user, now_datetime()
	doc.tax_signature = _signature(settings)  # submitting refuses if the tables change after this
	doc.flags.ignore_permissions = True
	if doc.run_type == OFF_CYCLE and not doc.lines:
		frappe.throw(_("Nobody chosen has anything to be paid: a late joiner's month, an adjustment or a claim"))
	doc.save()
	if taken:
		frappe.db.sql(
			"update `tabPayroll Adjustment` set status = %s, payroll_run = %s where name in %s",
			(IN_PAYROLL, doc.name, tuple(taken)),
		)
	return doc


# --- corrections --------------------------------------------------------------------------------------------


def corrects_paid_months() -> bool:
	from educore.institution import rules

	return rules.on("payroll_corrects_paid_months")


def _months(start, end=None) -> list:
	"""The first days of the months from start to end (end None: the months of every payroll since start)"""
	start = get_first_day(start)
	if end is None:
		last = frappe.db.sql("select max(period) from `tabPayroll Run`")[0][0]
		end = max(getdate(last), start) if last else start
	out, month = [], start
	while month <= getdate(end):
		out.append(month)
		month = get_first_day(add_days(get_last_day(month), 1))
	return out


def check_change(employee: str, start, end=None, who: str | None = None):
	"""Refuse a change to a staff member's pay for months whose payroll is waiting for approval, and (when paid months
	are not corrected) for months already paid"""
	who = who or frappe.db.get_value("Employee", employee, "employee_name") or employee
	months = _months(start, end)
	runs = frappe.db.sql(
		"""select r.name, r.period, r.status, r.run_type,
		exists(select 1 from `tabPayroll Run Line` l where l.parent = r.name and l.employee = %s) as has_line
		from `tabPayroll Run` r where r.period between %s and %s and r.status in (%s, %s) order by r.period""",
		(employee, months[0], months[-1], SUBMITTED, APPROVED),
		as_dict=True,
	)
	for r in runs:
		month = getdate(r.period).strftime("%B %Y")
		if r.status == SUBMITTED and (r.has_line or r.run_type == REGULAR):
			frappe.throw(_("The payroll for {0} is waiting for approval: ask the approver to return it before {1}'s pay for that month changes").format(month, who))
		if r.status == APPROVED and r.has_line and not corrects_paid_months():
			frappe.throw(_("{0} is already paid for {1}, and paid months are not corrected (Institution Settings > Payroll corrections)").format(who, month))


def recalculate(employee: str, since) -> list[str]:
	"""Work out again each month already paid since a date; where the pay due now differs from what was paid (a
	backdated salary, unpaid leave decided or withdrawn late) the difference becomes an adjustment for the next payroll.
	A month already corrected is corrected only by what is still owed."""
	if not corrects_paid_months():
		return []
	months = [m for m in _months(since) if frappe.db.exists("Payroll Run", {"period": m, "status": APPROVED, "run_type": REGULAR})]
	changed = []
	settings = frappe.get_cached_doc(SETTINGS)
	for month in months:
		paid = paid_in_month(employee, month)
		row = next((e for e in staff_for(month) if e.name == employee), None)
		if not row and not paid.lines:
			continue
		due = line_for(row, month, settings) if row else None
		due_total = flt((due or {}).get("basic")) + sum(flt((due or {}).get(f)) for f in ALLOWANCES)
		due_basic = flt((due or {}).get("basic"))
		before = frappe.get_all(
			"Payroll Adjustment",
			filters={"employee": employee, "for_period": month, "source": RECALCULATION, "status": ("!=", CANCELLED)},
			fields=["name", "status", "amount", "basic_amount"],
		)
		amount = flt(due_total - paid.earnings - sum(flt(a.amount) for a in before), 2)
		basic = flt(due_basic - paid.basic - sum(flt(a.basic_amount) for a in before), 2)
		if abs(amount) < 0.01 and abs(basic) < 0.01:
			continue
		waiting = next((a for a in before if a.status == PENDING), None)
		if waiting:
			doc = frappe.get_doc("Payroll Adjustment", waiting.name)
			doc.amount, doc.basic_amount = flt(doc.amount + amount, 2), flt(doc.basic_amount + basic, 2)
			if abs(doc.amount) < 0.01 and abs(doc.basic_amount) < 0.01:
				doc.status = CANCELLED  # the change was taken back before it was paid: nothing owed either way
		else:
			doc = frappe.new_doc("Payroll Adjustment")
			doc.update(
				{
					"employee": employee,
					"for_period": month,
					"kind": RECALCULATION,
					"source": RECALCULATION,
					"amount": amount,
					"basic_amount": basic,
					"added_by": frappe.session.user,
					"added_on": now_datetime(),
				}
			)
		doc.reason = _("{0} worked out again (salary or unpaid leave changed after it was paid)").format(month.strftime("%B %Y"))
		doc.flags.ignore_permissions = True
		doc.save()
		changed.append(doc.name)
	return changed


def _approved_unpaid(doc, method) -> bool:
	"""Unpaid leave that counts against pay: approved, or approved until this cancellation (HRMS marks it Cancelled
	before the cancel hooks run, so the status saved before is read)"""
	if doc.leave_type != leave.UNPAID:
		return False
	if method in ("before_cancel", "on_cancel"):
		before = doc.get_doc_before_save()
		was = before.status if before else frappe.db.get_value("Leave Application", doc.name, "status")
		return was != "Rejected"  # a submitted leave application is approved or rejected
	return doc.status == leave.APPROVED


def check_leave(doc, method=None):
	"""Before unpaid leave is approved or taken back: not in a month waiting for payroll approval"""
	if _approved_unpaid(doc, method):
		check_change(doc.employee, doc.from_date, doc.to_date, doc.employee_name)


def leave_changed(doc, method=None):
	"""Unpaid leave approved or taken back after its month was paid: the month is corrected in the next payroll"""
	if _approved_unpaid(doc, method):
		recalculate(doc.employee, doc.from_date)


def add_adjustment(employee: str, amount, reason: str, kind: str = "Correction", basic_amount=0, for_period=None):
	"""The Payroll Officer's own adjustment for the next payroll; the payroll approver sees it on the line"""
	_require_prepare()
	if kind not in ("Arrears", "Final pay", "Correction", "Other"):  # leave paid on leaving: educore.staff.final_pay
		frappe.throw(_("Choose arrears, final pay, a correction or other"))
	if not flt(amount):
		frappe.throw(_("Enter the amount: negative to deduct"))
	if not (reason or "").strip():
		frappe.throw(_("Say why: the staff member sees it on their payslip"))
	if abs(flt(basic_amount)) > abs(flt(amount)) or (flt(basic_amount) and (flt(basic_amount) > 0) != (flt(amount) > 0)):
		frappe.throw(_("The basic salary part cannot be more than the amount"))
	if frappe.db.get_value("Employee", employee, "user_id") == frappe.session.user:
		frappe.throw(_("Another Payroll Officer adds adjustments to your own pay"), frappe.PermissionError)
	doc = frappe.get_doc(
		{
			"doctype": "Payroll Adjustment",
			"employee": employee,
			"kind": kind,
			"amount": flt(amount, 2),
			"basic_amount": flt(basic_amount, 2),
			"for_period": get_first_day(for_period) if for_period else None,
			"reason": reason.strip(),
			"source": "Payroll Officer",
			"added_by": frappe.session.user,
			"added_on": now_datetime(),
		}
	)
	doc.flags.ignore_permissions = True
	return doc.insert()


def cancel_adjustment(name: str):
	"""An adjustment not yet in a payroll waiting for approval, or paid"""
	_require_prepare()
	doc = frappe.get_doc("Payroll Adjustment", name)
	draft = doc.payroll_run if doc.status == IN_PAYROLL else None
	if draft and frappe.db.get_value("Payroll Run", draft, "status") not in (DRAFT, RETURNED):
		frappe.throw(_("This adjustment is in a payroll waiting for approval: ask the approver to return it first"))
	if doc.status not in (PENDING, IN_PAYROLL):
		frappe.throw(_("This adjustment is {0}: it can no longer be cancelled").format(_(doc.status).lower()))
	doc.status, doc.payroll_run, doc.cancelled_by = CANCELLED, None, frappe.session.user
	doc.flags.ignore_permissions = True
	doc.save()
	if draft:  # the draft payroll held it: worked out again without it
		prepare(frappe.db.get_value("Payroll Run", draft, "period"), draft)
	return doc


def submit(name: str):
	_require_prepare()
	doc = frappe.get_doc("Payroll Run", name)
	if doc.status not in (DRAFT, RETURNED):
		frappe.throw(_("This payroll is already {0}").format(_(doc.status).lower()))
	if not doc.lines:
		frappe.throw(_("Nobody is paid in this payroll"))
	from educore.staff import final_pay

	waiting = final_pay.unconfirmed(doc.name)
	if waiting:
		frappe.throw(_("HR has not yet confirmed the leave days owed to {0}").format(", ".join(waiting)))
	tables = frappe.get_cached_doc(SETTINGS)
	if doc.tax_signature and doc.tax_signature != _signature(tables):
		frappe.throw(_("The tax tables changed after this payroll was worked out: work it out again first"))
	period = getdate(doc.period)
	if (tables.tables_valid_from and period < get_first_day(tables.tables_valid_from)) or (tables.tables_valid_to and period > getdate(tables.tables_valid_to)):
		frappe.throw(_("The tax tables apply from {0} to {1}: Finance sets the tables for {2} first").format(
			tables.tables_valid_from or "-", tables.tables_valid_to or "-", period.strftime("%B %Y")
		))
	if not confirmed():
		frappe.throw(_("Finance has not yet confirmed the tax tables (PAYE, Social Security, pension): payroll cannot go for approval until it has"))
	doc.status, doc.submitted_on = SUBMITTED, now_datetime()
	doc.prepared_by = frappe.session.user
	doc.decided_by = doc.decided_on = doc.decision_note = None
	doc.flags.ignore_permissions = True
	doc.save()
	from educore.staff import notify

	notify.payroll_submitted(doc)
	return doc


def can_decide(doc, user: str | None = None) -> bool:
	user = user or frappe.session.user
	return doc.status == SUBMITTED and approvals.can(APPROVAL, user) and doc.prepared_by != user


def decide(name: str, approve: bool, note: str | None = None):
	approvals.require(APPROVAL)
	doc = frappe.get_doc("Payroll Run", name)
	if doc.status != SUBMITTED:
		frappe.throw(_("This payroll is not waiting for approval"))
	if doc.prepared_by == frappe.session.user:
		frappe.throw(_("You prepared this payroll: another approver must decide it"), frappe.PermissionError)
	if not approve and not (note or "").strip():
		frappe.throw(_("Say what needs correcting"))
	doc.status = APPROVED if approve else RETURNED
	doc.decided_by, doc.decided_on, doc.decision_note = frappe.session.user, now_datetime(), (note or "").strip() or None
	doc.flags.ignore_permissions = True
	doc.save()
	if approve:
		from educore.staff import claims as staff_claims

		staff_claims.paid_in(doc.name)
		frappe.db.sql("update `tabPayroll Adjustment` set status = %s where payroll_run = %s and status = %s", (PAID, doc.name, IN_PAYROLL))
	from educore.staff import notify

	notify.payroll_decided(doc)
	return doc


def payment_list(doc, bank: str | None = None) -> list[dict]:
	"""What Finance pays: each staff member's net pay to their bank account, by bank"""
	if doc.status != APPROVED:
		frappe.throw(_("The payment list is made once the payroll is approved"))
	reference = _("Salary {0}").format(getdate(doc.period).strftime("%b %Y"))
	if doc.run_type == OFF_CYCLE:
		reference = _("Extra pay {0}").format(getdate(doc.period).strftime("%b %Y"))
	# staff with no bank account are left out of the bank's file and listed apart (no_account), to be paid another way
	rows = [
		{"bank": l.bank_name, "name": l.employee_name, "employee": l.employee, "account": l.bank_ac_no, "amount": flt(l.net, 2), "reference": reference}
		for l in doc.lines
		if flt(l.net) > 0 and l.bank_ac_no
	]
	if bank:
		rows = [r for r in rows if r["bank"] == bank]
	return sorted(rows, key=lambda r: (r["bank"], r["name"]))


def no_account(doc) -> list[dict]:
	"""Staff the payroll pays who have no bank account on record"""
	return [{"employee": l.employee, "name": l.employee_name, "amount": flt(l.net, 2)} for l in doc.lines if flt(l.net) > 0 and not l.bank_ac_no]


#: who downloads the bank payment list: Finance, never the people who prepared the payroll
EXPORT_ROLES = ("Bursar", "Finance Officer", "Accounts Manager")


def record_export(doc, rows: list[dict], content: bytes, reason: str | None = None):
	"""Only Finance downloads the bank payment list; each download is kept on the payroll (who, when, total and a
	fingerprint of the file), and a second download needs a reason, so a list loaded into the bank twice is seen"""
	import hashlib

	from frappe.utils import get_fullname

	if not set(frappe.get_roles()) & set(EXPORT_ROLES) or frappe.session.user == doc.prepared_by:
		frappe.throw(_("Finance downloads the bank payment list, not whoever prepared the payroll"), frappe.PermissionError)
	if doc.exports and not (reason or "").strip():
		frappe.throw(_("The payment list was already downloaded: say why it is needed again"))
	line = _("{0} {1} ({2}): {3} staff, {4}, file {5}{6}").format(
		now_datetime().strftime("%Y-%m-%d %H:%M"),
		get_fullname(frappe.session.user),
		frappe.session.user,
		len(rows),
		money.fmt(sum(r["amount"] for r in rows)),
		hashlib.sha256(content).hexdigest()[:12],
		f"; {reason.strip()}" if (reason or "").strip() else "",
	)
	frappe.db.set_value("Payroll Run", doc.name, "exports", f"{doc.exports or ''}\n{line}".strip(), update_modified=False)


# --- payslips -----------------------------------------------------------------------------------------------


def payslips(employee: str) -> list[dict]:
	"""The staff member's payslips: their lines of approved payrolls"""
	rows = frappe.db.sql(
		"""select l.name, r.period, l.gross, l.total_deductions, l.net from `tabPayroll Run Line` l
		join `tabPayroll Run` r on r.name = l.parent and l.parenttype = 'Payroll Run'
		where r.status = %s and l.employee = %s order by r.period desc limit 36""",
		(APPROVED, employee),
		as_dict=True,
	)
	return [
		{
			"name": r.name,
			"start_date": str(r.period),
			"end_date": str(get_last_day(r.period)),
			"gross_pay": r.gross,
			"total_deduction": r.total_deductions,
			"net_pay": r.net,
			"currency": money.currency(),
		}
		for r in rows
	]


def payslip(name: str, employee: str):
	line = frappe.db.sql(
		"""select l.*, r.period, r.status as run_status from `tabPayroll Run Line` l
		join `tabPayroll Run` r on r.name = l.parent and l.parenttype = 'Payroll Run' where l.name = %s""",
		name,
		as_dict=True,
	)
	if not line or line[0].employee != employee or line[0].run_status != APPROVED:
		frappe.throw(_("Not your payslip"), frappe.PermissionError)
	return line[0]


def payslip_pdf(line) -> bytes:
	from frappe.utils import escape_html, fmt_money
	from frappe.utils.pdf import get_pdf

	from educore.admissions.notify import university

	settings = frappe.get_cached_doc(SETTINGS)
	from educore.institution.money import fmt as in_currency

	money = lambda v: in_currency(v)  # noqa: E731
	rows = lambda items: "".join(f"<tr><td>{escape_html(label)}</td><td class='n'>{money(v)}</td></tr>" for label, v in items if flt(v))
	earnings = [(_("Basic salary"), line.basic), (_("Housing allowance"), line.housing_allowance), (_("Transport allowance"), line.transport_allowance), (_("Other allowance"), line.other_allowance), (_("Claims"), line.claims), (_("Adjustments"), line.adjustments)]
	deductions = [(_("PAYE"), line.paye), (_("Social Security"), line.ssc_employee), (settings.pension_fund or _("Pension fund"), line.pension_employee)]
	employer = [(_("Pension fund"), line.pension_employer), (_("Social Security"), line.ssc_employer)]
	account = line.bank_ac_no or ""
	account = f"{escape_html(line.bank_name or '')} •••• {escape_html(account[-4:])}" if account else _("No bank account on record")
	days = ""
	if flt(line.paid_days) != flt(line.working_days):
		days = f"<p>{escape_html(_('Paid for {0} of {1} working days').format(flt(line.paid_days), flt(line.working_days)))}</p>"
	notes = ""
	if line.get("adjustments_note"):
		items = "".join(f"<li>{escape_html(n)}</li>" for n in (line.adjustments_note or "").splitlines() if n.strip())
		notes = f"<p><b>{escape_html(_('Adjustments'))}</b></p><ul>{items}</ul>"
	html = f"""
	<style>body{{font-family:sans-serif;font-size:12px}} h2{{margin:0}} table{{width:100%;border-collapse:collapse;margin-top:10px}}
	td,th{{padding:4px 6px;border-bottom:1px solid #ddd;text-align:left}} .n{{text-align:right}} .t td{{font-weight:bold}}</style>
	<h2>{escape_html(university())}</h2>
	<p><b>{escape_html(_('Payslip'))}: {getdate(line.period).strftime('%B %Y')}</b></p>
	<p>{escape_html(line.employee_name)} ({escape_html(line.employee)})<br>{escape_html(line.designation or '')}{', ' + escape_html(line.department) if line.department else ''}</p>
	{days}
	<table><tr><th>{_('Earnings')}</th><th class='n'></th></tr>{rows(earnings)}<tr class='t'><td>{_('Gross pay')}</td><td class='n'>{money(line.gross)}</td></tr></table>
	<table><tr><th>{_('Deductions')}</th><th class='n'></th></tr>{rows(deductions)}<tr class='t'><td>{_('Total deductions')}</td><td class='n'>{money(line.total_deductions)}</td></tr></table>
	<table><tr class='t'><td>{_('Net pay')}</td><td class='n'>{money(line.net)}</td></tr><tr><td>{_('Paid to')}</td><td class='n'>{account}</td></tr></table>
	<table><tr><th>{_('Paid by the university for you')}</th><th class='n'></th></tr>{rows(employer)}</table>
	{notes}
	<p>{escape_html(_('Taxable income for the month: {0}').format(money(line.taxable)))}</p>
	"""
	return get_pdf(html)
