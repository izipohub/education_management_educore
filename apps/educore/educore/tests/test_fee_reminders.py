"""Fee reminders (educore.finance.reminders) and the fees dashboard's tables by programme (educore.api.v1.management)"""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, getdate

from educore.api.v1 import fee_settings, management
from educore.api.v1 import registration as api
from educore.finance import reminders

NDAPEWA = "student1.whk@educore.localhost"
FST_WHK = "faculty-officer.fst.whk@educore.localhost"
BURSAR = "bursar@educore.localhost"
PLAN = [
	{"due_date": "2027-02-15", "share": 40},
	{"due_date": "2027-05-15", "share": 30},
	{"due_date": "2027-08-16", "share": 30},
]
RULE = {"off": False, "days_before": 7, "every_days": 14, "most": 2}


class TestFeeReminders(IntegrationTestCase):
	def setUp(self):
		if not frappe.db.exists("Registration Period", "2027") or not frappe.db.exists("User", NDAPEWA):
			self.skipTest("run the demo setup first")
		frappe.db.savepoint("reminders_test")
		frappe.db.set_single_value("Institution Settings", "allocate_credit_to_new_invoices", 0)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="reminders_test")

	def _student(self) -> str:
		frappe.set_user(BURSAR)
		fee_settings.save({"instalment_plans": {"2027": PLAN}})
		frappe.set_user(NDAPEWA)
		state = api.status()
		api.save([c["course"] for c in state["courses"] if c["year"] == state["year_of_study"] and c["state"] == "open"])
		api.submit()
		frappe.set_user(FST_WHK)
		row = next(r for r in api.queue()["rows"] if r["student_name"] == "Ndapewa Amukoto")
		api.approve(row["name"])
		frappe.set_user("Administrator")
		return frappe.db.get_value("Program Enrollment", row["name"], "student")

	def test_the_bursar_sets_the_rules(self):
		frappe.set_user(BURSAR)
		page = fee_settings.save({"reminders": {"off": False, "days_before": 10, "every_days": 7, "most": 4}})
		self.assertEqual(
			page["reminders"],
			{"off": False, "days_before": 10, "every_days": 7, "most": 4},
		)
		self.assertRaises(frappe.ValidationError, fee_settings.save, {"reminders": {"every_days": 0}})
		self.assertRaises(frappe.ValidationError, fee_settings.save, {"reminders": {"most": -1}})
		frappe.set_user("registrar@educore.localhost")
		self.assertRaises(frappe.PermissionError, fee_settings.save, {"reminders": {"off": True}})

	def test_a_reminder_before_the_due_date_goes_once(self):
		student = self._student()
		self.assertEqual(reminders.to_send(student, RULE, "2027-01-20"), [])  # more than a week ahead
		with patch("educore.admissions.notify._deliver") as deliver:
			self.assertEqual(reminders.remind(student, RULE, "2027-02-10"), 1)
			self.assertEqual(reminders.remind(student, RULE, "2027-02-11"), 0)  # already reminded
		self.assertEqual(deliver.call_count, 1)
		self.assertIn("due soon", deliver.call_args.args[1])
		self.assertEqual(
			frappe.db.get_value("Fee Reminder", {"student": student}, "kind"),
			reminders.DUE_SOON,
		)

	def test_overdue_reminders_follow_the_gap_and_the_limit(self):
		student = self._student()
		day = getdate("2027-02-16")
		with (
			patch("educore.admissions.notify._deliver") as deliver,
			patch("educore.finance.reminders.now_datetime") as now,
		):
			for offset, expected in (
				(0, 1),
				(5, 0),
				(14, 1),
				(28, 0),
			):  # the gap, then no more than two
				when = add_days(day, offset)
				now.return_value = when
				self.assertEqual(reminders.remind(student, RULE, when), expected)
		self.assertEqual(deliver.call_count, 2)
		self.assertTrue(deliver.call_args.kwargs["formal"])

	def test_nothing_is_sent_when_the_university_says_no(self):
		self._student()
		frappe.db.set_single_value("Institution Settings", "fee_reminders_off", 1)
		with patch("educore.finance.reminders.remind") as remind:
			reminders.daily()
		remind.assert_not_called()

	def test_the_fees_dashboard_breaks_down_by_programme(self):
		self._student()
		frappe.set_user(BURSAR)
		page = management.fees()
		titles = [t["title"] for t in page["tables"]]
		self.assertIn("By programme", titles)
		self.assertIn("Students owing most", titles)
		frappe.set_user("Administrator")
		# a Campus Director sees the figures, not the students' names
		with (
			patch("educore.api.v1.management._roles", return_value={"Campus Director"}),
			patch("educore.api.v1.management.sections", return_value=["fees"]),
		):
			titles = [t["title"] for t in management.fees()["tables"]]
		self.assertIn("By programme", titles)
		self.assertNotIn("Students owing most", titles)
