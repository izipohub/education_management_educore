"""The classification of an award and the GPA, as each university sets them: the measure, the years and
attempts that count, the classes and the grade points (educore.academics.classification), and the Registrar's
rules for them (educore.api.v1.examinations.save_rules)"""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from educore.academics import classification, results
from educore.api.v1 import examinations as api

PROGRAM = "Test Programme"
CURRICULUM = [
	{"course": "Y1-A", "credits": 10, "year": 1},
	{"course": "Y1-B", "credits": 10, "year": 1},
	{"course": "Y3-A", "credits": 20, "year": 3},
]


def _attempt(course, mark, grade, result=results.PASS, year="2025-26"):
	return frappe._dict(course=course, academic_year=year, final_mark=mark, grade=grade, result=result)


def _rules(**over):
	r = {
		"measure": classification.AVERAGE,
		"years": classification.ALL_YEARS,
		"counts_fails": False,
		"bands": [("With distinction", 75.0), ("With merit", 65.0), ("Pass", 0.0)],
		"points": {"A": 4.0, "B": 3.0, "C": 2.0, "E": 0.0},
	}
	r.update(over)
	return r


class TestWorkingOutTheAward(IntegrationTestCase):
	"""The arithmetic, on a made-up curriculum and results"""

	def _work_out(self, attempts, **rules):
		with (
			patch.object(classification, "rules", lambda: _rules(**rules)),
			patch.object(classification, "_attempts", lambda student: attempts),
			patch("educore.registration.rules.curriculum", lambda program, student=None: CURRICULUM),
		):
			return classification.work_out("STU-TEST", PROGRAM)

	def test_the_average_is_weighted_by_credits_and_classified_by_its_band(self):
		award = self._work_out([_attempt("Y1-A", 60, "C"), _attempt("Y1-B", 70, "B"), _attempt("Y3-A", 80, "A")])
		# (60*10 + 70*10 + 80*20) / 40
		self.assertEqual(award["average"], 72.5)
		self.assertEqual(award["classification"], "With merit")
		self.assertEqual(award["credits_counted"], 40)
		self.assertEqual(classification.describe(award), "With merit (average 72.5)")

	def test_by_gpa_the_grade_points_decide(self):
		award = self._work_out(
			[_attempt("Y1-A", 60, "C"), _attempt("Y1-B", 70, "B"), _attempt("Y3-A", 80, "A")],
			measure=classification.GPA,
			bands=[("First class", 3.5), ("Second class", 2.5), ("Pass", 0.0)],
		)
		# (2*10 + 3*10 + 4*20) / 40
		self.assertEqual(award["gpa"], 3.25)
		self.assertEqual(award["classification"], "Second class")
		self.assertEqual(classification.describe(award), "Second class (GPA 3.25)")

	def test_only_the_final_year_counts_where_the_university_says_so(self):
		award = self._work_out([_attempt("Y1-A", 50, "C"), _attempt("Y3-A", 80, "A")], years=classification.FINAL_YEAR)
		self.assertEqual((award["average"], award["classification"]), (80, "With distinction"))

	def test_a_failed_attempt_counts_only_where_the_university_says_so(self):
		attempts = [_attempt("Y1-A", 30, "E", results.FAIL, "2024-25"), _attempt("Y1-A", 70, "B")]
		self.assertEqual(self._work_out(attempts)["average"], 70)
		self.assertEqual(self._work_out(attempts, counts_fails=True)["average"], 50)

	def test_modules_off_the_curriculum_do_not_count_and_without_classes_awards_are_not_classified(self):
		award = self._work_out([_attempt("ELECTIVE-X", 99, "A"), _attempt("Y1-A", 60, "C")], bands=[])
		self.assertEqual((award["average"], award["modules"], award["classification"]), (60, 1, None))
		self.assertEqual(classification.describe(award), "average 60")
		self.assertIsNone(self._work_out([])["value"])


class TestClassificationRules(IntegrationTestCase):
	"""The Registrar sets them, with the rest of the examination rules"""

	def setUp(self):
		frappe.set_user("Administrator")
		results.ensure_defaults()
		s = frappe.get_single("Examination Settings")
		kept = {
			"award_measure": s.award_measure,
			"award_years": s.award_years,
			"award_counts_fails": s.award_counts_fails,
			"award_bands": [{"class_name": b.class_name, "lowest": b.lowest} for b in s.award_bands],
			"grade_points": [{"grade": p.grade, "points": p.points} for p in s.grade_points],
		}
		self.addCleanup(self._restore, kept)

	def _restore(self, kept):
		frappe.set_user("Administrator")
		s = frappe.get_single("Examination Settings")
		s.update(kept)
		s.save(ignore_permissions=True)

	def test_a_university_starts_with_classes_and_grade_points_it_can_change(self):
		r = api.rules()
		self.assertIn(r["award_measure"], (classification.AVERAGE, classification.GPA))
		self.assertTrue(r["award_bands"])
		self.assertTrue(r["grade_points"])
		saved = api.save_rules(
			{
				"award_measure": classification.GPA,
				"award_years": classification.FINAL_YEAR,
				"award_bands": [{"class_name": "Pass", "lowest": 0}, {"class_name": "Cum laude", "lowest": 3.5}],
				"grade_points": [{"grade": "A", "points": 4}, {"grade": "B", "points": 3}],
			}
		)
		self.assertEqual(saved["award_measure"], classification.GPA)
		self.assertEqual([b["class_name"] for b in saved["award_bands"]], ["Cum laude", "Pass"])
		self.assertEqual(classification.rules()["points"], {"A": 4.0, "B": 3.0})

	def test_classes_and_grades_are_each_listed_once_and_gpa_needs_points(self):
		self.assertRaises(
			frappe.ValidationError, api.save_rules, {"award_bands": [{"class_name": "Pass", "lowest": 0}, {"class_name": "pass", "lowest": 50}]}
		)
		self.assertRaises(frappe.ValidationError, api.save_rules, {"grade_points": [{"grade": "A", "points": 4}, {"grade": "A", "points": 3}]})
		self.assertRaises(frappe.ValidationError, api.save_rules, {"award_measure": classification.GPA, "grade_points": []})
		self.assertRaises(frappe.ValidationError, api.save_rules, {"award_measure": "Best three modules"})
		self.assertRaises(frappe.ValidationError, api.save_rules, {"award_measure": classification.AVERAGE, "award_bands": [{"class_name": "Top", "lowest": 120}]})
