"""The application fee (docs/architecture/online-applications.md 3.4).

- The amount depends on the applicant (local or international) and how they apply (online, or a paper form handed
  in at a campus), as the university sets it (Admission Settings).
- The account applicants pay into is the university's ERPNext Bank Account (fee_bank_account); the bank, number and
  branch shown to them come from it, so they are kept in one place.
- Applicants pay by EFT with their application number as the reference. Finance imports the bank statement into
  ERPNext as usual (Bank Transactions on the fee bank account); match_bank_transactions(), run hourly and on
  demand, finds application numbers in each deposit's description and reference, books the fee (Journal Entry:
  bank debit, Application Fees credit, on the campus cost center of the first choice), reconciles the statement
  line against it with ERPNext's own reconciliation, and marks the fee paid. A deposit below the fee, or for an
  application already settled, is left for Finance with a note on the application.
- Finance may waive the fee, with a reason (WAIVE_ROLES); admissions does not: it is a decision on money owed.
- Or online through DPO (educore.finance.online_payments), once ICT connects the university's DPO account.

The booking runs as a system action: it is the consequence of the bank statement, not of anyone's accounting rights.
"""

import re

import frappe
from frappe import _
from frappe.utils import flt, getdate, now_datetime, nowdate

from educore.admissions import application as rules
from educore.admissions import pathways
from educore.institution import money

#: An application number in free text, e.g. "EDU-APP-2026-00016" (Education's naming series); banks often drop
#: the hyphens. The university's own format: Institution Settings, application_number_pattern.
REFERENCE = re.compile(r"\b[A-Z][A-Z0-9]*-?APP-?\d{4}-?\d{3,}\b", re.IGNORECASE)


def is_international(doc) -> bool:
	return pathways.is_international(doc)


def fee_for(doc) -> float:
	"""By nationality (home, regional, international) and how the application came in (online, or a paper form
	handed in at a campus); none on a funding route that pays no application fee (educore.admissions.funding)"""
	from educore.admissions import funding

	if funding.fee_exempt(doc):
		return 0.0
	settings = rules.settings()
	paper = not doc.get("educore_applicant_user")
	where = funding.region(doc)
	if where == "home":
		return flt(settings.fee_paper_local if paper else settings.fee_namibian)
	international = flt(settings.fee_paper_international if paper else settings.fee_international)
	if where == "regional":
		regional = flt(settings.fee_paper_regional if paper else settings.fee_regional)
		return regional or international
	return international


def bank_details() -> dict:
	"""What applicants are shown to pay by EFT: the ERPNext Bank Account's bank, number and branch, with the
	company as the account holder"""
	account = rules.settings().fee_bank_account
	if not account:
		return {"bank_name": None, "account_name": None, "account_number": None, "branch_code": None}
	row = frappe.db.get_value("Bank Account", account, ["bank", "company", "bank_account_no", "branch_code", "iban"], as_dict=True) or {}
	return {
		"bank_name": row.get("bank"),
		"account_name": row.get("company"),
		"account_number": row.get("bank_account_no") or row.get("iban"),
		"branch_code": row.get("branch_code"),
	}


NOT_REQUIRED = "Not required"


def set_fee(doc):
	"""An online application's fee, while not settled: by nationality, or not required on a funding route that pays
	none (Admission Settings, Funding Route). Choosing such a route after all makes the fee due again."""
	from educore.admissions import funding

	if not doc.get("educore_applicant_user") or (doc.get("educore_fee_status") or "Unpaid") not in ("Unpaid", NOT_REQUIRED):
		return
	if funding.fee_exempt(doc):
		route = funding.route_of(doc)
		doc.educore_fee_status = NOT_REQUIRED
		doc.educore_fee_amount = 0
		doc.educore_fee_note = _("Funded by {0}: no application fee").format(route.name)
		return
	if doc.get("educore_fee_status") == NOT_REQUIRED:
		doc.educore_fee_note = None
	doc.educore_fee_status = "Unpaid"
	doc.educore_fee_amount = fee_for(doc)


def settled(doc) -> bool:
	return doc.get("educore_fee_status") in ("Paid", "Waived", NOT_REQUIRED)


# --- matching the bank statement -----------------------------------------------------------------------


def references_in(*texts) -> list[str]:
	from educore.finance.student_payments import numbers_in, pattern

	return numbers_in("Student Applicant", pattern("application_number_pattern", REFERENCE), *texts)


def match_bank_transactions() -> int:
	"""Scheduled hourly: settle applications whose number appears on an unallocated deposit"""
	settings = rules.settings()
	if not (settings.fee_bank_account and settings.fee_income_account):
		return 0
	from educore.finance.student_payments import book_each, unallocated_deposits

	def book(deposit):
		booked = False
		for reference in references_in(deposit.description, deposit.reference_number):
			if frappe.db.exists("Student Applicant", {"name": reference, "educore_applicant_user": ("is", "set")}):
				booked = record_payment(reference, deposit.name) or booked
		return booked

	from educore.finance.student_payments import pattern

	own = pattern("application_number_pattern", REFERENCE) is not REFERENCE
	accounts = [settings.fee_bank_account]
	matched = book_each(unallocated_deposits(limit=2000, bank_accounts=accounts) if own else unallocated_deposits(mentioning="APP", bank_accounts=accounts), book)
	# no commit here: a scheduled job and a web request each commit when they finish (and a test rolls back)
	return matched


def record_payment(applicant: str, bank_transaction: str) -> bool:
	from educore.finance.student_fees import _as_system

	with _as_system():
		return _record_payment(applicant, bank_transaction)


def _note(applicant: str, text: str):
	frappe.db.set_value("Student Applicant", applicant, "educore_fee_note", text, update_modified=False)


