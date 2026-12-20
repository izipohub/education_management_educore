"""The financial year (educore.finance.financial_year): its start month is the university's own setting, years are
named by the calendar year they start in, and ERPNext Fiscal Years are made only where none covers those months"""

import frappe
from frappe.tests import IntegrationTestCase

from educore.finance import financial_year

SETTINGS = "Institution Settings"


class TestFinancialYear(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.savepoint("financial_year_test")

	def tearDown(self):
		frappe.db.rollback(save_point="financial_year_test")
		frappe.clear_document_cache(SETTINGS, SETTINGS)

	def _start(self, month: str):
		frappe.db.set_single_value(SETTINGS, "financial_year_start", month)

	def test_a_january_year_is_the_calendar_year(self):
		self._start("January")
		self.assertEqual(financial_year.year_of("2026-01-01"), 2026)
		self.assertEqual(financial_year.year_of("2026-12-31"), 2026)
		self.assertEqual(financial_year.label(2026), "2026")
		self.assertEqual([str(d) for d in financial_year.bounds(2026)], ["2026-01-01", "2026-12-31"])

	def test_an_april_year_runs_across_two_calendar_years(self):
		self._start("April")
		self.assertEqual(financial_year.year_of("2026-03-31"), 2025)
		self.assertEqual(financial_year.year_of("2026-04-01"), 2026)
		self.assertEqual(financial_year.label(2026), "2026-2027")
		self.assertEqual([str(d) for d in financial_year.bounds(2026)], ["2026-04-01", "2027-03-31"])
		self.assertEqual(str(financial_year.bounds(2027)[1]), "2028-03-31")  # a leap year ends on the right day

	def test_a_fiscal_year_is_not_made_where_one_covers_those_months(self):
		self._start("July")
		frappe.get_doc({"doctype": "Fiscal Year", "year": "Test FY 2040", "year_start_date": "2040-01-01", "year_end_date": "2040-12-31"}).insert()
		before = frappe.db.count("Fiscal Year")
		self.assertEqual(financial_year.ensure(2040), "Test FY 2040")  # July 2040 to June 2041 overlaps it
		self.assertEqual(frappe.db.count("Fiscal Year"), before)

	def test_a_missing_fiscal_year_is_made_from_the_setting(self):
		self._start("July")
		name = financial_year.ensure(2045)
		self.assertEqual(name, "2045-2046")
		start, end = frappe.db.get_value("Fiscal Year", name, ["year_start_date", "year_end_date"])
		self.assertEqual((str(start), str(end)), ("2045-07-01", "2046-06-30"))
		self.assertEqual(financial_year.ensure(2045), name)  # once only
