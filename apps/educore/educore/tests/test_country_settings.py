"""What used to be fixed for Namibia, now the university's (educore.institution.money, .framework)"""

import frappe
from frappe.tests import IntegrationTestCase

from educore.institution import framework, money

SETTINGS = "Institution Settings"


class TestCountrySettings(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.savepoint("country_test")

	def tearDown(self):
		frappe.db.rollback(save_point="country_test")
		frappe.clear_cache()

	def test_amounts_in_the_companys_currency(self):
		self.assertEqual(money.currency(), frappe.get_cached_value("Company", frappe.defaults.get_global_default("company"), "default_currency"))
		if money.currency() == "NAD":
			self.assertEqual(money.fmt(1200), "N$ 1,200.00")
			self.assertEqual(money.heading("Owing"), "Owing (N$)")

	def test_the_framework_regulators_and_signatories_are_settings(self):
		self.assertEqual(framework.as_dict(), {"name": "NQF", "top": 10})
		self.assertIn("nqa", framework.regulator("qualifications_regulator"))
		frappe.db.set_single_value(SETTINGS, {"framework_name": "NCQF", "framework_top_level": 10, "qualifications_regulator": "BQA, qualifications authority", "certificate_signatories": "Chancellor\nRegistrar"})
		frappe.clear_document_cache(SETTINGS)
		self.assertEqual(framework.name(), "NCQF")
		self.assertEqual(framework.regulator("qualifications_regulator"), ("bqa", "qualifications authority"))
		self.assertEqual(framework.signatories(), ["Chancellor", "Registrar"])
