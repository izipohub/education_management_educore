"""Staff self-service, for every member of staff with a staff record (HRMS Employee linked to their login):
leave, payslips, their own details, qualifications and appointment (educore.staff)."""

import json

import frappe
from frappe import _
from frappe.utils import flt, get_fullname

from educore.staff import details, leave

LEAVE_FIELDS = [
	"name", "leave_type", "from_date", "to_date", "half_day", "total_leave_days", "description", "status", "docstatus",
	"leave_approver", "posting_date", "educore_decision_note",
]


def _employee() -> str:
	employee = leave.employee_of()
	if not employee:
		frappe.throw(_("HR has not set up your staff record yet"), frappe.PermissionError)
	return employee


def _upload() -> tuple[bytes, str] | None:
	upload = frappe.request.files.get("file") if frappe.request and frappe.request.files else None
	return (upload.stream.read(), upload.filename) if upload and upload.filename else None


def _application(a) -> dict:
	return {
		**a,
		"from_date": str(a.from_date),
		"to_date": str(a.to_date),
		"posting_date": str(a.posting_date) if a.posting_date else None,
		"status": a.status,
		"approver_name": get_fullname(a.leave_approver) if a.leave_approver else _("Human Resources"),
		"can_withdraw": (a.docstatus == 0 and a.status == leave.OPEN)
		or (a.docstatus == 1 and a.status == leave.APPROVED and str(a.from_date) > frappe.utils.nowdate()),
	}


def _mask(value: str | None) -> str | None:
	return f"•••• {value[-4:]}" if value and len(value) > 4 else value


@frappe.whitelist(methods=["GET"])
def overview() -> dict:
	employee = leave.employee_of()
	if not employee:
		return {"employee": None}
	e = frappe.get_doc("Employee", employee)
	manager = leave.approver(employee)
	applications = frappe.get_all(
		"Leave Application",
		filters={"employee": employee, "docstatus": ("<", 2)},
		fields=LEAVE_FIELDS,
		order_by="from_date desc",
		limit=30,
	)
	cancelled = frappe.get_all(
		"Leave Application", filters={"employee": employee, "docstatus": 2}, fields=LEAVE_FIELDS, order_by="from_date desc", limit=10
	)
	for c in cancelled:
		c.status = leave.CANCELLED
	payslips = frappe.get_all(
		"Salary Slip",
		filters={"employee": employee, "docstatus": 1},
		fields=["name", "start_date", "end_date", "gross_pay", "total_deduction", "net_pay", "currency"],
		order_by="start_date desc",
		limit=36,
	)
	changes = frappe.get_all(
		"Staff Detail Change",
		filters={"employee": employee},
		fields=["name", "kind", "changes", "status", "requested_on", "decided_on", "decision_note"],
		order_by="creation desc",
		limit=20,
	)
	return {
		"employee": employee,
		"name": e.employee_name,
		"appointment": {
			"designation": e.designation,
			"department": e.department,
			"campus": frappe.db.get_value("Campus", {"branch": e.branch}) if e.branch else None,
			"employment_type": e.employment_type,
			"date_of_joining": str(e.date_of_joining) if e.date_of_joining else None,
			"contract_end_date": str(e.contract_end_date) if e.contract_end_date else None,
			"reports_to": frappe.db.get_value("Employee", e.reports_to, "employee_name") if e.reports_to else None,
			"history": [
				{"designation": h.designation, "department": h.department, "branch": h.branch, "from_date": str(h.from_date) if h.from_date else None, "to_date": str(h.to_date) if h.to_date else None}
				for h in e.internal_work_history
			],
		},
		"leave_approver": get_fullname(manager) if manager else _("Human Resources"),
		"contact": {f: e.get(f) for f in details.CONTACT},
		"bank": {"bank_name": e.bank_name, "bank_ac_no": _mask(e.bank_ac_no)},
		"identity": {"educore_national_id": _mask(e.get("educore_national_id")), "passport_number": _mask(e.passport_number)},
		"qualifications": [
			{"qualification": q.qualification, "school_univ": q.school_univ, "level": q.level, "year_of_passing": q.year_of_passing, "maj_opt_subj": q.maj_opt_subj}
			for q in sorted(e.education, key=lambda q: q.year_of_passing or 0, reverse=True)
		],
		"balances": leave.balances(employee),
		"leave_types": [t for t in leave.TYPES if leave.applies_to(employee, t)],
		"applications": [_application(a) for a in sorted(applications + cancelled, key=lambda a: str(a.from_date), reverse=True)],
		"payslips": [{**p, "start_date": str(p.start_date), "end_date": str(p.end_date)} for p in payslips],
		"changes": [
			{**c, "changes": json.loads(c.changes or "{}"), "requested_on": str(c.requested_on) if c.requested_on else None, "decided_on": str(c.decided_on) if c.decided_on else None}
			for c in changes
		],
		"levels": list(details.LEVELS),
	}


@frappe.whitelist(methods=["GET"])
def leave_days(leave_type: str, from_date: str, to_date: str, half_day: int | str = 0) -> dict:
	"""The working days an application would take (weekends and holidays not counted, except maternity leave)"""
	employee = _employee()
	if leave_type not in leave.TYPES or to_date < from_date:
		return {"days": 0}
	return {"days": leave.days(employee, leave_type, from_date, to_date, bool(int(half_day or 0)))}


@frappe.whitelist(methods=["POST"])
def apply_leave(leave_type: str, from_date: str, to_date: str, reason: str = "", half_day: int | str = 0) -> dict:
	leave.apply(_employee(), leave_type, from_date, to_date, reason, bool(int(half_day or 0)))
	return overview()


@frappe.whitelist(methods=["POST"])
def withdraw_leave(name: str) -> dict:
	leave.withdraw(name, _employee())
	return overview()


@frappe.whitelist(methods=["POST"])
def save_contact(values: dict | str) -> dict:
	values = frappe.parse_json(values) if isinstance(values, str) else values
	details.save_contact(_employee(), values or {})
	return overview()


@frappe.whitelist(methods=["POST"])
def request_change(kind: str, values: dict | str) -> dict:
	"""A bank account, ID or qualification for HR to verify (multipart, the supporting document as "file")"""
	values = frappe.parse_json(values) if isinstance(values, str) else values
	details.request(_employee(), kind, values or {}, _upload())
	return overview()


@frappe.whitelist(methods=["POST"])
def withdraw_change(name: str) -> dict:
	details.withdraw(name, _employee())
	return overview()


@frappe.whitelist(methods=["GET"])
def payslip(name: str):
	"""The staff member's own payslip as a PDF"""
	employee = _employee()
	if frappe.db.get_value("Salary Slip", name, ["employee", "docstatus"]) != (employee, 1):
		frappe.throw(_("Not your payslip"), frappe.PermissionError)
	frappe.local.response.filename = f"Payslip {name}.pdf"
	frappe.local.response.filecontent = _pdf(name)
	frappe.local.response.type = "download"


def _pdf(name: str) -> bytes:
	# ownership is checked above; the staff member has no Desk permission on Salary Slip
	frappe.flags.ignore_print_permissions = True
	try:
		return frappe.get_print("Salary Slip", name, as_pdf=True)
	finally:
		frappe.flags.ignore_print_permissions = False
