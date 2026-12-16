"""A course whose supplementary or special examination is still to be written is not registered again
(educore.registration.rules): the second sitting may pass it. Once the supplementary results are published, a fail
makes it a repeat and a pass makes it passed."""

import frappe
from frappe.tests import IntegrationTestCase

from educore.academics import results
from educore.registration import rules

MARTHA = "student1.osh@educore.localhost"
SUPPLEMENTARY_CLASS = "CMP1521 OSH 2026"  # Computer Systems at Oshakati: Martha writes the supplementary
COURSE = "Computer Systems"
ABSENT_STUDENT = "student2.osh@educore.localhost"
ABSENT_CLASS = "EDU1521 OSH 2026"  # absent from the examination


class TestSecondSitting(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.student = frappe.db.get_value("Student", {"user": MARTHA})
		if not self.student or not frappe.db.exists("Mark Sheet", SUPPLEMENTARY_CLASS):
			self.skipTest("run the demo setup first")
		self.program = frappe.db.get_value("Program Enrollment", {"student": self.student, "docstatus": 1}, "program")
		self.sheet = frappe.get_doc("Mark Sheet", SUPPLEMENTARY_CLASS)
		self.entry = next(e for e in self.sheet.entries if e.student == self.student)

	def tearDown(self):
		frappe.db.rollback()

	def _year_two(self) -> list[str]:
		"""Martha's year-2 courses open to her: what she registers for 2027"""
		states = rules.course_states(self.student, self.program, 2)
		return [c["course"] for c in rules.curriculum(self.program, self.student) if c["year"] == 2 and states[c["course"]]["state"] == rules.OPEN]

	def _publish_supplementary(self, supp_mark: int):
		self.entry.supp_exam_mark = str(supp_mark)
		results.work_out_supplementary(self.entry)
		self.sheet.supp_status = "Published"
		self.sheet.save(ignore_permissions=True)

	def test_the_demo_supplementary_waits_on_its_sitting(self):
		self.assertEqual(self.entry.result, results.SUPPLEMENTARY)
		state = rules.course_states(self.student, self.program, 2)[COURSE]
		self.assertEqual(state["state"], rules.SECOND_SITTING)
		self.assertEqual(state["sitting"], "Supplementary")
		self.assertEqual(rules.second_sittings(self.student), {COURSE: "Supplementary"})

	def test_registration_neither_needs_nor_takes_it(self):
		courses = self._year_two()
		self.assertTrue(courses)
		# not a required repeat: the year's courses alone are a full registration
		rules.check_courses(self.program, 2, courses, self.student)
		# and it cannot be added while the supplementary is still to be written
		with self.assertRaises(frappe.ValidationError) as caught:
			rules.check_courses(self.program, 2, [*courses, COURSE], self.student)
		self.assertIn("supplementary examination is still to be written", str(caught.exception))

	def test_a_failed_supplementary_makes_it_a_repeat(self):
		self._publish_supplementary(30)
		self.assertEqual(self.entry.result, results.FAIL)
		self.assertEqual(rules.course_states(self.student, self.program, 2)[COURSE]["state"], rules.REPEAT)
		self.assertEqual(rules.second_sittings(self.student), {})
		# the failed required course must now be taken again
		courses = self._year_two()
		self.assertRaises(frappe.ValidationError, rules.check_courses, self.program, 2, courses, self.student)
		rules.check_courses(self.program, 2, [*courses, COURSE], self.student)

	def test_a_passed_supplementary_makes_it_passed(self):
		self._publish_supplementary(60)
		self.assertEqual(self.entry.result, results.PASS)
		self.assertEqual(rules.course_states(self.student, self.program, 2)[COURSE]["state"], rules.PASSED)

	def test_a_granted_special_examination_waits_too(self):
		student = frappe.db.get_value("Student", {"user": ABSENT_STUDENT})
		if not student or not frappe.db.exists("Mark Sheet", ABSENT_CLASS):
			self.skipTest("run the demo setup first")
		sheet = frappe.get_doc("Mark Sheet", ABSENT_CLASS)
		entry = next(e for e in sheet.entries if e.student == student)
		program = frappe.db.get_value("Program Enrollment", {"student": student, "docstatus": 1}, "program")
		course = sheet.course
		# absent without a special examination: a repeat
		self.assertEqual(entry.result, results.ABSENT)
		self.assertEqual(rules.course_states(student, program, 2)[course]["state"], rules.REPEAT)
		# granted one: it waits on the sitting
		entry.special_granted, entry.special_reason = 1, "Illness, with a doctor's note"
		sheet.save(ignore_permissions=True)
		state = rules.course_states(student, program, 2)[course]
		self.assertEqual((state["state"], state["sitting"]), (rules.SECOND_SITTING, "Special"))

	def test_the_demo_registration_has_no_repeat_of_it(self):
		registration = frappe.db.get_value("Program Enrollment", {"student": self.student, "academic_year": "2027", "docstatus": ("<", 2)})
		if not registration:
			self.skipTest("the demo registration for 2027 was not made")
		courses = frappe.get_all("Program Enrollment Course", filters={"parent": registration}, pluck="course")
		self.assertNotIn(COURSE, courses)
		self.assertEqual(sorted(courses), sorted(self._year_two()))
