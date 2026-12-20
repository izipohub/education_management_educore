"""Notifications (educore.notifications; educore.api.v1.notifications): every email is also a notice in the person's
inbox; the people a decision concerns hear of it; what waits is a morning summary, sent again only when it changed"""

import frappe
from frappe.tests import IntegrationTestCase

from educore import notifications
from educore.api.v1 import committees
from educore.api.v1 import examinations as exams
from educore.api.v1 import notifications as api
from educore.staff import leave
from educore.tests.utils import no_ca_deadline

D = "@educore.localhost"
LECTURER = "lecturer.comp.whk" + D
HOD = "head-of-department.comp" + D
CLASS = "CMP1511 WHK 2026"
MODERATOR = "dean.fst" + D
SECRETARY = "faculty-officer.fst.whk" + D
BOARD = "Faculty Board of Science and Technology"


class TestNotifications(IntegrationTestCase):
	def setUp(self):
		if not frappe.db.exists("Employee", {"user_id": LECTURER}) or not frappe.db.exists("Committee", BOARD):
			self.skipTest("run the demo setup first")
		frappe.set_user("Administrator")
		frappe.db.savepoint("notifications_test")
		no_ca_deadline(self)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="notifications_test")
		frappe.cache.delete_value(f"educore_summary:{HOD}")

	def _latest(self, user):
		frappe.set_user(user)
		try:
			return api.inbox()["rows"][0]
		finally:
			frappe.set_user("Administrator")

	def test_an_email_is_also_a_notice_in_the_inbox(self):
		employee = frappe.db.get_value("Employee", {"user_id": LECTURER})
		frappe.set_user(LECTURER)
		leave.apply(employee, leave.ANNUAL, "2027-04-19", "2027-04-20", "Workshop")
		notice = self._latest(HOD)
		self.assertTrue(notice["subject"].startswith("Leave to decide"))
		self.assertEqual(notice["link"], "/staff-leave")
		self.assertNotIn("Dear", notice["message"])  # the greeting and signing stay in the email
		self.assertIn("applies for annual leave", notice["message"])

		frappe.set_user(HOD)
		unread = api.unread()["unread"]
		self.assertGreaterEqual(unread, 1)
		data = api.mark_read(notice["name"])
		self.assertTrue(next(r for r in data["rows"] if r["name"] == notice["name"])["read"])
		self.assertEqual(data["unread"], unread - 1)
		self.assertEqual(api.mark_read()["unread"], 0)

	def test_the_inbox_pages_and_shows_what_is_unread_or_waiting(self):
		for i in range(3):
			notifications.post(HOD, f"Note {i}", kind="Message")
		notifications.post(HOD, "Approve this", kind="Waiting")
		frappe.set_user(HOD)
		first = api.inbox(limit=2)
		self.assertEqual([r["subject"] for r in first["rows"]], ["Approve this", "Note 2"])
		self.assertEqual([r["subject"] for r in api.inbox(start=2, limit=2)["rows"]], ["Note 1", "Note 0"])
		waiting = api.inbox(view="waiting")
		self.assertTrue(waiting["rows"])
		self.assertTrue(all(r["kind"] == "Waiting" for r in waiting["rows"]))
		self.assertGreaterEqual(waiting["waiting"], 1)
		api.mark_read()
		self.assertEqual(api.inbox(view="unread")["rows"], [])
		self.assertRaises(frappe.ValidationError, api.inbox, view="everything")

	def test_the_lecturer_hears_their_marks_were_returned(self):
		if frappe.db.exists("Mark Sheet", CLASS):
			frappe.delete_doc("Mark Sheet", CLASS, force=True, ignore_permissions=True)
		frappe.set_user(LECTURER)
		sheet = exams.my_sheet(CLASS)
		exams.save_marks(CLASS, [{"student": e["student"], "ca_mark": 60, "exam_mark": 60} for e in sheet["entries"]])
		exams.submit(CLASS)
		frappe.set_user(MODERATOR)
		exams.return_sheet(CLASS, "Two examination marks are missing")
		notice = self._latest(LECTURER)
		self.assertEqual(notice["subject"], f"Marks returned: {CLASS}")
		self.assertIn("Two examination marks are missing", notice["message"])
		self.assertEqual(notice["link"], f"/my-modules/{CLASS}/marks")

	def test_members_hear_of_a_meeting(self):
		frappe.set_user(SECRETARY)
		committees.save_meeting(BOARD, meeting_date="2027-02-18", venue="FST Boardroom")
		members = [m.user for m in frappe.get_doc("Committee", BOARD).members if m.user and m.user != SECRETARY]
		self.assertTrue(members)
		notice = self._latest(members[0])
		self.assertEqual(notice["subject"], f"Meeting: {BOARD}")
		self.assertIn("FST Boardroom", notice["message"])

	def test_the_summary_goes_on_working_days_only(self):
		from unittest.mock import patch

		self.assertFalse(notifications.working_day("2027-03-06"))  # a Saturday, a day off on the staff holiday list
		self.assertTrue(notifications.working_day("2027-03-08"))
		with patch("frappe.enqueue") as enqueue, patch("educore.notifications.nowdate", return_value="2027-03-06"):
			notifications.morning_summary()
		enqueue.assert_not_called()
		with patch("frappe.enqueue") as enqueue, patch("educore.notifications.nowdate", return_value="2027-03-08"):
			notifications.morning_summary()
		self.assertTrue(enqueue.called)
		self.assertTrue(all(len(c.kwargs["users"]) <= notifications.BATCH for c in enqueue.call_args_list))

	def test_what_waits_comes_once_each_morning_and_only_when_it_changed(self):
		frappe.cache.delete_value(f"educore_summary:{HOD}")
		first = notifications.summarise(HOD)
		self.assertTrue(first)
		self.assertTrue(any(line.startswith("Leave applications") for line in first["lines"]))
		self.assertIsNone(notifications.summarise(HOD))  # nothing changed: nothing sent
		employee = frappe.db.get_value("Employee", {"user_id": LECTURER})
		frappe.set_user(LECTURER)
		leave.apply(employee, leave.ANNUAL, "2027-04-26", "2027-04-26", "")
		frappe.set_user("Administrator")
		self.assertTrue(notifications.summarise(HOD))
		# only the newest summary stays unread
		self.assertEqual(frappe.db.count(notifications.DOCTYPE, {"user": HOD, "kind": notifications.WAITING, "read": 0}), 1)
