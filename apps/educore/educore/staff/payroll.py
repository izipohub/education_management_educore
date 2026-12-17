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

The brackets, rates and ceilings are shipped as published for the 2026/27 tax year and change with each budget:
Finance (Bursar or Finance Officer) confirms them, and no payroll can be submitted for approval until they have.
A change to them by anyone else needs Finance's confirmation again.
"""

import json

import frappe
from frappe import _
from frappe.utils import add_days, flt, get_first_day, get_last_day, getdate, now_datetime

from educore.access import approvals
from educore.staff import leave

DRAFT, SUBMITTED, APPROVED, RETURNED = "Draft", "Submitted", "Approved", "Returned"
APPROVAL = "payroll"
PREPARE_ROLES = ("Payroll Officer", "HR Manager")
CONFIRM_ROLES = ("Bursar", "Finance Officer")
SETTINGS = "Staff Payroll Settings"

#: PAYE for the 2026/27 tax year (unchanged since 2024/25): annual taxable income over, rate on the excess
BRACKETS = [(0, 0), (100_000, 18), (150_000, 25), (350_000, 28), (550_000, 30), (850_000, 32), (1_550_000, 37)]
#: Social Security Commission ceilings on monthly basic wage (gazetted steps)
CEILINGS = [("2025-03-01", 11_000), ("2026-09-01", 12_500), ("2027-03-01", 14_000)]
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
		frappe.throw(_("The PAYE brackets must start at N$0"))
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
	# a month already approved is paid: a salary change may start after it, never inside it
	paid = frappe.db.sql(
		"""select max(r.period) from `tabPayroll Run` r join `tabPayroll Run Line` l on l.parent = r.name
		where r.status in (%s, %s) and l.employee = %s""",
		(APPROVED, SUBMITTED, doc.employee),
	)[0][0]
	if paid and getdate(doc.from_date) <= get_last_day(paid):
		frappe.throw(_("{0} is already paid (or awaiting approval) to the end of {1}: the salary can change from the month after").format(doc.employee_name or doc.employee, getdate(paid).strftime("%B %Y")))


def salary_of(employee: str, on):
	name = frappe.db.get_value("Staff Salary", {"employee": employee, "from_date": ("<=", getdate(on))}, "name", order_by="from_date desc")
	return frappe.get_doc("Staff Salary", name) if name else None


def set_salary(employee: str, from_date, values: dict):
	"""A new salary from a date (the same date: corrected); earlier salaries stay, for the months they paid"""
	_require_prepare()
	existing = frappe.db.get_value("Staff Salary", {"employee": employee, "from_date": getdate(from_date)})
	doc = frappe.get_doc("Staff Salary", existing) if existing else frappe.new_doc("Staff Salary")
	doc.update({"employee": employee, "from_date": getdate(from_date)})
	for f in ("basic", *ALLOWANCES):
		doc.set(f, flt(values.get(f)))
	doc.pension_member = 1 if values.get("pension_member", 1) in (1, "1", True) else 0
	doc.note = values.get("note")
	doc.flags.ignore_permissions = True
	doc.save()
	return doc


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
	out, day = [], getdate(start)
	while day <= getdate(end):
		if day not in holidays and day.weekday() < 5:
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


def staff_for(period) -> list[dict]:
	start, end = get_first_day(period), get_last_day(period)
	return frappe.db.sql(
		"""select name, employee_name, designation, department, branch, bank_name, bank_ac_no, date_of_joining,
		relieving_date from tabEmployee where date_of_joining <= %(end)s
		and (status = 'Active' or (relieving_date is not null and relieving_date >= %(start)s))
		order by employee_name""",
		{"start": start, "end": end},
		as_dict=True,
	)


def line_for(employee: dict, period, settings=None, holidays: set | None = None, claims: float = 0) -> dict | None:
	"""The month's pay for one staff member, with their approved claims (educore.staff.claims); None without a salary
	in force or a claim to pay. A part-time member of staff without a salary is paid their claims alone."""
	settings = settings or frappe.get_cached_doc(SETTINGS)
	start, end = get_first_day(period), get_last_day(period)
	salary = salary_of(employee["name"], end)
	if not salary and flt(claims) <= 0:
		return None
	salary = salary or frappe._dict(basic=0, pension_member=0)
	holidays = _holidays(start, end) if holidays is None else holidays
	month = _working(start, end, holidays)
	served = [d for d in month if d >= getdate(employee["date_of_joining"]) and (not employee.get("relieving_date") or d <= getdate(employee["relieving_date"]))]
	unpaid = _unpaid_days(employee["name"], served)
	paid = max(len(served) - unpaid, 0)
	factor = paid / len(month) if month else 0
	r = lambda v: flt(v, 2)
	basic = r(flt(salary.basic) * factor)
	allowances = {f: r(flt(salary.get(f)) * factor) for f in ALLOWANCES}
	claims = r(claims)
	gross = r(basic + sum(allowances.values()) + claims)
	pension = r(basic * flt(settings.pension_employee_rate) / 100) if salary.pension_member else 0
	pension_employer = r(basic * flt(settings.pension_employer_rate) / 100) if salary.pension_member else 0
	ssc = r(min(basic, ssc_ceiling(start, settings)) * flt(settings.ssc_rate) / 100)
	taxable = r(gross - min(pension, flt(settings.pension_tax_cap) / 12))
	paye = r(annual_tax(taxable * 12, settings) / 12)
	deductions = r(pension + ssc + paye)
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
		"basic": basic,
		**allowances,
		"claims": claims,
		"gross": gross,
		"pension_employee": pension,
		"ssc_employee": ssc,
		"paye": paye,
		"total_deductions": deductions,
		"net": r(gross - deductions),
		"pension_employer": pension_employer,
		"ssc_employer": ssc,
		"taxable": taxable,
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


def run_name(period) -> str:
	return f"PAY-{str(get_first_day(period))[:7]}"


def prepare(period):
	"""Calculate (or recalculate) the month's payroll; only while it is a draft or returned"""
	_require_prepare()
	period = get_first_day(period)
	name = run_name(period)
	doc = frappe.get_doc("Payroll Run", name) if frappe.db.exists("Payroll Run", name) else frappe.new_doc("Payroll Run")
	if doc.status in (SUBMITTED, APPROVED):
		frappe.throw(_("The payroll for {0} is {1}: it can no longer be recalculated").format(period.strftime("%B %Y"), _(doc.status).lower()))
	settings = frappe.get_cached_doc(SETTINGS)
	holidays = _holidays(period, get_last_day(period))
	doc.period = period
	doc.set("lines", [])
	from educore.staff import claims as staff_claims

	claimed = staff_claims.for_payroll(period, name)
	for e in staff_for(period):
		total, names = claimed.get(e.name, (0, []))
		line = line_for(e, period, settings, holidays, total)
		if line and line["gross"] > 0:
			doc.append("lines", line)
			staff_claims.take(names, name)
	doc.staff_count = len(doc.lines)
	doc.total_gross = flt(sum(flt(l.gross) for l in doc.lines), 2)
	doc.total_paye = flt(sum(flt(l.paye) for l in doc.lines), 2)
	doc.total_ssc = flt(sum(flt(l.ssc_employee) + flt(l.ssc_employer) for l in doc.lines), 2)
	doc.total_pension = flt(sum(flt(l.pension_employee) + flt(l.pension_employer) for l in doc.lines), 2)
	doc.total_net = flt(sum(flt(l.net) for l in doc.lines), 2)
	doc.prepared_by, doc.prepared_on = frappe.session.user, now_datetime()
	doc.flags.ignore_permissions = True
	doc.save()
	return doc