def book_fee(doc, fee: float, on, bank_gl: str, company: str, reference: str):
	"""The application fee as a submitted Journal Entry: bank_gl debit, Application Fees credit, on the campus cost
	center of the first choice. From the bank statement or from DPO."""
	from educore.finance.student_fees import ensure_fiscal_year

	cost_center = (
		frappe.db.get_value("Campus", doc.campus, "cost_center")
		if doc.get("campus")
		else frappe.get_cached_value("Company", company, "cost_center")
	)
	ensure_fiscal_year(on, company)
	entry = frappe.get_doc(
		{
			"doctype": "Journal Entry",
			"voucher_type": "Bank Entry",
			"company": company,
			"posting_date": getdate(on),
			"cheque_no": reference[:140],
			"cheque_date": getdate(on),
			"user_remark": _("Application fee {0}").format(doc.name),
			"accounts": [
				{"account": bank_gl, "debit_in_account_currency": fee, "cost_center": cost_center},
				{"account": rules.settings().fee_income_account, "credit_in_account_currency": fee, "cost_center": cost_center},
			],
		}
	)
	entry.insert(ignore_permissions=True)
	entry.submit()
	return entry


def _record_payment(applicant: str, bank_transaction: str) -> bool:
	from erpnext.accounts.doctype.bank_reconciliation_tool.bank_reconciliation_tool import _reconcile_vouchers

	doc = frappe.get_doc("Student Applicant", applicant)
	txn = frappe.get_doc("Bank Transaction", bank_transaction)
	if settled(doc):
		if doc.educore_fee_bank_transaction != txn.name:
			_note(applicant, _("A further deposit ({0}) carries this application's number: refund or reallocate it.").format(txn.name))
		return False
	fee = flt(doc.educore_fee_amount) or fee_for(doc)
	if flt(txn.unallocated_amount) < fee:
		_note(
			applicant,
			_("Bank line {0} has {1}, less than the fee of {2}: check it with Finance.").format(
				txn.name, money.fmt(txn.unallocated_amount), money.fmt(fee)
			),
		)
		return False

	bank_gl, company = frappe.db.get_value("Bank Account", rules.settings().fee_bank_account, ["account", "company"])
	entry = book_fee(doc, fee, txn.date, bank_gl, company, txn.reference_number or txn.name)
	_reconcile_vouchers(txn.name, [{"payment_doctype": "Journal Entry", "payment_name": entry.name, "amount": fee}])

	values = {
		"educore_fee_status": "Paid",
		"educore_fee_amount": fee,
		"educore_fee_paid_on": getdate(txn.date),
		"educore_fee_voucher": entry.name,
		"educore_fee_bank_transaction": txn.name,
		"educore_fee_note": None,
	}
	if flt(txn.unallocated_amount) > fee:
		values["educore_fee_note"] = _("{0} more than the fee was paid on {1}: refund or reallocate it.").format(
			money.fmt(flt(txn.unallocated_amount) - fee), txn.name
		)
	frappe.db.set_value("Student Applicant", applicant, values)
	doc.add_comment("Info", _("Application fee received: {0}, reconciled with {1}").format(entry.name, txn.name))
	return True


@frappe.whitelist(methods=["POST"])
def match_now() -> int:
	"""For Finance and the Registrar: match the bank statement without waiting for the hour"""
	frappe.only_for(("Accounts User", "Accounts Manager", "Registrar"))
	return match_bank_transactions()


# --- waivers -------------------------------------------------------------------------------------------


#: who may waive an application fee: finance, not admissions
WAIVE_ROLES = ("Bursar", "Finance Officer", "Student Fees Officer")


def waive(applicant: str, reason: str):
	if not set(frappe.get_roles()) & set(WAIVE_ROLES):
		frappe.throw(_("Only Finance waives an application fee"), frappe.PermissionError)
	doc = frappe.get_doc("Student Applicant", applicant)
	if settled(doc):
		frappe.throw(_("The fee is already {0}").format(doc.educore_fee_status.lower()))
	if not (reason or "").strip():
		frappe.throw(_("Give the reason for waiving the fee"))
	frappe.db.set_value(
		"Student Applicant",
		applicant,
		{
			"educore_fee_status": "Waived",
			"educore_fee_note": _("Waived by {0} on {1}: {2}").format(
				frappe.session.user, now_datetime().strftime("%d-%m-%Y"), reason.strip()
			),
		},
	)
	doc.add_comment("Info", _("Application fee waived: {0}").format(reason.strip()))


def confirm_receipt(applicant: str):
	"""Finance confirms the cashier's receipt written on a paper application: the fee is paid. Not by the person who
	captured the form, so a receipt number alone never settles a fee."""
	if not set(frappe.get_roles()) & set(WAIVE_ROLES):
		frappe.throw(_("Only Finance confirms a cashier's receipt"), frappe.PermissionError)
	doc = frappe.get_doc("Student Applicant", applicant)
	if settled(doc):
		frappe.throw(_("The fee is already {0}").format(doc.educore_fee_status.lower()))
	receipt = doc.get("educore_fee_receipt")
	if not receipt:
		frappe.throw(_("There is no cashier's receipt on this application to confirm"))
	if doc.owner == frappe.session.user:
		frappe.throw(_("Someone else confirms the receipt on an application you captured"), frappe.PermissionError)
	frappe.db.set_value(
		"Student Applicant",
		applicant,
		{
			"educore_fee_status": "Paid",
			"educore_fee_paid_on": nowdate(),
			"educore_fee_note": _("Cashier receipt {0}, confirmed by {1} on {2}").format(
				receipt, frappe.session.user, now_datetime().strftime("%d-%m-%Y")
			),
		},
	)
	doc.add_comment("Info", _("Application fee paid: cashier receipt {0} confirmed by Finance").format(receipt))
