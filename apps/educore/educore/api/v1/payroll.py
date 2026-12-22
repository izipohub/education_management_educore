"""Payroll: the Payroll Officer prepares each month and sets salaries; the Payroll approver (the Bursar) approves;
Finance confirms the tax tables and downloads the bank payment list (educore.staff.payroll)."""

import csv
import io

import frappe
from frappe import _
from frappe.utils import flt, get_first_day, get_fullname, getdate, nowdate

from educore.access import approvals
from educore.institution import rules
from educore.staff import final_pay, payroll
from educore.institution import money

LINE_FIELDS = (
	"name", "employee", "employee_name", "designation", "department", "bank_name", "bank_ac_no", "working_days", "paid_days",
	"unpaid_leave_days", "basic", "housing_allowance", "transport_allowance", "other_allowance", "claims", "adjustments", "adjustments_note", "gross", "pension_employee",
	"ssc_employee", "paye", "total_deductions", "net", "pension_employer", "ssc_employer", "taxable",
)
RUN_FIELDS = (
	"name", "period", "run_type", "note", "status", "prepared_by", "prepared_on", "submitted_on", "decided_by", "decided_on", "decision_note",
	"staff_count", "total_gross", "total_paye", "total_ssc", "total_pension", "total_net",
)


def _require():
	roles = set(frappe.get_roles())
	if not roles & set((*payroll.PREPARE_ROLES, *payroll.CONFIRM_ROLES, *approvals.holders_of(payroll.APPROVAL, payroll.SALARY_APPROVAL))):
		frappe.throw(_("Payroll is for the Payroll Officer, Finance and the payroll approver"), frappe.PermissionError)


def _can_confirm() -> bool:
	return bool(set(frappe.get_roles()) & set(payroll.CONFIRM_ROLES))


def _str(v):
	return str(v) if v else None


def _run(r) -> dict:
	return {
		**{f: r.get(f) for f in RUN_FIELDS},
		"period": str(r.period),
		"month": getdate(r.period).strftime("%B %Y") + (" " + _("(extra)") if r.get("run_type") == payroll.OFF_CYCLE else ""),
		"prepared_on": _str(r.prepared_on),
		"submitted_on": _str(r.submitted_on),
		"decided_on": _str(r.decided_on),
		"prepared_by_name": get_fullname(r.prepared_by) if r.prepared_by else None,
		"decided_by_name": get_fullname(r.decided_by) if r.decided_by else None,
	}


def _settings_summary() -> dict:
	s = frappe.get_cached_doc(payroll.SETTINGS)
	return {
		"tax_year": s.tax_year,
		"confirmed": bool(s.confirmed_by),
		"confirmed_by": get_fullname(s.confirmed_by) if s.confirmed_by else None,
		"confirmed_on": _str(s.confirmed_on),
	}


@frappe.whitelist(methods=["GET"])
def overview() -> dict:
	_require()
	runs = frappe.get_all("Payroll Run", fields=list(RUN_FIELDS), order_by="period desc", limit=36)
	month = get_first_day(nowdate())
	return {
		"runs": [{**_run(r), "can_decide": payroll.can_decide(frappe._dict(r))} for r in runs],
		"settings": _settings_summary(),
		"can_prepare": payroll.can_prepare(),
		"can_approve": approvals.can(payroll.APPROVAL),
		"can_confirm": _can_confirm(),
		"this_month": str(month),
		"to_decide": sum(1 for r in runs if payroll.can_decide(frappe._dict(r))),
		"pending_adjustments": frappe.db.count("Payroll Adjustment", {"status": payroll.PENDING}),
		"corrects_paid_months": payroll.corrects_paid_months(),
		"can_off_cycle": payroll.can_prepare() and _off_cycle_on(),
		"salary_changes_to_decide": changes_to_decide(),
	}


def changes_to_decide() -> int:
	if not approvals.can(payroll.SALARY_APPROVAL):
		return 0
	rows = frappe.get_all("Salary Change", filters={"status": payroll.CHANGE_PENDING}, fields=["name", "status", "employee", "requested_by"])
	return sum(1 for r in rows if payroll.can_decide_change(frappe._dict(r)))


