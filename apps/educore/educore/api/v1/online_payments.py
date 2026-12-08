"""Paying online through DPO (educore.finance.online_payments): a student towards their fees, an applicant their
application fee, and what happened when they come back from DPO's page."""

import frappe
from frappe import _
from frappe.utils import flt

from educore.finance import online_payments as dpo


def _signed_in() -> str:
	if frappe.session.user == "Guest":
		frappe.throw(_("Sign in"), frappe.PermissionError)
	return frappe.session.user


@frappe.whitelist(methods=["POST"])
def pay_fees(amount: float) -> dict:
	"""The signed-in student pays towards their fees"""
	user = _signed_in()
	student = frappe.db.get_value("Student", {"user": user})
	if not student:
		frappe.throw(_("Only a student pays fees here"), frappe.PermissionError)
	return dpo.start(dpo.FEES, flt(amount), user, student=student)


@frappe.whitelist(methods=["POST"])
def pay_application_fee(applicant: str) -> dict:
	"""The applicant pays their own application's fee"""
	from educore.admissions import fees

	user = _signed_in()
	doc = frappe.get_doc("Student Applicant", applicant)
	if doc.get("educore_applicant_user") != user:
		frappe.throw(_("This is not your application"), frappe.PermissionError)
	if fees.settled(doc) or flt(doc.get("educore_fee_amount")) <= 0:
		frappe.throw(_("There is no application fee to pay"))
	return dpo.start(dpo.APPLICATION, flt(doc.educore_fee_amount), user, applicant=applicant)


@frappe.whitelist(methods=["POST"])
def result(ref: str) -> dict:
	"""Back from DPO's page: asks DPO (never trusts the return address) and says what happened"""
	user = _signed_in()
	row = frappe.db.get_value(dpo.DOCTYPE, ref, ["name", "started_by", "purpose", "amount", "status"], as_dict=True)
	if not row or row.started_by != user:
		frappe.throw(_("This payment is not yours"), frappe.PermissionError)
	status = dpo.check(ref) if row.status == dpo.STARTED else row.status
	return {
		"name": row.name,
		"purpose": row.purpose,
		"amount": row.amount,
		"status": status,
		"back": "/application" if row.purpose == dpo.APPLICATION else "/my-studies/fees",
	}
