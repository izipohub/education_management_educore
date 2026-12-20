"""Money a student or sponsor paid ahead, set against the invoices that come after it.

A deposit is paid before the year is invoiced, and an overpayment is left over once every invoice is paid. Both
stay on the account as an advance, and a credit note can leave an invoice in credit. ERPNext keeps the ledger right,
but it does not set that money against a later invoice by itself, so the invoice shows as owing in full: the portal
says the fees are overdue, clearance and transcripts refuse a student who is in credit, and the next registration
counts the same money as both a debt and a deposit.

allocate() sets every open advance and credit of one customer against their open invoices, oldest first, with
ERPNext's own Payment Reconciliation. It runs when a student's year, a one-off charge or a sponsor's bill is
invoiced, and once a day for any account where both are still open. A sponsor that pays by remittance is left alone:
its money waits for Finance to set it against the students it names (educore.finance.remittance). Finance can turn it off (Institution Settings,
fees office) where it reconciles in Desk by hand.
"""

import frappe
from frappe.utils import getdate

from educore.institution import rules

SETTING = "allocate_credit_to_new_invoices"


def allocate(customer: str | None, company: str | None) -> int:
	"""Set the customer's open advances and credits against their open invoices, oldest first. Answers how many
	allocations were made. A failure is logged, never raised: an invoice is not refused because its customer's
	credit could not be set against it, and Finance can still reconcile it in Desk."""
	if not customer or not company or not rules.on(SETTING):
		return 0
	from educore.finance import remittance
	from educore.finance.student_fees import _as_system

	if remittance.customer_waits(customer):
		return 0  # a sponsor paying by remittance: Finance sets its money against the students it names

	savepoint = "educore_allocate_advances"
	frappe.db.savepoint(savepoint)
	try:
		with _as_system():
			return _reconcile(customer, company)
	except Exception:
		frappe.db.rollback(save_point=savepoint)
		frappe.log_error(title=f"Could not set {customer}'s credit against their invoices")
		return 0


def _reconcile(customer: str, company: str) -> int:
	from erpnext.accounts.party import get_party_account

	pr = frappe.new_doc("Payment Reconciliation")
	pr.update(
		{
			"company": company,
			"party_type": "Customer",
			"party": customer,
			"receivable_payable_account": get_party_account("Customer", customer, company),
			# every open invoice and payment, not ERPNext's first 50 of each (a sponsor can have hundreds)
			"invoice_limit": 0,
			"payment_limit": 0,
		}
	)
	pr.get_unreconciled_entries()
	if not pr.get("invoices") or not pr.get("payments"):
		return 0
	invoices = sorted((row.as_dict() for row in pr.invoices), key=lambda r: (getdate(r.invoice_date), r.invoice_number))
	payments = sorted((row.as_dict() for row in pr.payments), key=lambda r: (getdate(r.posting_date), r.reference_name))
	pr.allocate_entries({"invoices": invoices, "payments": payments})
	if not pr.get("allocation"):
		return 0
	made = len(pr.allocation)
	muted = frappe.flags.mute_messages
	frappe.flags.mute_messages = True  # no "Successfully Reconciled" on the registry officer's screen
	try:
		pr.reconcile()
	finally:
		frappe.flags.mute_messages = muted
	return made


def open_accounts() -> list[tuple[str, str]]:
	"""Customers (students and sponsors) with money ahead and an invoice still owing, in the same company"""
	return frappe.db.sql(
		"""select distinct si.customer, si.company from `tabSales Invoice` si
		where si.docstatus = 1 and si.outstanding_amount > 0
		and (
			exists (
				select 1 from `tabPayment Entry` pe
				where pe.docstatus = 1 and pe.payment_type = 'Receive' and pe.party_type = 'Customer'
				and pe.party = si.customer and pe.company = si.company and pe.unallocated_amount > 0
			)
			or exists (
				select 1 from `tabSales Invoice` credit
				where credit.docstatus = 1 and credit.customer = si.customer and credit.company = si.company
				and credit.outstanding_amount < 0
			)
		)
		and (
			exists (select 1 from `tabStudent` s where s.customer = si.customer)
			or exists (select 1 from `tabSponsor` sp where sp.customer = si.customer)
		)"""
	)


def daily():
	"""Every account where money ahead and an invoice owing are both still open, one at a time"""
	if not rules.on(SETTING):
		return
	for customer, company in open_accounts():
		allocate(customer, company)
		frappe.db.commit()  # each account on its own: one that fails leaves the others done
