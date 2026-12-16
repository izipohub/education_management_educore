"""The approval matrix (educore.access.approvals, educore.api.v1.approvals): the Registrar chooses which
positions give each academic approval and the Bursar each finance one; ICT gives none; the defaults are the university's original choices; the integrity rules stay."""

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
FINANCE = "finance-officer" + D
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

		data = api.save("fee_waiver", ["Finance Officer"])
		entry = next(a for a in data["approvals"] if a["key"] == "fee_waiver")
		self.assertEqual(entry["positions"], ["Finance Officer"])
		self.assertFalse(entry["is_default"])

		# the Bursar no longer decides; the Finance Officer now does, and is told so in the dashboard
		self.assertRaises(frappe.PermissionError, waivers_api.approve, row["name"])
		frappe.set_user(FINANCE)
		self.assertIn("fee_waiver", session.me()["approvals"])
		self.assertEqual(waivers_api.approve(row["name"], "Confirmed")["status"], waivers.APPROVED)

		frappe.set_user(BURSAR)
		api.reset("fee_waiver")
		self.assertTrue(approvals.is_default("fee_waiver"))
		self.assertFalse(approvals.can("fee_waiver", FINANCE))

	def test_the_integrity_rules_stay_whoever_holds_the_approval(self):
		student = frappe.db.get_value("Student", {"user": STUDENT_KMP}, "name")
		frappe.set_user("Administrator")
		api.save("fee_waiver", ["Bursar", "Finance Officer"])
		frappe.set_user(FINANCE)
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

	def test_the_registrar_keeps_the_academic_approvals_and_the_bursar_the_finance_ones(self):
		frappe.set_user(REGISTRAR)
		rows = {a["key"]: a for a in api.matrix()["approvals"]}
		self.assertTrue(rows["graduation"]["can_change"])
		self.assertFalse(rows["fee_waiver"]["can_change"])
		self.assertFalse(rows["facility_booking"]["can_change"])
		# the Registrar can no longer hand themselves, or anyone, the money
		self.assertRaises(frappe.PermissionError, api.save, "fee_waiver", ["Registrar"])
		self.assertRaises(frappe.PermissionError, api.save, "payroll", ["Bursar", "Registrar"])
		self.assertRaises(frappe.PermissionError, api.reset, "purchase")
		self.assertRaises(frappe.ValidationError, api.save, "graduation", [])
		self.assertRaises(frappe.ValidationError, api.save, "graduation", ["Student"])

		frappe.set_user(BURSAR)
		rows = {a["key"]: a for a in api.matrix()["approvals"]}
		self.assertTrue(rows["fee_waiver"]["can_change"])
		self.assertFalse(rows["graduation"]["can_change"])
		self.assertRaises(frappe.PermissionError, api.save, "graduation", ["Bursar"])
		# finance approvals go to finance management or the executive only, never to the office that asks
		self.assertNotIn("Student Fees Officer", approvals.positions_for("fee_waiver"))
		self.assertNotIn("Registrar", approvals.positions_for("asset_disposal"))
		self.assertRaises(frappe.ValidationError, api.save, "fee_waiver", ["Student Fees Officer"])
		self.assertRaises(frappe.ValidationError, api.save, "purchase", ["Procurement Manager"])
		api.save("purchase", ["Bursar", "Executive Management"])

		frappe.set_user(ICT)
		self.assertRaises(frappe.PermissionError, api.matrix)
		self.assertRaises(frappe.PermissionError, api.save, "graduation", ["Registry Officer"])

	def test_every_matrix_change_is_kept_for_the_auditor(self):
		from unittest.mock import patch

		self.assertTrue(frappe.get_meta("Approval Matrix").track_changes)
		frappe.set_user(BURSAR)
		# Frappe keeps no Versions while tests run, so the change is saved as it is outside a test
		with patch.object(frappe, "in_test", False):
			api.save("asset_disposal", ["Bursar", "Finance Officer"])
		self.assertTrue(
			frappe.get_all("Version", filters={"ref_doctype": "Approval Matrix", "owner": BURSAR}, limit=1)
		)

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
