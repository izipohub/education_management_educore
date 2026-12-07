"""Management dashboards (educore.api.v1.management) and Excel export (educore.api.v1.export): each leader sees the
dashboards of their office for their own campuses and faculty; rates are worked out from their parts; exported
cells are written as amounts, dates, percentages and numbers, the rest as text"""

import datetime
from io import BytesIO

import frappe
from frappe.tests import IntegrationTestCase

from educore.api.v1 import export, management

D = "@educore.localhost"


class TestManagement(IntegrationTestCase):
	def setUp(self):
		if not frappe.db.exists("User", "vice-chancellor" + D):
			self.skipTest("run the demo first")

	def tearDown(self):
		frappe.set_user("Administrator")

	def test_each_leader_sees_their_dashboards_in_their_scope(self):
		frappe.set_user("vice-chancellor" + D)
		self.assertEqual(management.overview()["sections"], ["enrolment", "results", "fees", "staff"])
		self.assertEqual(len(management.fees()["campuses"]), 3)
		self.assertIn(management.CENTRAL, management.staff()["campuses"])

		frappe.set_user("campus-director.osh" + D)
		page = management.results()
		self.assertEqual(page["campuses"], ["Oshakati Campus"])
		self.assertTrue(all(r["campus"] == "Oshakati Campus" for r in page["tables"][0]["rows"]))
		self.assertNotIn(management.CENTRAL, management.staff()["campuses"])

		frappe.set_user("head-of-department.accf" + D)
		self.assertEqual(management.overview()["sections"], ["results"])
		self.assertRaises(frappe.PermissionError, management.fees)
		courses = [r["course"] for r in management.results()["tables"][0]["rows"]]
		self.assertTrue(courses and all(c.startswith("ACC") for c in courses))

		frappe.set_user("bursar" + D)
		self.assertEqual(management.overview()["sections"], ["fees"])
		frappe.set_user("hr-manager" + D)
		self.assertIn("Staff cost", [m["label"] for m in management.staff()["measures"]])
		frappe.set_user("hr-officer.whk" + D)
		page = management.staff()
		self.assertNotIn("Staff cost", [m["label"] for m in page["measures"]])  # the HR Manager's, not every HR officer's
		self.assertEqual(page["campuses"], ["Windhoek Campus"])

		frappe.set_user("registry-officer.whk" + D)
		self.assertRaises(frappe.PermissionError, management.overview)

	def test_rates_are_worked_out_not_added(self):
		frappe.set_user("vice-chancellor" + D)
		page = management.fees()
		by = {m["label"]: m for m in page["measures"]}
		invoiced, collected, rate = by["Invoiced"], by["Collected"], by["Collected of invoiced"]
		self.assertAlmostEqual(rate["total"], round(100 * collected["total"] / invoiced["total"], 1))
		self.assertNotAlmostEqual(rate["total"], sum(v or 0 for v in rate["values"].values()))
		# the ageing adds up to what is owed now
		buckets = ("Not yet due", "Overdue up to 30 days", "Overdue 31 to 90 days", "Overdue more than 90 days", "In credit")
		self.assertAlmostEqual(sum(by[b]["total"] for b in buckets), by["Owed"]["total"], places=2)

		results = {m["label"]: m for m in management.results()["measures"]}
		self.assertIsNone(results["Pass rate"]["last"])  # no results the year before: no comparison, not zero

	def test_the_same_date_last_year(self):
		frappe.set_user("registrar" + D)
		page = management.enrolment("2027")
		applications = next(m for m in page["measures"] if m["label"] == "Applications")
		self.assertEqual(page["last_as_of"][:4], str(int(page["as_of"][:4]) - 1))
		self.assertIsNotNone(applications["last"])
		if applications["last"]:
			self.assertEqual(applications["change"], round(100 * (applications["total"] - applications["last"]) / applications["last"], 1))

	def test_exported_cells_keep_their_kind(self):
		self.assertEqual(export.cell("N$ 1,234.50"), (1234.5, "money"))
		self.assertEqual(export.cell("-N$ 31,500.00"), (-31500.0, "money"))
		self.assertEqual(export.cell("87.5%"), (0.875, "percent"))
		self.assertEqual(export.cell("07-12-2026"), (datetime.date(2026, 12, 7), "date"))
		self.assertEqual(export.cell("07-12-2026 17:30"), (datetime.datetime(2026, 12, 7, 17, 30), "datetime"))
		self.assertEqual(export.cell("1,250"), (1250, "number"))
		self.assertEqual(export.cell("—"), (None, None))
		for text in ("0012", "+264 81 555 0142", "EDU-STU-2026-00001", "CMP1521 Computer Systems", "31-02-2026"):
			self.assertEqual(export.cell(text), (text, None))

		import openpyxl

		book = openpyxl.load_workbook(
			BytesIO(export.workbook([{"name": "Fees: 2026", "columns": ["Campus", "Owed", ""], "rows": [["Windhoek", "N$ 35,500.00"]]}, {"name": "Fees: 2026", "columns": ["A"], "rows": []}]))
		)
		self.assertEqual(book.sheetnames, ["Fees  2026", "Fees  2026 (2)"])
		self.assertEqual(book.worksheets[0]["B2"].value, 35500)
