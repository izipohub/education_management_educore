"""Fee refunds, for Finance: paying back a student's credit balance (educore.finance.refunds). Finance asks from the
student's clearance page; the holder of the "fee_refund" approval (the Bursar by default) approves or rejects, and an
approval leaves a draft payment in ERPNext for Finance to complete and submit."""

import frappe
from frappe import _
from frappe.utils import get_fullname

from educore.access import approvals
from educore.api.v1.clearance import _in_scope
from educore.finance import refunds

#: who asks for refunds (the approval matrix's "fee_refund" decides them, the Bursar by default)
REFUND_ROLES = ("Bursar", "Finance Officer", "Student Fees Officer")
FIELDS = [
	"name", "student", "student_name", "campus", "amount", "reason", "status", "payment_entry", "requested_by", "requested_on",
	"decided_by", "decided_on", "decision_note",
]


def _require():
	if not set(frappe.get_roles()) & {*REFUND_ROLES, *approvals.holders("fee_refund")}:
		frappe.throw(_("Fee refunds are Finance's"), frappe.PermissionError)


def _row(r) -> dict:
	return {
		**r,
		"requested_on": str(r.requested_on) if r.requested_on else None,
		"decided_on": str(r.decided_on) if r.decided_on else None,
		"can_decide": r.status == refunds.REQUESTED and approvals.can("fee_refund") and r.requested_by != frappe.session.user,
		"requested_by_name": get_fullname(r.requested_by) if r.requested_by else None,
		"decided_by_name": get_fullname(r.decided_by) if r.decided_by else None,
	}


def _get(name: str) -> dict:
	return _row(frappe.db.get_value(refunds.DOCTYPE, name, FIELDS, as_dict=True))


def of_student(student: str) -> list[dict]:
	return [_row(r) for r in frappe.get_all(refunds.DOCTYPE, filters={"student": student}, fields=FIELDS, order_by="creation desc")]


@frappe.whitelist(methods=["GET"])
def refunds_list() -> dict:
	"""Every refund of the user's campuses, newest first"""
	from educore.access.scope import campuses

	_require()
	rows = frappe.get_all(refunds.DOCTYPE, filters={"campus": ("in", list(campuses()) or [""])}, fields=FIELDS, order_by="creation desc", limit=0)
	return {"rows": [_row(r) for r in rows], "can_decide": approvals.can("fee_refund")}


def _scoped(name: str):
	student = frappe.db.get_value(refunds.DOCTYPE, name, "student")
	if not student:
		frappe.throw(_("Unknown refund {0}").format(name))
	_in_scope(student)


@frappe.whitelist(methods=["POST"])
def request(student_id: str, amount: float, reason: str) -> dict:
	_require()
	_in_scope(student_id)
	return _get(refunds.request(student_id, amount, reason))


@frappe.whitelist(methods=["POST"])
def approve(name: str, note: str | None = None) -> dict:
	_require()
	_scoped(name)
	refunds.approve(name, note)
	return _get(name)


@frappe.whitelist(methods=["POST"])
def reject(name: str, note: str) -> dict:
	_require()
	_scoped(name)
	refunds.reject(name, note)
	return _get(name)
