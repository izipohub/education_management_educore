"""The last three gaps of the role review of 16 December 2026: lecturers get a note of approved accommodations (not the
diagnosis), external examiners review moderated marks in their own portal, and a guardian sees an adult student's
records only with the student's consent."""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_years, nowdate

from educore.academics import notify, results
from educore.academics.student_access import is_minor
from educore.api.v1 import examinations
from educore.api.v1 import external_examiners as examiners
from educore.api.v1 import student as student_api
from educore.api.v1 import student_records, teaching
from educore.tests.utils import no_ca_deadline

D = "@educore.localhost"
STUDENT_KMP = "student1.kmp" + D  # Anna Beukes, taught by LECTURER
LECTURER = "lecturer.accf.kmp" + D
SUPPORT = "student-affairs-officer.kmp" + D
REGISTRY = "registry-officer" + D
REGISTRAR = "registrar" + D
GUARDIAN = "guardian" + D
EXAMINER = "external-examiner" + D

CLASS = "CMP1511 WHK 2026"  # Programming Fundamentals, Windhoek
OTHER_CLASS = "CMP1511 OSH 2026"
MARKER = "lecturer.comp.whk" + D
MODERATOR = "dean.fst" + D
EXAMS = "examinations-officer.whk" + D


class TestRoleGaps(IntegrationTestCase):
	def setUp(self):
		self.student = frappe.db.get_value("Student", {"user": STUDENT_KMP}, "name")
		if not self.student or not frappe.db.exists("User", EXAMINER) or not frappe.db.exists("Student Group", CLASS):
			self.skipTest("run the demo setup first")
		frappe.set_user("Administrator")
		frappe.db.savepoint("role_gaps")
		no_ca_deadline(self)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="role_gaps")

	# --- 1. accommodations for lecturers ------------------------------------------------------------

	def test_lecturers_read_approved_accommodations_but_not_the_diagnosis(self):
		meta = frappe.get_meta("Student")
		self.assertEqual(meta.get_field("educore_accommodations").permlevel, 2)
		frappe.db.set_value("Student", self.student, {"educore_accommodations": "25% extra time in tests", "educore_disability": 1, "educore_support_needs": "Dyslexia"})

		frappe.set_user(LECTURER)
		doc = frappe.get_doc("Student", self.student)
		self.assertIn(2, doc.get_permlevel_access("read"))
		self.assertNotIn(1, doc.get_permlevel_access("read"))
		self.assertNotIn(2, doc.get_permlevel_access("write"))
		students = {s["student"]: s for c in teaching.my_classes()["classes"] for s in c["students"]}
		self.assertEqual(students[self.student]["accommodations"], "25% extra time in tests")
		self.assertNotIn("Dyslexia", str(students[self.student]))

	def test_only_student_affairs_approves_accommodations(self):
		for user in (LECTURER, REGISTRY):
			frappe.set_user(user)
			self.assertRaises(frappe.PermissionError, student_records.set_accommodations, self.student, "A reader")
		frappe.set_user(SUPPORT)
		self.assertRaises(frappe.ValidationError, student_records.set_accommodations, self.student, "x" * 501)
		self.assertEqual(student_records.set_accommodations(self.student, " A reader in examinations ")["accommodations"], "A reader in examinations")
		self.assertEqual(frappe.db.get_value("Student", self.student, "educore_accommodations"), "A reader in examinations")
		self.assertTrue(frappe.db.exists("Comment", {"reference_name": self.student, "content": ("like", "Approved accommodations changed%")}))
		record = student_records.student(self.student)
		self.assertTrue(record["may_set_accommodations"])
		self.assertEqual(record["particulars"]["educore_accommodations"], "A reader in examinations")
		student_records.set_accommodations(self.student, "")
		self.assertIsNone(frappe.db.get_value("Student", self.student, "educore_accommodations"))

	# --- 2. external examiners -----------------------------------------------------------------------

	def _appoint(self, campus=None):
		frappe.set_user(REGISTRAR)
		course = frappe.db.get_value("Student Group", CLASS, "course")
		row = examiners.appoint(EXAMINER, course, "2026", institution="University of Cape Town", campus=campus)
		frappe.set_user("Administrator")
		return row

	def _no_marks(self):
		results.ensure_defaults()
		for name in frappe.get_all("Mark Sheet", filters={"student_group": CLASS}, pluck="name"):
			frappe.delete_doc("Mark Sheet", name, force=True, ignore_permissions=True)

	def _moderated(self):
		"""CLASS's marks, entered, submitted and moderated"""
		self._no_marks()
		frappe.set_user(MARKER)
		entries = examinations.my_sheet(CLASS)["entries"]
		examinations.save_marks(CLASS, [{"student": e["student"], "ca_mark": 70, "exam_mark": 62} for e in entries])
		examinations.submit(CLASS)
		frappe.set_user(MODERATOR)
		examinations.moderate(CLASS)
		frappe.set_user("Administrator")

	def test_the_registrar_appoints_examiners_from_outside_the_university(self):
		course = frappe.db.get_value("Student Group", CLASS, "course")
		frappe.set_user(EXAMS)
		self.assertRaises(frappe.PermissionError, examiners.appoint, EXAMINER, course, "2026")
		frappe.set_user(REGISTRAR)
		self.assertRaises(frappe.ValidationError, examiners.appoint, LECTURER, course, "2026")  # staff are not external
		self.assertRaises(frappe.ValidationError, examiners.appoint, STUDENT_KMP, course, "2026")
		row = examiners.appoint(EXAMINER, course, "2026")
		self.assertEqual((row["examiner"], row["status"]), (EXAMINER, "Active"))
		self.assertRaises(frappe.ValidationError, examiners.appoint, EXAMINER, course, "2026")  # once
		self.assertIn(row["name"], [r["name"] for r in examiners.appointments("2026")["rows"]])

		# a new examiner gets a portal account, not a staff one
		with patch("frappe.core.doctype.user.user.User.send_welcome_mail_to_user"):
			new = examiners.appoint("t.examiner@example.org", course, "2026", full_name="Thandi Examiner")
		roles = frappe.get_roles(new["examiner"])
		self.assertIn("External Examiner", roles)
		self.assertFalse(set(roles) & set(examiners.INTERNAL_ROLES))
		self.assertEqual(frappe.db.get_value("User", new["examiner"], "user_type"), "Website User")

	def test_an_examiner_sees_moderated_marks_of_their_modules_only_without_names(self):
		self._appoint(campus="Windhoek Campus")
		self._no_marks()
		frappe.set_user(EXAMINER)
		rows = {r["group"]: r for r in examiners.my_sheets()["rows"]}
		self.assertEqual(set(rows), {CLASS})  # the Oshakati class of the same module is not theirs
		self.assertFalse(rows[CLASS]["ready"])
		self.assertRaises(frappe.PermissionError, examiners.sheet, CLASS)  # not before moderation
		self.assertRaises(frappe.PermissionError, examiners.sheet, OTHER_CLASS)

		self._moderated()
		frappe.set_user(EXAMINER)
		self.assertTrue(examiners.my_sheets()["rows"][0]["to_review"])
		data = examiners.sheet(CLASS)
		self.assertTrue(data["entries"])
		self.assertTrue(data["can_report"])
		names = frappe.get_all("Student", filters={"name": ("in", [e["student"] for e in data["entries"]])}, pluck="student_name")
		for name in names:
			self.assertNotIn(name, str(data))
		# nothing of the student record itself
		self.assertFalse(frappe.has_permission("Student", "read", user=EXAMINER))
		self.assertFalse(frappe.has_permission("Mark Sheet", "read", user=EXAMINER))

		# an ended appointment closes the portal
		frappe.set_user(REGISTRAR)
		examiners.end_appointment(frappe.db.get_value("External Examiner Appointment", {"examiner": EXAMINER}))
		frappe.set_user(EXAMINER)
		self.assertRaises(frappe.PermissionError, examiners.sheet, CLASS)

	def test_the_examiners_verdict_reaches_the_board_and_closes_on_approval(self):
		self._appoint()
		self._moderated()
		frappe.set_user(EXAMINER)
		self.assertRaises(frappe.ValidationError, examiners.report, CLASS, "Fine")
		self.assertRaises(frappe.ValidationError, examiners.report, CLASS, "Concerns raised", "  ")
		out = examiners.report(CLASS, "Concerns raised", "Question 4 was marked leniently")
		self.assertEqual(out["examiner"]["verdict"], "Concerns raised")
		# the examiner changes no mark
		self.assertRaises(frappe.PermissionError, examinations.save_marks, CLASS, [])

		frappe.set_user(EXAMS)
		board = examinations.sheet(CLASS)
		self.assertEqual(board["examiner"]["report"], "Question 4 was marked leniently")
		self.assertTrue(board["examiners"])
		# the verdict informs the board; it does not hold up approval
		with patch.object(notify, "_deliver", lambda *a, **k: None):
			examinations.approve(CLASS, "Faculty Examination Board, 20-11-2026")
		frappe.set_user(EXAMINER)
		self.assertFalse(examiners.sheet(CLASS)["can_report"])
		self.assertRaises(frappe.ValidationError, examiners.report, CLASS, "Endorsed")

	# --- 3. guardians and adult students ----------------------------------------------------------------

	def _link_guardian(self):
		"""The demo guardian signs in as the next of kin of Anna Beukes"""
		guardian = frappe.db.get_value("Student Guardian", {"parenttype": "Student", "parent": self.student}, "guardian")
		frappe.db.set_value("Guardian", guardian, "user", GUARDIAN)
		return guardian

	def _guardian_sees(self) -> bool:
		frappe.set_user(GUARDIAN)
		listed = self.student in frappe.get_list("Student", pluck="name")
		opened = frappe.has_permission("Student", "read", self.student)
		self.assertEqual(listed, opened)
		frappe.set_user("Administrator")
		return opened

	def test_a_minors_records_are_open_to_their_guardian(self):
		self.assertFalse(is_minor(None))  # no date of birth: an adult
		self.assertTrue(is_minor(add_years(nowdate(), -17)))
		self.assertFalse(is_minor(add_years(nowdate(), -18)))
		self._link_guardian()
		frappe.db.set_value("Student", self.student, "date_of_birth", add_years(nowdate(), -17))
		self.assertTrue(self._guardian_sees())

	def test_an_adults_records_need_the_students_consent(self):
		guardian = self._link_guardian()
		frappe.db.set_value("Student", self.student, "date_of_birth", add_years(nowdate(), -20))
		self.assertFalse(self._guardian_sees())
		enrolment = frappe.db.get_value("Program Enrollment", {"student": self.student})
		if enrolment:
			self.assertFalse(frappe.has_permission("Program Enrollment", "read", enrolment, user=GUARDIAN))
		# the guardian stays the student's next of kin either way
		self.assertTrue(frappe.has_permission("Guardian", "read", guardian, user=GUARDIAN))

		# only the student shares
		frappe.set_user(GUARDIAN)
		self.assertRaises(Exception, student_api.share_with_guardian, guardian, 1)
		frappe.set_user("student1.osh" + D)
		self.assertRaises(frappe.PermissionError, student_api.share_with_guardian, guardian, 1)

		frappe.set_user(STUDENT_KMP)
		mine = student_api.share_with_guardian(guardian, "true")
		self.assertTrue(mine["guardians"][0]["shares"])
		self.assertTrue(mine["guardians"][0]["has_login"])
		self.assertTrue(self._guardian_sees())
		if enrolment:
			self.assertTrue(frappe.has_permission("Program Enrollment", "read", enrolment, user=GUARDIAN))

		frappe.set_user(STUDENT_KMP)
		student_api.share_with_guardian(guardian, 0)
		self.assertFalse(self._guardian_sees())

	def test_a_new_next_of_kin_does_not_inherit_the_consent(self):
		guardian = self._link_guardian()
		frappe.set_user(STUDENT_KMP)
		student_api.share_with_guardian(guardian, 1)
		student_api.update_my_details({"educore_kin_phone": "+264 81 555 0303"})
		self.assertTrue(student_api.my_guardians()["guardians"][0]["shares"])  # same person, new number
		student_api.update_my_details({"educore_kin_name": "Someone Else"})
		self.assertFalse(student_api.my_guardians()["guardians"][0]["shares"])
