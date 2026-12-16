"""Who may do what behind the screens: Frappe's REST API is open to every signed-in user, so each record's own
permissions and checks decide, not only EduCore's screens (the role review of 16 December 2026)."""

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import nowdate

from educore.academics import transcripts
from educore.api.v1 import committees as committees_api
from educore.finance import clearance, waivers
from educore.institution import committees

D = "@educore.localhost"
FEES_KMP = "student-fees-officer.kmp" + D
BURSAR = "bursar" + D
REGISTRY = "registry-officer" + D
REGISTRAR = "registrar" + D
TIMETABLE = "timetable-officer" + D
EXAMS = "examinations-officer" + D
CASHIER = "cashier.kmp" + D
LECTURER = "lecturer.accf.kmp" + D  # teaches two of the demo students
IDLE_LECTURER = "lecturer.edfn.whk" + D  # teaches none
STUDENT_KMP = "student1.kmp" + D
STUDENT_OSH = "student1.osh" + D
HR_OFFICER = "hr-officer" + D
ICT = "ict-administrator" + D
AUDITOR = "internal-auditor" + D
DEAN = "dean.fcm" + D  # sits on the appeals committee
APPEALS = "Senate Disciplinary Appeals Committee"


class TestPermissionFixes(IntegrationTestCase):
	def setUp(self):
		self.student = frappe.db.get_value("Student", {"user": STUDENT_KMP}, "name")
		if not self.student or not frappe.db.exists("User", FEES_KMP) or not frappe.db.exists("User", AUDITOR):
			self.skipTest("run the demo setup first")
		frappe.set_user("Administrator")
		frappe.db.savepoint("permission_fixes")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="permission_fixes")

	# 1. fee waivers are decided only through the approval
	def test_a_waiver_saved_directly_is_only_a_request(self):
		frappe.set_user(FEES_KMP)
		doc = frappe.get_doc(
			{
				"doctype": "Fee Waiver",
				"student": self.student,
				"academic_year": "2026",
				"waive": waivers.AMOUNT,
				"value": 500,
				"reason": "Hardship",
				"status": waivers.APPROVED,
				"decided_by": FEES_KMP,
				"requested_by": BURSAR,
			}
		).insert()
		self.assertEqual(doc.status, waivers.REQUESTED)
		self.assertEqual(doc.requested_by, FEES_KMP)
		self.assertFalse(doc.decided_by)

		doc.status = waivers.APPROVED
		self.assertRaises(frappe.PermissionError, doc.save)
		doc.reload()
		doc.decision_note = "Approved by me"
		self.assertRaises(frappe.PermissionError, doc.save)

		# once approved, what is waived is fixed
		frappe.set_user(BURSAR)
		waivers.approve(doc.name, "Confirmed")
		doc = frappe.get_doc("Fee Waiver", doc.name)
		doc.value = 5000
		self.assertRaises(frappe.PermissionError, doc.save)

	# 2. identity numbers and disability are kept from those who only open the record
	def test_confidential_student_fields_are_for_the_offices_that_need_them(self):
		meta = frappe.get_meta("Student")
		for field in ("educore_national_id", "educore_passport_number", "educore_disability", "educore_support_needs"):
			self.assertEqual(meta.get_field(field).permlevel, 1, field)
		student = frappe.get_doc("Student", self.student)
		frappe.set_user(REGISTRY)
		self.assertIn(1, student.get_permlevel_access("read"))
		self.assertIn(1, student.get_permlevel_access("write"))
		frappe.set_user(TIMETABLE)
		self.assertNotIn(1, student.get_permlevel_access("read"))

	def test_a_lecturer_sees_only_the_students_they_teach(self):
		frappe.set_user(LECTURER)
		taught = set(frappe.get_list("Student", pluck="name"))
		self.assertTrue(taught)
		self.assertLess(len(taught), frappe.db.count("Student"))
		for name in frappe.get_all("Student", pluck="name"):
			self.assertEqual(frappe.has_permission("Student", "read", name), name in taught, name)
		frappe.set_user(IDLE_LECTURER)
		self.assertEqual(frappe.get_list("Student", pluck="name"), [])
		# a dean, who also lectures, reads students through their own role
		frappe.set_user(DEAN)
		self.assertTrue(frappe.get_list("Student", pluck="name"))

	# 3. academic officers read students and enrolments; the Registry enrols
	def test_academic_officers_read_student_records_and_only_the_registry_writes_them(self):
		for user in (TIMETABLE, EXAMS):
			for doctype in ("Student", "Program Enrollment", "Course Enrollment", "Student Attendance", "Fees", "Guardian"):
				self.assertTrue(frappe.has_permission(doctype, "read", user=user), (user, doctype))
				for right in ("create", "write", "delete"):
					self.assertFalse(frappe.has_permission(doctype, right, user=user), (user, doctype, right))
		for user in (REGISTRY, REGISTRAR):
			self.assertTrue(frappe.has_permission("Student", "create", user=user))
			self.assertTrue(frappe.has_permission("Program Enrollment", "submit", user=user))
			self.assertFalse(frappe.has_permission("Assessment Result", "delete", user=user))
		self.assertTrue(frappe.has_permission("Assessment Result", "submit", user=EXAMS))

	# 5. each office lifts only its own holds
	def test_an_office_cannot_place_or_lift_another_offices_hold(self):
		hold = frappe.get_doc("Student Hold", clearance.place(self.student, "Returned EFT", clearance.FINANCE))
		frappe.set_user(REGISTRY)
		hold.update({"status": clearance.LIFTED, "lift_note": "Not ours, but lifted"})
		self.assertRaises(frappe.PermissionError, hold.save)
		hold.reload()
		hold.office = clearance.REGISTRY
		self.assertRaises(frappe.PermissionError, hold.save)
		self.assertRaises(
			frappe.PermissionError,
			frappe.get_doc({"doctype": "Student Hold", "student": self.student, "office": clearance.FINANCE, "reason": "Unpaid"}).insert,
		)
		# their own office's hold, placed directly, is in their name; the finance office lifts its own
		own = frappe.get_doc({"doctype": "Student Hold", "student": self.student, "office": clearance.REGISTRY, "reason": "Missing certificate", "placed_by": BURSAR}).insert()
		self.assertEqual((own.placed_by, own.status), (REGISTRY, clearance.ACTIVE))
		frappe.set_user(FEES_KMP)
		clearance.lift(hold.name, "Paid")
		self.assertEqual(frappe.db.get_value("Student Hold", hold.name, "status"), clearance.LIFTED)

	# 6. the fees office and cashiers work through EduCore, not ERPNext's ledger
	def test_cashiers_and_fees_officers_do_not_post_to_the_ledger_directly(self):
		for user in (CASHIER, FEES_KMP):
			self.assertNotIn("Accounts User", frappe.get_roles(user))
			for doctype in ("Journal Entry", "Payment Entry", "Sales Invoice", "Asset Disposal"):
				self.assertFalse(frappe.has_permission(doctype, "create", user=user), (user, doctype))
		self.assertTrue(frappe.has_permission("Journal Entry", "create", user=BURSAR))

	# 7. a student sees their own attendance, results and guardians only
	def test_a_student_reads_only_their_own_attendance_results_and_guardians(self):
		other = frappe.db.get_value("Student", {"user": STUDENT_OSH}, "name")
		frappe.set_user(STUDENT_KMP)
		for doctype in ("Student Attendance", "Assessment Result", "Student Leave Application"):
			self.assertEqual({r for r in frappe.get_list(doctype, pluck="student")} - {self.student}, set(), doctype)
		row = frappe.db.get_value("Student Attendance", {"student": other})
		if row:
			self.assertFalse(frappe.has_permission("Student Attendance", "read", row))
		theirs = frappe.get_all("Student Guardian", filters={"parent": other, "parenttype": "Student"}, pluck="guardian")
		for guardian in theirs:
			self.assertFalse(frappe.has_permission("Guardian", "read", guardian), guardian)

	# 8. a transcript is issued only after its fee and clearance are checked
	def test_a_transcript_request_cannot_be_marked_issued_directly(self):
		name = transcripts.request(self.student, 1, transcripts.COLLECT)
		frappe.set_user(REGISTRY)
		doc = frappe.get_doc("Transcript Request", name)
		doc.status = transcripts.ISSUED
		self.assertRaises(frappe.PermissionError, doc.save)
		doc.reload()
		doc.recipient = "Demo Mining Ltd, HR"  # where it goes may be corrected while it waits
		doc.save()
		self.assertRaises(
			frappe.PermissionError,
			frappe.get_doc({"doctype": "Transcript Request", "student": self.student, "copies": 1, "delivery": transcripts.COLLECT, "status": transcripts.ISSUED}).insert,
		)

	# 9. HR officers neither read salaries nor change their own bank account
	def test_hr_officers_do_not_read_salaries_or_change_their_own_bank_account(self):
		self.assertFalse(frappe.has_permission("Staff Salary", "read", user=HR_OFFICER))
		employee = frappe.db.get_value("Employee", {"user_id": HR_OFFICER})
		frappe.set_user(HR_OFFICER)
		doc = frappe.get_doc("Employee", employee)
		doc.bank_ac_no = "99999999"
		self.assertRaises(frappe.PermissionError, doc.save, ignore_permissions=True)
		# HR changes another's details once verified (educore.staff.details), and their own contact details
		doc.reload()
		doc.cell_number = "+264 81 000 0000"
		doc.save(ignore_permissions=True)

	# 10. ICT runs the system; it does not read disciplinary cases or pay
	def test_ict_does_not_read_confidential_records(self):
		for doctype in ("Disciplinary Case", "Staff Salary", "Payroll Run"):
			self.assertFalse(frappe.has_permission(doctype, "read", user=ICT), doctype)

	# 11. the appeals committee's register is for its members
	def test_an_appeals_committees_resolutions_are_for_its_members(self):
		committees.resolution(APPEALS, "SDAC/TEST/1", nowdate(), "Appeal in disciplinary case TEST: upheld")
		frappe.set_user(LECTURER)
		self.assertFalse(frappe.get_list("Committee Resolution", filters={"committee": APPEALS}))
		data = committees_api.committee(APPEALS)
		self.assertTrue(data["confidential"])
		self.assertEqual(data["resolutions"], [])
		self.assertEqual(committees_api.resolutions(APPEALS), [])
		self.assertTrue(frappe.get_list("Committee Resolution", filters={"committee": "Senate"}))
		for user in (DEAN, REGISTRAR, AUDITOR):
			frappe.set_user(user)
			self.assertTrue(frappe.get_list("Committee Resolution", filters={"committee": APPEALS}), user)

	# 12. the working day and grace period are HR management's
	def test_hr_officers_do_not_change_the_working_day(self):
		self.assertFalse(frappe.has_permission("Staff Attendance Settings", "write", user=HR_OFFICER))
		self.assertTrue(frappe.has_permission("Staff Attendance Settings", "write", user="hr-manager" + D))

	# the Internal Auditor reads the money and the decisions about it, and changes nothing
	def test_the_internal_auditor_reads_waivers_holds_payroll_purchases_disposals_and_the_matrix(self):
		for doctype in ("Fee Waiver", "Student Hold", "Payroll Run", "Purchase Request", "Asset Disposal", "Approval Matrix"):
			self.assertTrue(frappe.has_permission(doctype, "read", user=AUDITOR), doctype)
			for right in ("write", "create", "delete"):
				self.assertFalse(frappe.has_permission(doctype, right, user=AUDITOR), (doctype, right))
