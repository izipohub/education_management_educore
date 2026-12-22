"""Tax on what the university invoices (Institution Settings fee_sales_taxes): none by default.

A Sales Taxes and Charges Template there (for example VAT) is added to student, sponsor and service invoices of its
company; each fee category's item may carry its own Item Tax Template (exempt tuition, taxed residence), which
ERPNext applies line by line. A credit note copies the tax of the invoice it reduces, so the tax goes down with it.
"""

import frappe

from educore.institution import rules


def template_for(company: str) -> str | None:
	name = rules.text("fee_sales_taxes")
	if not name or frappe.db.get_value("Sales Taxes and Charges Template", name, "company") != company:
		return None
	return name


def apply(invoice, against=None) -> None:
	"""Before the invoice is saved: the university's tax template, or the taxes of the invoice it reduces"""
	if invoice.get("taxes"):
		return
	if against is not None:
		if not against.get("taxes"):
			return
		invoice.taxes_and_charges = against.get("taxes_and_charges")
		for row in against.taxes:
			invoice.append("taxes", {k: row.get(k) for k in ("charge_type", "account_head", "description", "rate", "cost_center", "included_in_print_rate")})
		return
	name = template_for(invoice.company)
	if not name:
		return
	from erpnext.controllers.accounts_controller import get_taxes_and_charges

	invoice.taxes_and_charges = name
	for row in get_taxes_and_charges("Sales Taxes and Charges Template", name) or []:
		invoice.append("taxes", row)
