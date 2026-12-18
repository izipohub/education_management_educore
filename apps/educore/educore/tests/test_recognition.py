"""Results that do not come from a class mark sheet: exemptions and credit transfers requested and approved by
someone else, the share of a programme they may make up, and the earlier results the Registrar loads when the
university starts on EduCore (educore.academics.recognition, educore.api.v1.recognition)"""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from educore.academics import notify, recognition, results
from educore.api.v1 import recognition as api
from educore.registration import rules as registration_rules

CLASS = "CMP1511 WHK 2026"
EXAMS = "examinations-officer.whk@educore.localhost"
REGISTRAR = "registrar@educore.localhost"


def _as(user):
	frappe.set_user(user)


class TestRecognition(IntegrationTestCase):
	def setUp(self):
		if not frappe.db.exists("Student Group", CLASS) or not frappe.db.exists("User", REGISTRAR):
			self.skipTest("run the demo setup first")
		frappe.set_user("Administrator")
		results.ensure_defaults()
		self.addCleanup(frappe.set_user, "Administrator")
		self.course = frappe.db.get_value("Student Group", CLASS, "course")
		self.student = frappe.db.get_value("Student Group Student", {"parent": CLASS}, "student")
		if not self.student:
			self.skipTest("the class has no students")
		if frappe.db.exists("Mark Sheet", CLASS):
			frappe.delete_doc("Mark Sheet", CLASS, force=True, ignore_permissions=True)
		frappe.db.delete(recognition.DOCTYPE, {"student": self.student})
		self.sent = []
		patcher = patch.object(notify, "_deliver", lambda recipient, subject, body, doc, formal=False: self.sent.append((recipient, subject)))
		patcher.start()
		self.addCleanup(patcher.stop)
		frappe.db.set_single_value("Registration Settings", "notify_students", 1)
		frappe.clear_document_cache("Registration Settings", "Registration Settings")
		cap = frappe.db.get_single_value("Examination Settings", "recognition_cap")
		self.addCleanup(self._cap, cap)

	def _cap(self, value):
		frappe.db.set_single_value("Examination Settings", "recognition_cap", value)
		frappe.clear_document_cache("Examination Settings", "Examination Settings")

	def _request(self, kind=recognition.EXEMPTION, **extra):
		# as someone other than the Registrar, who decides
		_as("Administrator")
		return recognition.request({"student": self.student, "course": self.course, "kind": kind, "reason": "Holds the diploma", **extra})

	def test_an_approved_exemption_counts_as_a_pass(self):
		doc = self._request()
		self.assertEqual(doc.status, recognition.REQUESTED)
		self.assertNotEqual(registration_rules.results_by_course(self.student).get(self.course), "Pass")
		_as(REGISTRAR)
		self.assertIn(doc.name, [r["name"] for r in api.waiting()])
		self._cap(0)
		api.approve(doc.name, "Senate, 20-01-2027")
		doc.reload()
		self.assertEqual((doc.status, doc.result, doc.grade or None), (recognition.APPROVED, results.PASS, None))
		self.assertIsNone(next(r for r in recognition.approved(self.student) if r.name == doc.name).final_mark)
		self.assertEqual(registration_rules.results_by_course(self.student)[self.course], "Pass")
		row = next(r for r in results.published_of(self.student) if r.course == self.course)
		self.assertEqual(row.recognised, recognition.EXEMPTION)
		self.assertTrue(self.sent)

	def test_nobody_approves_their_own_request_and_only_the_approval_holder_decides(self):
		_as(REGISTRAR)
		api.request(self.student, self.course, recognition.EXEMPTION, "Prior learning")
		name = frappe.db.get_value(recognition.DOCTYPE, {"student": self.student, "status": recognition.REQUESTED})
		with self.assertRaises(frappe.PermissionError):
			api.approve(name, "Senate")
		if frappe.db.exists("User", EXAMS) and not frappe.get_roles(EXAMS).count("Registrar"):
			_as(EXAMS)
			with self.assertRaises(frappe.PermissionError):
				api.approve(name, "Senate")

	def test_a_credit_transfer_names_the_institution_and_a_module_is_recognised_once(self):
		with self.assertRaises(frappe.ValidationError):
			self._request(recognition.TRANSFER)
		self._request(recognition.TRANSFER, from_institution="University of Namibia", from_module="Programming I")
		with self.assertRaises(frappe.ValidationError):
			self._request()

	def test_the_university_limits_how_much_of_a_programme_is_recognised(self):
		program = recognition._programme(self.student)
		if not program or not frappe.db.get_value("Program", program, "educore_credits"):
			self.skipTest("the student's programme has no credits set")
		doc = self._request()
		self._cap(0.01)
		_as(REGISTRAR)
		with self.assertRaises(frappe.ValidationError):
			api.approve(doc.name, "Senate")
		self.assertEqual(frappe.db.get_value(recognition.DOCTYPE, doc.name, "status"), recognition.REQUESTED)

	def test_earlier_results_load_all_together_or_not_at_all(self):
		year = frappe.get_all("Academic Year", pluck="name", order_by="name asc", limit=1)[0]
		good = {"student": self.student, "course": self.course, "academic_year": year, "final_mark": "65"}
		_as(REGISTRAR)
		with self.assertRaises(frappe.ValidationError):
			api.import_history([good], "")
		bad = {"student": self.student, "course": "No such course", "academic_year": year, "final_mark": "70"}
		out = api.import_history([good, bad], "Old system export")
		self.assertEqual(out["loaded"], 0)
		self.assertEqual([p["row"] for p in out["problems"]], [2])
		self.assertFalse(frappe.db.exists(recognition.DOCTYPE, {"student": self.student}))
		out = api.import_history([good], "Old system export")
		self.assertEqual((out["loaded"], out["students"]), (1, 1))
		row = frappe.get_doc(recognition.DOCTYPE, {"student": self.student, "kind": recognition.EARLIER})
		self.assertEqual((row.result, row.grade), (results.PASS, results.grade_for(65, results.grade_bands())))
		self.assertEqual(registration_rules.results_by_course(self.student)[self.course], "Pass")
		# the same student, course and year again is refused
		self.assertEqual(api.import_history([good], "Again")["loaded"], 0)
