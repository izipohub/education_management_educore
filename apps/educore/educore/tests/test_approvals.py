"""The approval matrix (educore.access.approvals, educore.api.v1.approvals): the Registrar chooses which
positions give each approval; ICT gives none; the defaults are the university's original choices; the integrity rules stay."""

import frappe
from frappe.tests import IntegrationTestCase

from educore.access import approvals
from educore.api.v1 import approvals as api
from educore.api.v1 import session
from educore.api.v1 import waivers as waivers_api
from educore.finance import waivers
from educore.setup import workflows

D = "@educore.localhost"
BURSAR = "bursar" + D
FEES_KMP = "student-fees-officer.kmp" + D
REGISTRAR = "registrar" + D
ICT = "ict-administrator" + D
STUDENT_KMP = "student1.kmp" + D


class TestApprovals(IntegrationTestCase):
	def setUp(self):
		if not frappe.db.exists("User", FEES_KMP) or not frappe.db.exists("User", BURSAR):
			self.skipTest("run the demo setup first")
		frappe.set_user("Administrator")
		frappe.db.savepoint("approvals_test")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="approvals_test")
		frappe.clear_document_cache("Approval Matrix", "Approval Matrix")
		workflows.sync()

	def test_the_defaults_are_the_original_choices(self):
		self.assertEqual(approvals.holders("fee_waiver"), ("Bursar", "Administrator"))
		self.assertEqual(set(approvals.holders("admission_decision")), {"Admissions Officer", "Registrar", "Administrator"})
		self.assertTrue(approvals.is_default("fee_waiver"))
		self.assertTrue(approvals.can("fee_waiver", BURSAR))
		self.assertFalse(approvals.can("fee_waiver", FEES_KMP))
		self.assertRaises(frappe.ValidationError, approvals.holders, "no_such_approval")
		frappe.set_user(BURSAR)
		self.assertIn("fee_waiver", session.me()["approvals"])

	def test_a_position_given_an_approval_decides_and_one_taken_off_no_longer_does(self):
		student = frappe.db.get_value("Student", {"user": STUDENT_KMP}, "name")
		frappe.set_user(BURSAR)
		row = waivers_api.request(student, "2026", waivers.AMOUNT, 500, "Hardship")

		frappe.set_user("Administrator")
		data = api.save("fee_waiver", ["Student Fees Officer"])
		entry = next(a for a in data["approvals"] if a["key"] == "fee_waiver")
		self.assertEqual(entry["positions"], ["Student Fees Officer"])
		self.assertFalse(entry["is_default"])

		# the Bursar no longer decides; the campus fees officer now does, and is told so in the dashboard
		frappe.set_user(BURSAR)
		self.assertRaises(frappe.PermissionError, waivers_api.approve, row["name"])
		frappe.set_user(FEES_KMP)
		self.assertIn("fee_waiver", session.me()["approvals"])
		self.assertEqual(waivers_api.approve(row["name"], "Confirmed")["status"], waivers.APPROVED)

		frappe.set_user("Administrator")
		api.reset("fee_waiver")
		self.assertTrue(approvals.is_default("fee_waiver"))
		self.assertFalse(approvals.can("fee_waiver", FEES_KMP))

	def test_the_integrity_rules_stay_whoever_holds_the_approval(self):
		student = frappe.db.get_value("Student", {"user": STUDENT_KMP}, "name")
		frappe.set_user("Administrator")
		api.save("fee_waiver", ["Bursar", "Student Fees Officer"])
		frappe.set_user(FEES_KMP)
		row = waivers_api.request(student, "2026", waivers.AMOUNT, 500, "Hardship")
		self.assertFalse(row["can_decide"])  # their own request
		self.assertRaises(frappe.PermissionError, waivers_api.approve, row["name"])

	def test_admission_decisions_follow_the_matrix_in_the_workflow(self):
		frappe.set_user("Administrator")
		# the decision saves the application: only positions that can open applications are offered
		self.assertNotIn("Dean", approvals.positions_for("admission_decision"))
		self.assertRaises(frappe.ValidationError, api.save, "admission_decision", ["Dean"])
		api.save("admission_decision", ["Registry Officer"])
		wf = frappe.get_doc("Workflow", workflows.ADMISSION_WORKFLOW)
		approvers = {t.allowed for t in wf.transitions if t.action == "Approve"}
		self.assertEqual(approvers, {"Registry Officer", "Administrator"})

	def test_only_the_registrar_keeps_the_matrix(self):
		frappe.set_user(REGISTRAR)
		self.assertTrue(api.matrix()["approvals"])
		frappe.set_user(ICT)
		self.assertRaises(frappe.PermissionError, api.matrix)
		self.assertRaises(frappe.PermissionError, api.save, "graduation", ["Registry Officer"])
		frappe.set_user(REGISTRAR)
		self.assertRaises(frappe.ValidationError, api.save, "graduation", [])
		self.assertRaises(frappe.ValidationError, api.save, "graduation", ["Student"])


	def test_ict_runs_the_system_and_approves_nothing(self):
		if not frappe.db.exists("User", ICT):
			self.skipTest("run the demo setup first")
		from educore.api.v1 import assessment_types, fee_settings, registration_setup

		self.assertIn("System Manager", frappe.get_roles(ICT))
		self.assertEqual(approvals.mine(ICT), [])
		frappe.set_user(ICT)
		self.assertRaises(frappe.PermissionError, assessment_types.save, "Faculty of Science and Technology - EDU", [])
		self.assertRaises(frappe.PermissionError, fee_settings.save, {})
		self.assertRaises(frappe.PermissionError, registration_setup.save_settings, {"max_credits": 160})
		# nor around the app, in the Desk
		self.assertFalse(frappe.has_permission("Assessment Type", "create", user=ICT))
		self.assertFalse(frappe.has_permission("Mark Sheet", "write", user=ICT))