def _off_cycle_on() -> bool:
	from educore.institution import rules

	return rules.on("payroll_off_cycle_runs")


@frappe.whitelist(methods=["GET"])
def run(name: str) -> dict:
	_require()
	doc = frappe.get_doc("Payroll Run", name)
	lines = [{f: l.get(f) for f in LINE_FIELDS} for l in doc.lines]
	banks: dict[str, dict] = {}
	for l in doc.lines:
		if not l.bank_ac_no:
			continue  # paid another way: listed under no_bank, never in the bank's file
		b = banks.setdefault(l.bank_name or "", {"bank": l.bank_name or "", "staff": 0, "amount": 0.0})
		b["staff"] += 1
		b["amount"] = flt(b["amount"] + flt(l.net), 2)
	return {
		**_run(doc),
		"lines": lines,
		"banks": sorted(banks.values(), key=lambda b: (not b["bank"], b["bank"])),
		"no_bank": [l["employee_name"] for l in lines if not l["bank_ac_no"]],
		"without_salary": payroll.without_salary(doc.period) if doc.status in (payroll.DRAFT, payroll.RETURNED) else [],
		# Suspended or Inactive staff the run leaves out (Institution Settings suspended_staff_unpaid)
		"left_off": payroll.left_off(doc.period) if doc.status in (payroll.DRAFT, payroll.RETURNED) else [],
		"can_prepare": payroll.can_prepare() and doc.status in (payroll.DRAFT, payroll.RETURNED),
		"can_off_cycle": payroll.can_prepare() and _off_cycle_on() and doc.status == payroll.APPROVED and doc.run_type != payroll.OFF_CYCLE,
		"can_decide": payroll.can_decide(doc),
		"own": doc.prepared_by == frappe.session.user,
		"settings": _settings_summary(),
		"changes": payroll.changes_since(doc),
		# the bank payment list: Finance downloads it, each download recorded (educore.staff.payroll.record_export)
		"can_export": bool(set(frappe.get_roles()) & set(payroll.EXPORT_ROLES)) and doc.prepared_by != frappe.session.user,
		"exports": [line for line in (doc.exports or "").splitlines() if line],
	}


@frappe.whitelist(methods=["POST"])
def prepare(period: str, name: str | None = None) -> dict:
	return run(payroll.prepare(period, name or None).name)


@frappe.whitelist(methods=["POST"])
def prepare_off_cycle(period: str, employees: list | str, note: str) -> dict:
	employees = frappe.parse_json(employees) if isinstance(employees, str) else employees
	return run(payroll.prepare_off_cycle(period, employees or [], note).name)


# --- adjustments --------------------------------------------------------------------------------------------

ADJUSTMENT_FIELDS = (
	"name", "employee", "employee_name", "kind", "for_period", "reason", "amount", "basic_amount", "status", "payroll_run", "source", "added_by", "added_on",
	"leave_days", "daily_rate", "confirmed_by",
)


@frappe.whitelist(methods=["GET"])
def adjustments(status: str | None = None) -> dict:
	"""Adjustments waiting for a payroll or in one not yet approved (status "all": the last 200 of every kind)"""
	_require()
	filters = {} if status == "all" else {"status": ("in", (payroll.PENDING, payroll.IN_PAYROLL))}
	rows = frappe.get_all("Payroll Adjustment", filters=filters, fields=list(ADJUSTMENT_FIELDS), order_by="creation desc", limit=200)
	return {
		"rows": [
			{
				**r,
				"for_period": _str(r.for_period),
				"for_month": getdate(r.for_period).strftime("%B %Y") if r.for_period else None,
				"added_on": _str(r.added_on),
				"added_by_name": get_fullname(r.added_by) if r.added_by else None,
				"can_cancel": payroll.can_prepare() and r.status in (payroll.PENDING, payroll.IN_PAYROLL),
				# a leaver's leave paid on leaving: HR confirms the days (educore.staff.final_pay)
				"confirmed_by_name": get_fullname(r.confirmed_by) if r.confirmed_by else None,
				"needs_confirmation": r.kind == final_pay.KIND and not r.confirmed_by and rules.on(final_pay.NEEDS_HR),
				"can_confirm": final_pay.can_confirm(r),
			}
			for r in rows
		],
		"staff": [{"employee": e.name, "employee_name": e.employee_name} for e in frappe.get_all("Employee", fields=["name", "employee_name"], order_by="employee_name", limit=0)]
		if payroll.can_prepare()
		else [],
		"can_add": payroll.can_prepare(),
	}


