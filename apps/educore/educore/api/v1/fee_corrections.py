"""The fees office's corrections (educore.finance.corrections): payment reversals, fee adjustments and payment
arrangements, asked for by the fees office and approved by Finance"""

import frappe
from frappe import _
from frappe.utils import flt

from educore.access import approvals
from educore.finance import corrections


def _require():
	if not (corrections.can_request() or approvals.can(corrections.APPROVAL) or "Internal Auditor" in frappe.get_roles()):
		frappe.throw(_("Fee corrections are the fees office's"), frappe.PermissionError)


@frappe.whitelist(methods=["GET"])
def overview() -> dict:
	from educore.institution import rules

	_require()
	return {
		"can_request": corrections.can_request(),
		"can_decide": approvals.can(corrections.APPROVAL),
		"arrangements_allowed": rules.on("arrangements_allowed"),
		"max_months": int(rules.number("arrangement_max_months") or 6),
		"fee_items": corrections.fee_items(),
		"reversals": corrections.rows(corrections.REVERSAL),
		"adjustments": corrections.rows(corrections.ADJUSTMENT),
		"arrangements": corrections.rows(corrections.ARRANGEMENT),
	}


@frappe.whitelist(methods=["GET"])
def student(student: str) -> dict:
	"""What the fees office needs to ask for a correction: the student's invoices and payments, and what they owe"""
	from educore.finance.clearance import owing

	_require()
	s = corrections._student(student)
	invoices = frappe.get_all(
		"Sales Invoice",
		filters={"customer": s.customer or "", "docstatus": 1, "is_return": 0},
		fields=["name", "posting_date", "grand_total", "outstanding_amount", "remarks"],
		order_by="posting_date desc",
		limit=50,
	)
	payments = frappe.get_all(
		"Payment Entry",
		filters={"party_type": "Customer", "party": s.customer or "", "docstatus": 1, "payment_type": "Receive"},
		fields=["name", "posting_date", "paid_amount", "reference_no"],
		order_by="posting_date desc",
		limit=50,
	)
	return {
		"student": s.name,
		"student_name": s.student_name,
		"owing": owing(s.name),
		"invoices": [{**i, "posting_date": str(i.posting_date), "creditable": corrections.creditable(i.name)} for i in invoices],
		"payments": [{**p, "posting_date": str(p.posting_date), **corrections.source_of(p.name)} for p in payments],
	}


@frappe.whitelist(methods=["POST"])
def request_reversal(payment_entry: str, reason: str, reassign_to: str | None = None) -> dict:
	corrections.request_reversal(payment_entry, reason, reassign_to or None)
	return overview()


@frappe.whitelist(methods=["POST"])
def request_adjustment(student: str, kind: str, amount: float, reason: str, invoice: str | None = None, item: str | None = None) -> dict:
	corrections.request_adjustment(student, kind, flt(amount), reason, invoice or None, item or None)
	return overview()


@frappe.whitelist(methods=["POST"])
def request_arrangement(student: str, instalments: list | str, reason: str) -> dict:
	instalments = frappe.parse_json(instalments) if isinstance(instalments, str) else instalments
	corrections.request_arrangement(student, instalments, reason)
	return overview()


@frappe.whitelist(methods=["POST"])
def approve(doctype: str, name: str, note: str | None = None) -> dict:
	corrections.approve(doctype, name, note)
	return overview()


@frappe.whitelist(methods=["POST"])
def decline(doctype: str, name: str, note: str) -> dict:
	corrections.decline(doctype, name, note)
	return overview()


@frappe.whitelist(methods=["POST"])
def withdraw(doctype: str, name: str) -> dict:
	corrections.withdraw(doctype, name)
	return overview()


@frappe.whitelist(methods=["POST"])
def end_arrangement(name: str, note: str) -> dict:
	corrections.end_arrangement(name, note)
	return overview()
