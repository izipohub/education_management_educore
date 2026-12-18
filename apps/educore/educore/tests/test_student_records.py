"""Student records, application fees for Finance, and the PDFs (educore.api.v1.student_records, application_fees,
documents)"""

import frappe
from frappe.tests import IntegrationTestCase

from educore.api import paging
from educore.api.v1 import application_fees, documents, student_records


def _as(login: str):
	frappe.set_user(f"{login}@educore.localhost")


class TestStudentRecords(IntegrationTestCase):
	def setUp(self):
		if not frappe.db.exists("User", "registry-officer.osh@educore.localhost"):
			self.skipTest("run the demo setup first")
		self.addCleanup(frappe.set_user, "Administrator")

	def test_each_office_sees_its_own_campus(self):
		_as("registrar")
		everyone = student_records.students()["total"]
		_as("registry-officer.osh")
		page = student_records.students(page_length=200)
		oshakati = page["rows"]
		self.assertTrue(oshakati)
		self.assertTrue(all(r["campus"] == "Oshakati Campus" for r in oshakati))
		self.assertLess(page["total"], everyone)

	def test_a_record_carries_the_next_of_kin_and_registrations(self):
		_as("registrar")
		row = next(r for r in student_records.students(search="Martha Shilongo")["rows"] if r["student_name"] == "Martha Shilongo")
		record = student_records.student(row["name"])
		self.assertTrue(record["guardians"])
		self.assertTrue(any(e["status"] == "Registered" for e in record["enrolments"]))
		_as("registry-officer.whk")
		self.assertRaises(frappe.PermissionError, student_records.student, row["name"])

	def test_the_list_comes_a_page_at_a_time_with_the_total(self):
		_as("registrar")
		first = student_records.students(page_length=2)
		self.assertLessEqual(len(first["rows"]), 2)
		self.assertGreaterEqual(first["total"], len(first["rows"]))
		if first["total"] > 2:
			second = student_records.students(start=2, page_length=2)
			self.assertFalse({r["name"] for r in first["rows"]} & {r["name"] for r in second["rows"]})
			self.assertEqual(second["total"], first["total"])
		self.assertEqual(student_records.students(page_length=100000)["page_length"], paging.MAX_PAGE_LENGTH)

	def test_the_programme_filter_counts_every_student_on_it(self):
		_as("registrar")
		programme = frappe.db.get_value("Program Enrollment", {"docstatus": 1}, "program")
		if not programme:
			self.skipTest("no registered students in the demo")
		page = student_records.students(program=programme, page_length=1)
		self.assertGreaterEqual(page["total"], 1)
		self.assertTrue(all(r["program"] == programme for r in page["rows"]))
		self.assertEqual(len(page["rows"]), 1)  # a full page even when other programmes come first

	def test_students_and_applicants_are_not_let_in(self):
		_as("student1.whk")
		self.assertRaises(frappe.PermissionError, student_records.students)
		self.assertRaises(frappe.PermissionError, application_fees.fees)

	def test_finance_lists_fees_admissions_does_not(self):
		_as("finance-officer")
		page = application_fees.fees("Unpaid")
		self.assertIn("Unpaid", page["counts"])
		_as("admissions-officer.osh")
		self.assertRaises(frappe.PermissionError, application_fees.fees)

	def test_proof_of_registration_for_the_student_and_the_registry_only(self):
		frappe.set_user("Administrator")
		student = frappe.db.get_value("Student", {"user": "student1.whk@educore.localhost"}, "name")
		enrollment = frappe.db.get_value("Program Enrollment", {"student": student, "docstatus": 1}, "name")
		_as("student1.whk")
		documents.proof_of_registration(enrollment)
		self.assertTrue(frappe.local.response.filecontent.startswith(b"%PDF"))
		_as("student1.osh")
		self.assertRaises(frappe.PermissionError, documents.proof_of_registration, enrollment)

	def test_a_proof_of_registration_can_be_verified_and_not_forged(self):
		frappe.set_user("Administrator")
		enrollment = frappe.db.get_value("Program Enrollment", {"docstatus": 1}, "name")
		code = documents._code(enrollment)
		self.assertIn(code, documents._verify_url(enrollment))
		self.assertNotEqual(code, documents._code(enrollment + "X"))
		frappe.set_user("Guest")
		documents.verify(enrollment, code)
		self.assertEqual(frappe.local.response.get("http_status_code") or 200, 200)
		documents.verify(enrollment, "FORGED1234")
		self.assertEqual(frappe.local.response.get("http_status_code"), 404)


	def test_each_role_receives_only_the_parts_it_may_see(self):
		martha = frappe.db.get_value("Student", {"user": "student1.osh@educore.localhost"})
		_as("registrar")
		full = student_records.student(martha)
		self.assertEqual(set(full["sees"]), set(student_records.PARTS))
		self.assertIsNotNone(full["results"])
		self.assertIn("credits_earned", full["snapshot"])
		self.assertIn("owing", full["snapshot"])
		# an accommodation officer: who the student is, how to reach them, their support needs; no marks or money.
		# They read only residence applicants and residents (educore.facilities.residences), so Martha applies.
		frappe.set_user("Administrator")
		frappe.db.savepoint("records_residence")
		self.addCleanup(frappe.db.rollback, save_point="records_residence")
		from educore.facilities import residences

		if martha not in residences.students_in_residence_records():
			residences.apply(martha)
		_as("accommodation-officer.osh")
		limited = student_records.student(martha)
		self.assertEqual(limited["sees"], ["support"])
		for part in ("results", "attendance", "requests", "cases"):
			self.assertIsNone(limited[part])
		self.assertEqual(limited["invoices"], [])
		self.assertEqual(limited["sponsors"], [])
		self.assertNotIn("credits_earned", limited["snapshot"])
		self.assertNotIn("owing", limited["snapshot"])
		self.assertNotIn("educore_national_id", limited["particulars"])
		self.assertIsNone(limited["personal"]["date_of_birth"])
		self.assertIn("educore_support_needs", limited["particulars"])
		self.assertFalse(any(e.get("about") == "discipline" for e in limited["history"]))
		# nor the marks through the academic record PDF
		self.assertRaises(frappe.PermissionError, documents.academic_record, martha)
		# an examinations officer: results and attendance, no fees or disciplinary cases
		_as("examinations-officer")
		exams = student_records.student(martha)
		self.assertEqual(set(exams["sees"]), {"results", "attendance"})
		self.assertIsNone(exams["cases"])
		self.assertEqual(exams["invoices"], [])

	def test_only_the_registry_keeps_the_photograph(self):
		martha = frappe.db.get_value("Student", {"user": "student1.osh@educore.localhost"})
		_as("registrar")
		self.assertTrue(student_records.student(martha)["may_set_photo"])
		_as("examinations-officer")
		self.assertFalse(student_records.student(martha)["may_set_photo"])
		self.assertRaises(frappe.PermissionError, student_records.set_photo, martha)

	def test_the_statement_for_the_student_and_those_who_see_fees(self):
		martha = frappe.db.get_value("Student", {"user": "student1.osh@educore.localhost"})
		for login in ("student1.osh", "registrar", "financial-aid-officer"):
			if frappe.db.exists("User", f"{login}@educore.localhost"):
				_as(login)
				documents.fee_statement(martha)
				self.assertEqual(frappe.local.response.type, "pdf")
		for login in ("student2.osh", "accommodation-officer.osh", "examinations-officer"):
			_as(login)
			self.assertRaises(frappe.PermissionError, documents.fee_statement, martha)

	def test_the_student_card_needs_the_registry_and_a_photograph(self):
		martha = frappe.db.get_value("Student", {"user": "student1.osh@educore.localhost"})
		_as("accommodation-officer.osh")
		self.assertRaises(frappe.PermissionError, documents.student_card, martha)
		_as("registrar")
		if not frappe.db.get_value("Student", martha, "image"):
			self.assertRaises(frappe.ValidationError, documents.student_card, martha)
		frappe.set_user("Administrator")
		frappe.db.savepoint("card")
		frappe.db.set_value("Student", martha, "image", "/files/no-such-photo.jpg")
		_as("registrar")
		documents.student_card(martha)
		self.assertEqual(frappe.local.response.type, "pdf")
		self.assertTrue(frappe.local.response.filecontent.startswith(b"%PDF"))
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="card")

	def test_the_period_follows_the_academic_terms(self):
		self.assertEqual(student_records.current_period("2026-08-10")["label"], "Semester 2")
		recess = student_records.current_period("2026-12-08")
		self.assertFalse(recess["in_session"])
		self.assertEqual(recess["next_on"], "2027-02-01")