@frappe.whitelist(methods=["POST"])
def add_adjustment(employee: str, amount: float | str, reason: str, kind: str = "Correction", basic_amount: float | str = 0, for_period: str | None = None) -> dict:
	payroll.add_adjustment(employee, flt(amount), reason, kind, flt(basic_amount), for_period or None)
	return adjustments()


@frappe.whitelist(methods=["POST"])
def confirm_leave_payout(name: str, days: float | str | None = None) -> dict:
	"""HR confirms or corrects the leave days a leaver is paid on leaving"""
	_require()
	final_pay.confirm(name, None if days in (None, "") else flt(days))
	return adjustments()


@frappe.whitelist(methods=["POST"])
def cancel_adjustment(name: str) -> dict:
	payroll.cancel_adjustment(name)
	return adjustments()


@frappe.whitelist(methods=["POST"])
def submit(name: str) -> dict:
	return run(payroll.submit(name).name)


@frappe.whitelist(methods=["POST"])
def decide(name: str, approve: int | str, note: str | None = None) -> dict:
	return run(payroll.decide(name, bool(int(approve)), note).name)


@frappe.whitelist(methods=["GET"])
def payment_list(name: str, bank: str | None = None, format: str = "csv", reason: str | None = None):
	"""The bank payment list as CSV or Excel, for Finance to load into the bank; each download is recorded"""
	_require()
	doc = frappe.get_doc("Payroll Run", name)
	rows = payroll.payment_list(doc, bank or None)
	header = [_("Bank"), _("Account holder"), _("Staff number"), _("Account number"), money.heading(_("Amount")), _("Reference")]
	from educore.api.v1.export import safe_text

	data = [[safe_text(v) for v in (r["bank"], r["name"], r["employee"], r["account"], r["amount"], r["reference"])] for r in rows]
	stem = f"Payments {doc.name.removeprefix('PAY-')}" + (f" {bank}" if bank else "")
	if format == "xlsx":
		from frappe.utils.xlsxutils import make_xlsx

		content = make_xlsx([header, *data], _("Payments")).getvalue()
		frappe.local.response.filename = f"{stem}.xlsx"
	else:
		out = io.StringIO()
		csv.writer(out).writerows([header, *data])
		content = out.getvalue().encode("utf-8")
		frappe.local.response.filename = f"{stem}.csv"
	payroll.record_export(doc, rows, content, reason)
	frappe.local.response.filecontent = content
	frappe.local.response.type = "download"


# --- salaries -----------------------------------------------------------------------------------------------


@frappe.whitelist(methods=["GET"])
def salaries() -> dict:
	_require()
	today = nowdate()
	staff = payroll.staff_for(today)
	waiting = {c["employee"]: c for c in _changes(payroll.CHANGE_PENDING)}
	out = []
	for e in staff:
		s = payroll.salary_of(e.name, "9999-12-31")
		out.append(
			{
				"employee": e.name,
				"employee_name": e.employee_name,
				"designation": e.designation,
				"department": e.department,
				"bank": bool(e.bank_ac_no),
				"own": payroll.own_salary(e.name),
				"salary": {
					"from_date": str(s.from_date), "basic": s.basic, "housing_allowance": s.housing_allowance,
					"transport_allowance": s.transport_allowance, "other_allowance": s.other_allowance,
					"pension_member": s.pension_member, "note": s.note,
				} if s else None,
				"waiting": waiting.get(e.name),
			}
		)
	return {
		"rows": out,
		"can_edit": payroll.can_prepare(),
		"needs_approval": payroll.changes_need_approval(),
		"changes": _changes(),
	}


CHANGE_FIELDS = (
	"name", "employee", "employee_name", "from_date", "status", "basic", "housing_allowance", "transport_allowance", "other_allowance",
	"pension_member", "note", "current_basic", "current_allowances", "requested_by", "requested_on", "decided_by", "decided_on", "decision_note",
)


