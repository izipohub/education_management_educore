"""Tax on what the university invoices (educore.finance.taxes, Institution Settings fee_sales_taxes): none unless a
template is chosen; then on each invoice, and a credit note takes it back with the lines"""

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import flt

from educore.finance import charges, student_fees

SETTINGS = "Institution Settings"


class TestFeeTax(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.student = frappe.db.get_value("Student", {"enabled": 1, "campus": ("is", "set")}, "name")
		if not self.student:
			self.skipTest("run the demo setup first")
		self.campus = frappe.db.get_value("Student", self.student, "campus")
		self.company = frappe.db.get_value("Campus", self.campus, "company") or frappe.defaults.get_global_default("company")
		frappe.db.savepoint("fee_tax_test")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="fee_tax_test")

	def _vat(self) -> str:
		abbr = frappe.get_cached_value("Company", self.company, "abbr")
		parent = frappe.db.get_value("Account", {"company": self.company, "is_group": 1, "root_type": "Liability"}, "name", order_by="lft desc")
		account = frappe.get_doc(
			{"doctype": "Account", "account_name": "Test VAT", "company": self.company, "parent_account": parent, "account_type": "Tax", "tax_rate": 15}
		).insert(ignore_permissions=True, ignore_if_duplicate=True)
		return frappe.get_doc(
			{
				"doctype": "Sales Taxes and Charges Template",
				"title": f"Test VAT {abbr}",
				"company": self.company,
				"taxes": [{"charge_type": "On Net Total", "account_head": account.name, "description": "VAT", "rate": 15}],
			}
		).insert(ignore_permissions=True).name

	def test_no_template_no_tax(self):
		name = charges.invoice(self.student, self.campus, "Service Fee", "Test charge", 100, "Test")
		self.assertEqual(flt(frappe.db.get_value("Sales Invoice", name, "total_taxes_and_charges")), 0)

	def test_the_template_taxes_the_invoice_and_a_credit_note_takes_it_back(self):
		frappe.db.set_single_value(SETTINGS, "fee_sales_taxes", self._vat())
		name = charges.invoice(self.student, self.campus, "Service Fee", "Test charge", 100, "Test")
		invoice = frappe.get_doc("Sales Invoice", name)
		self.assertEqual(flt(invoice.total_taxes_and_charges), 15)
		self.assertEqual(flt(invoice.grand_total), 115)
		note = frappe.get_doc("Sales Invoice", student_fees.credit_note(invoice, [(invoice.items[0], 40)], "Test credit"))
		self.assertEqual(flt(note.total_taxes_and_charges), -6)
		self.assertEqual(flt(frappe.db.get_value("Sales Invoice", name, "outstanding_amount")), 69)

	def test_a_template_of_another_company_is_not_used(self):
		from educore.finance import taxes

		frappe.db.set_single_value(SETTINGS, "fee_sales_taxes", self._vat())
		self.assertIsNone(taxes.template_for("Not A Company"))
