"""Refunds as each university sets them: the schedule for withdrawing, the share of a dropped module credited back,
and paying back a credit balance, decided by someone other than who asked (educore.finance.refunds,
educore.api.v1.refunds, educore.api.v1.fee_settings)"""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from educore.api.v1 import fee_settings
from educore.api.v1 import refunds as api
from educore.finance import refunds

BURSAR = "bursar@educore.localhost"
SCHEDULE = {"before_start": 100.0, "lines": refunds.TUITION_ONLY, "rules": [(14, 75.0), (30, 50.0)]}


class TestRefundSchedule(IntegrationTestCase):
	def test_the_share_falls_with_the_days_after_classes_start(self):
		start = "2027-02-01"
		self.assertEqual(refunds.share_on("2027-01-20", start, SCHEDULE), 1.0)
		self.assertEqual(refunds.share_on("2027-02-01", start, SCHEDULE), 0.75)
		self.assertEqual(refunds.share_on("2027-02-15", start, SCHEDULE), 0.75)
		self.assertEqual(refunds.share_on("2027-02-16", start, SCHEDULE), 0.5)
		self.assertEqual(refunds.share_on("2027-03-03", start, SCHEDULE), 0.5)
		self.assertEqual(refunds.share_on("2027-03-04", start, SCHEDULE), 0.0)

	def test_a_dropped_module_counts_from_its_semesters_start(self):
		registration = frappe._dict(program="PROG", student="STU", academic_year="2027")
		curriculum = [{"course": "S2-MOD", "semester": "Semester 2"}, {"course": "YEAR-MOD", "semester": "Year"}]
		starts = {"Semester 2": "2027-07-01", "Year": "2027-02-01"}
		with (
			patch("educore.registration.rules.curriculum", lambda program, student=None: curriculum),
			patch.object(refunds, "term_start", lambda year, semester: starts[semester or "Year"]),
			patch.object(refunds, "schedule", lambda: SCHEDULE),
		):
			# in May: semester 2 has not started, the full-year module started three months ago
			self.assertEqual(refunds.drop_share(registration, "S2-MOD", on="2027-05-10"), 1.0)
			self.assertEqual(refunds.drop_share(registration, "YEAR-MOD", on="2027-05-10"), 0.0)


class TestRefundSettings(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		s = frappe.get_single("Registration Settings")
		kept = {
			"refund_before_start": s.refund_before_start,
			"refund_lines": s.refund_lines,
			"refund_rules": [{"within_days": r.within_days, "share": r.share} for r in s.refund_rules],
			"refund_date_basis": s.get("refund_date_basis"),
			"last_day_check_days": s.get("last_day_check_days"),
		}
		self.addCleanup(self._restore, kept)

	def _restore(self, kept):
		frappe.set_user("Administrator")
		s = frappe.get_single("Registration Settings")
		s.update(kept)
		s.save(ignore_permissions=True)

	def test_the_bursar_sets_the_schedule(self):
		saved = fee_settings.save({"refunds": {"before_start": 90, "lines": refunds.ALL_FEES, "rules": [{"within_days": 60, "share": 10}, {"within_days": 21, "share": 40}]}})
		self.assertEqual(saved["refunds"]["before_start"], 90)
		self.assertEqual(saved["refunds"]["lines"], refunds.ALL_FEES)
		self.assertEqual([(r["within_days"], r["share"]) for r in saved["refunds"]["rules"]], [(21, 40), (60, 10)])

	def test_a_schedule_never_refunds_more_the_later_a_student_withdraws(self):
		self.assertRaises(frappe.ValidationError, fee_settings.save, {"refunds": {"before_start": 50, "rules": [{"within_days": 10, "share": 80}]}})
		self.assertRaises(frappe.ValidationError, fee_settings.save, {"refunds": {"rules": [{"within_days": 10, "share": 20}, {"within_days": 10, "share": 10}]}})
		self.assertRaises(frappe.ValidationError, fee_settings.save, {"refunds": {"lines": "Books only"}})

	def test_the_bursar_chooses_the_day_a_refund_counts_from(self):
		self.assertEqual(fee_settings.settings()["refunds"]["date_basis"], refunds.LATER)  # the default
		saved = fee_settings.save({"refunds": {"date_basis": refunds.LAST_DAY, "check_days": 30}})
		self.assertEqual((saved["refunds"]["date_basis"], saved["refunds"]["check_days"]), (refunds.LAST_DAY, 30))
		self.assertRaises(frappe.ValidationError, fee_settings.save, {"refunds": {"date_basis": "Whenever"}})
		self.assertRaises(frappe.ValidationError, fee_settings.save, {"refunds": {"check_days": -1}})


class TestPayingBackACredit(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.addCleanup(frappe.set_user, "Administrator")
		self.student = frappe.db.get_value("Student", {"enabled": 1})
		if not self.student:
			self.skipTest("run the demo setup first")

	def test_a_refund_is_never_more_than_the_credit_and_someone_else_decides_it(self):
		with patch.object(refunds, "credit_balance", lambda student: 300.0):
			self.assertRaises(frappe.ValidationError, refunds.request, self.student, 500, "Overpaid")
			self.assertRaises(frappe.ValidationError, refunds.request, self.student, 100, "")
			name = refunds.request(self.student, 200, "Overpaid the second instalment")
		self.assertEqual(frappe.db.get_value(refunds.DOCTYPE, name, "status"), refunds.REQUESTED)
		# Administrator asked: they may not decide it
		self.assertRaises(frappe.PermissionError, refunds.reject, name, "No")
		if not frappe.db.exists("User", BURSAR):
			return
		frappe.set_user(BURSAR)
		self.assertTrue(api._get(name)["can_decide"])
		self.assertRaises(frappe.ValidationError, refunds.reject, name, "")
		refunds.reject(name, "Paid to the sponsor instead")
		self.assertEqual(frappe.db.get_value(refunds.DOCTYPE, name, "status"), refunds.REJECTED)
		self.assertRaises(frappe.ValidationError, refunds.reject, name, "Again")