def _changes(status: str | None = None) -> list[dict]:
	"""Salary changes waiting for approval, and the last 30 decided (status: only those)"""
	filters = {"status": status} if status else {}
	rows = frappe.get_all("Salary Change", filters=filters, fields=list(CHANGE_FIELDS), order_by="creation desc", limit=None if status else 60)
	pending = [r for r in rows if r.status == payroll.CHANGE_PENDING]
	rows = pending + [r for r in rows if r.status != payroll.CHANGE_PENDING][:30]
	return [
		{
			**r,
			"from_date": _str(r.from_date),
			"requested_on": _str(r.requested_on),
			"decided_on": _str(r.decided_on),
			"requested_by_name": get_fullname(r.requested_by) if r.requested_by else None,
			"decided_by_name": get_fullname(r.decided_by) if r.decided_by else None,
			"can_decide": payroll.can_decide_change(r),
			"can_withdraw": r.status == payroll.CHANGE_PENDING and r.requested_by == frappe.session.user,
		}
		for r in rows
	]


@frappe.whitelist(methods=["POST"])
def decide_salary_change(name: str, approve: int | str, note: str | None = None) -> dict:
	payroll.decide_change(name, str(approve) in ("1", "true", "True"), note)
	return salaries()


@frappe.whitelist(methods=["POST"])
def withdraw_salary_change(name: str) -> dict:
	payroll.withdraw_change(name)
	return salaries()


@frappe.whitelist(methods=["GET"])
def salary_history(employee: str) -> list[dict]:
	_require()
	return [
		{**s, "from_date": str(s.from_date)}
		for s in frappe.get_all(
			"Staff Salary", filters={"employee": employee},
			fields=["name", "from_date", "basic", "housing_allowance", "transport_allowance", "other_allowance", "pension_member", "note", "owner"],
			order_by="from_date desc",
		)
	]


@frappe.whitelist(methods=["POST"])
def set_salary(employee: str, from_date: str, values: dict | str) -> dict:
	values = frappe.parse_json(values) if isinstance(values, str) else values
	payroll.set_salary(employee, from_date, values or {})
	return salaries()


# --- tax tables ---------------------------------------------------------------------------------------------


@frappe.whitelist(methods=["GET"])
def settings() -> dict:
	_require()
	s = frappe.get_cached_doc(payroll.SETTINGS)
	return {
		"tax_year": s.tax_year,
		"brackets": [{"over": b.over, "rate": b.rate} for b in s.tax_brackets],
		"ssc_rate": s.ssc_rate,
		"ceilings": [{"from_date": str(c.from_date), "ceiling": c.ceiling} for c in s.ssc_ceilings],
		"pension_fund": s.pension_fund,
		"pension_employee_rate": s.pension_employee_rate,
		"pension_employer_rate": s.pension_employer_rate,
		"pension_tax_cap": s.pension_tax_cap,
		**_settings_summary(),
		"can_edit": payroll.can_prepare() or _can_confirm(),
		"can_confirm": _can_confirm(),
	}


@frappe.whitelist(methods=["POST"])
def save_settings(values: dict | str) -> dict:
	if not (payroll.can_prepare() or _can_confirm()):
		frappe.throw(_("Only the Payroll Officer and Finance change the tax tables"), frappe.PermissionError)
	v = frappe.parse_json(values) if isinstance(values, str) else values
	s = frappe.get_doc(payroll.SETTINGS)
	for f in ("tax_year", "ssc_rate", "pension_fund", "pension_employee_rate", "pension_employer_rate", "pension_tax_cap"):
		if f in v:
			s.set(f, v[f])
	if "brackets" in v:
		s.set("tax_brackets", [{"over": flt(b.get("over")), "rate": flt(b.get("rate"))} for b in v["brackets"]])
	if "ceilings" in v:
		s.set("ssc_ceilings", [{"from_date": c.get("from_date"), "ceiling": flt(c.get("ceiling"))} for c in v["ceilings"]])
	s.flags.ignore_permissions = True
	s.save()
	return settings()


@frappe.whitelist(methods=["POST"])
def confirm_settings() -> dict:
	payroll.confirm_settings()
	return settings()
