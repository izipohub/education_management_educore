"""Returns and claims (educore.institution.returns): the sponsor claim with progress, the NQA and NTA returns; only
the office that submits each makes it; its columns are the office's to change; identity numbers stay text"""

import csv
import io

import frappe
from frappe.tests import IntegrationTestCase
from openpyxl import load_workbook

from educore.api.v1 import returns as api
from educore.institution import returns as ret

D = "@educore.localhost"
BURSAR = "bursar" + D
QA = "quality-assurance-officer" + D
STUDENT = "student1.whk" + D
YEAR = "2026"


class TestReturns(IntegrationTestCase):
	def setUp(self):
		self.sponsorship = frappe.db.get_value("Sponsorship", {"academic_year": YEAR, "status": "Invoiced"}, ["sponsor", "student"], as_dict=True)
		if not self.sponsorship:
			self.skipTest("run the demo setup first")
		frappe.set_user("Administrator")
		frappe.db.savepoint("returns_test")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="returns_test")

	def test_each_office_makes_its_own(self):
		frappe.set_user(BURSAR)
		self.assertEqual([r["key"] for r in api.reports()["reports"]], ["sponsor_claim"])
		self.assertRaises(frappe.PermissionError, api.preview, "nqa_return", YEAR)
		frappe.set_user(QA)
		self.assertEqual({r["key"] for r in api.reports()["reports"]}, {"nqa_return", "nta_return"})
		frappe.set_user(STUDENT)
		self.assertRaises(frappe.PermissionError, api.reports)

	def test_the_sponsor_claim_lists_its_students_with_progress(self):
		frappe.set_user(BURSAR)
		data = api.preview("sponsor_claim", YEAR, self.sponsorship.sponsor)
		headings = [c["heading"] for c in data["columns"]]
		self.assertIn("Credits passed", headings)
		self.assertEqual(data["total"], 1)
		self.assertEqual(data["rows"][0][headings.index("Student number")], self.sponsorship.student)
		self.assertRaises(frappe.ValidationError, api.preview, "sponsor_claim", YEAR, None)

	def test_columns_are_the_offices_and_ids_stay_text(self):
		frappe.set_user(BURSAR)
		api.save_layout("sponsor_claim", [{"field": "national_id", "heading": "ID number"}, {"field": "student_number"}, {"field": "made_up"}])
		self.assertEqual([c["heading"] for c in ret.layout("sponsor_claim")], ["ID number", "Student number"])
		frappe.db.set_value("Student", self.sponsorship.student, "educore_national_id", "00010100123")
		cols, data = ret.table("sponsor_claim", YEAR, self.sponsorship.sponsor)
		sheet = load_workbook(io.BytesIO(ret.as_xlsx("Claim", cols, data))).active
		self.assertEqual(sheet.cell(2, 1).value, "00010100123")  # leading zeros kept
		rows = list(csv.reader(io.StringIO(ret.as_csv(cols, data).decode("utf-8-sig"))))
		self.assertEqual(rows[0], ["ID number", "Student number"])
		api.reset_layout("sponsor_claim")
		self.assertEqual(len(ret.layout("sponsor_claim")), len(ret.REPORTS["sponsor_claim"]["default"]))

	def test_the_nqa_return_counts_by_programme(self):
		frappe.set_user(QA)
		cols, data = ret.table("nqa_return", YEAR)
		fields = [c["field"] for c in cols]
		enrolled = sum(r[fields.index("enrolled")] for r in data)
		# counted on the census date: registered by then and not left before it
		census = ret.census_date(YEAR)
		counted = {
			(e.student, e.program)
			for e in frappe.get_all("Program Enrollment", filters={"academic_year": YEAR, "docstatus": 1, "enrollment_date": ("<=", census)}, fields=["student", "program"])
			if not ((left := frappe.db.get_value("Student", e.student, "educore_left_on")) and left < census)
		}
		self.assertEqual(enrolled, len(counted))
		for row in ret.rows("nqa_return", YEAR):
			# the gender columns add up to the total, other or not stated included
			self.assertEqual(row["enrolled_women"] + row["enrolled_men"] + row["enrolled_other"], row["enrolled"])
			self.assertEqual(row["census_date"], census)
		for r in data:
			self.assertLessEqual(r[fields.index("new_entrants")], r[fields.index("enrolled")])
		self.assertTrue(any(r[fields.index("accreditation_reference")] for r in data))

	def test_the_nta_return_only_has_nta_programmes(self):
		frappe.set_user(QA)
		self.assertEqual(ret.table("nta_return", YEAR)[1], [])  # the demo has no NTA-accredited programme
		program = frappe.db.get_value("Program Enrollment", {"academic_year": YEAR, "docstatus": 1}, "program")
		frappe.get_doc({"doctype": "Programme Accreditation", "programme": program, "body": "Namibia Training Authority", "status": "Accredited", "reference": "NTA-123", "valid_from": "2025-01-01", "valid_until": "2030-12-31", "nqf_level": 5}).insert(ignore_permissions=True)
		cols, data = ret.table("nta_return", YEAR)
		self.assertTrue(data)
		self.assertTrue(all(r[[c["field"] for c in cols].index("accreditation_reference")] == "NTA-123" for r in data))