def submit(name: str):
	_require_prepare()
	doc = frappe.get_doc("Payroll Run", name)
	if doc.status not in (DRAFT, RETURNED):
		frappe.throw(_("This payroll is already {0}").format(_(doc.status).lower()))
	if not doc.lines:
		frappe.throw(_("Nobody is paid in this payroll"))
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
	from educore.staff import notify

	notify.payroll_decided(doc)
	return doc


def payment_list(doc, bank: str | None = None) -> list[dict]:
	"""What Finance pays: each staff member's net pay to their bank account, by bank"""
	if doc.status != APPROVED:
		frappe.throw(_("The payment list is made once the payroll is approved"))
	reference = _("Salary {0}").format(getdate(doc.period).strftime("%b %Y"))
	rows = [
		{"bank": l.bank_name or _("No bank account"), "name": l.employee_name, "employee": l.employee, "account": l.bank_ac_no or "", "amount": flt(l.net, 2), "reference": reference}
		for l in doc.lines
		if flt(l.net) > 0
	]
	if bank:
		rows = [r for r in rows if r["bank"] == bank]
	return sorted(rows, key=lambda r: (r["bank"], r["name"]))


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
			"currency": "NAD",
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
	money = lambda v: fmt_money(flt(v), 2, "NAD")
	rows = lambda items: "".join(f"<tr><td>{escape_html(label)}</td><td class='n'>{money(v)}</td></tr>" for label, v in items if flt(v))
	earnings = [(_("Basic salary"), line.basic), (_("Housing allowance"), line.housing_allowance), (_("Transport allowance"), line.transport_allowance), (_("Other allowance"), line.other_allowance), (_("Claims"), line.claims)]
	deductions = [(_("PAYE"), line.paye), (_("Social Security"), line.ssc_employee), (settings.pension_fund or _("Pension fund"), line.pension_employee)]
	employer = [(_("Pension fund"), line.pension_employer), (_("Social Security"), line.ssc_employer)]
	account = line.bank_ac_no or ""
	account = f"{escape_html(line.bank_name or '')} •••• {escape_html(account[-4:])}" if account else _("No bank account on record")
	days = ""
	if flt(line.paid_days) != flt(line.working_days):
		days = f"<p>{escape_html(_('Paid for {0} of {1} working days').format(flt(line.paid_days), flt(line.working_days)))}</p>"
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
	<p>{escape_html(_('Taxable income for the month: {0}').format(money(line.taxable)))}</p>
	"""
	return get_pdf(html)
