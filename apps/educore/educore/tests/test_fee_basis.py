"""Tuition per year, per credit or per module, as each university sets it on its fee structures, and what a course
change costs or gives back (educore.finance.fee_basis)"""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from educore.finance import fee_basis
from educore.finance.student_fees import fee_structure_for

CREDITS = {"PRG": 12, "MTH": 16, "NET": 8}


def _structure(basis, rate=100, repeat_rate=0):
	return frappe._dict(
		educore_fee_basis=basis, educore_unit_rate=rate, educore_repeat_rate=repeat_rate, educore_tuition_category="Tuition Fee", total_amount=500
	)


class TestPricingCourses(IntegrationTestCase):
	def _priced(self, structure, courses, results=None):
		with (
			patch("educore.registration.rules.credits", lambda course, student=None, program=None: CREDITS[course]),
			patch("educore.registration.rules.results_by_course", lambda student: results or {}),
		):
			return fee_basis.priced(structure, "STU", "PROG", courses), fee_basis.tuition_lines(structure, "STU", "PROG", courses)

	def test_per_credit_the_tuition_is_the_rate_times_the_credits(self):
		priced, lines = self._priced(_structure(fee_basis.PER_CREDIT, 100), ["PRG", "MTH"])
		self.assertEqual(sum(p["amount"] for p in priced), 2800)
		self.assertEqual([(line["qty"], line["rate"]) for line in lines], [(28, 100)])
		self.assertEqual(lines[0]["description"], "Tuition Fee, 28 credits")

	def test_per_module_each_course_costs_the_same(self):
		priced, lines = self._priced(_structure(fee_basis.PER_MODULE, 900), ["PRG", "MTH", "NET"])
		self.assertEqual(sum(p["amount"] for p in priced), 2700)
		self.assertEqual([(line["qty"], line["rate"]) for line in lines], [(3, 900)])

	def test_a_repeated_module_has_its_own_rate_where_the_university_sets_one(self):
		results = {"MTH": "Fail", "PRG": "Pass"}
		priced, lines = self._priced(_structure(fee_basis.PER_CREDIT, 100, 60), ["MTH", "NET"], results)
		self.assertEqual({p["course"]: p["amount"] for p in priced}, {"MTH": 960, "NET": 800})
		self.assertEqual(sorted((line["qty"], line["rate"]) for line in lines), [(8, 100), (16, 60)])
		# no repeat rate: a repeat costs what a first attempt does
		priced, _ = self._priced(_structure(fee_basis.PER_CREDIT, 100), ["MTH"], results)
		self.assertEqual(priced[0]["amount"], 1600)

	def test_per_year_the_fee_lines_are_the_fees(self):
		self.assertFalse(fee_basis.per_course(_structure(fee_basis.PER_YEAR)))
		self.assertFalse(fee_basis.per_course(frappe._dict()))


class TestFeeStructureBasis(IntegrationTestCase):
	def setUp(self):
		if not fee_structure_for("BCS-OSH-FT", "2026"):
			self.skipTest("run the demo university (with fees) first")

	def _structure(self, **extra):
		return frappe.get_doc(
			{
				"doctype": "Fee Structure",
				"educore_programme_offering": "BCS-OSH-FT",
				"academic_year": "2027",
				"components": [{"fees_category": "Registration Fee", "amount": 500}],
				**extra,
			}
		)

	def test_fees_per_credit_need_a_rate_and_leave_the_tuition_out_of_the_lines(self):
		self.assertRaises(frappe.ValidationError, self._structure(educore_fee_basis=fee_basis.PER_CREDIT).insert, ignore_permissions=True)
		with_tuition = self._structure(educore_fee_basis=fee_basis.PER_CREDIT, educore_unit_rate=150)
		with_tuition.append("components", {"fees_category": "Tuition Fee", "amount": 1000})
		self.assertRaises(frappe.ValidationError, with_tuition.insert, ignore_permissions=True)
		doc = self._structure(educore_fee_basis=fee_basis.PER_CREDIT, educore_unit_rate=150).insert(ignore_permissions=True)
		self.assertEqual(doc.educore_tuition_category, "Tuition Fee")

	def test_the_estimate_before_registering_adds_the_tuition_for_the_courses(self):
		doc = self._structure(educore_fee_basis=fee_basis.PER_MODULE, educore_unit_rate=1000).insert(ignore_permissions=True)
		student = frappe.db.get_value("Program Enrollment", {"educore_programme_offering": "BCS-OSH-FT", "docstatus": 1}, "student")
		if not student:
			self.skipTest("no student on the offering")
		fees = fee_basis.estimate(doc.name, student, "2027")
		self.assertGreaterEqual(fees, 500)
		self.assertEqual((fees - 500) % 1000, 0)
		# without a student: the lines charged once
		self.assertEqual(fee_basis.estimate(doc.name, None, "2027"), 500)
