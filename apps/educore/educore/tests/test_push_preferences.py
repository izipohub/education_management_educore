"""Push notices and email choices (educore.notifications topics; educore.push): staff and students choose by topic;
formal notices are emailed whatever they chose; the inbox always gets everything; push goes to their devices"""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from educore import notifications, push
from educore.admissions import notify as mail
from educore.api.v1 import notifications as api
from educore.staff import leave

D = "@educore.localhost"
LECTURER = "lecturer.comp.whk" + D
HOD = "head-of-department.comp" + D
STUDENT = "student1.whk" + D
APPLICANT = "applicant" + D
SUBSCRIPTION = {"endpoint": "https://fcm.googleapis.com/fcm/send/abc", "keys": {"p256dh": "BPk", "auth": "au"}}


class TestPushPreferences(IntegrationTestCase):
	def setUp(self):
		if not frappe.db.exists("Employee", {"user_id": LECTURER}) or not frappe.db.exists("Student", {"user": STUDENT}):
			self.skipTest("run the demo setup first")
		frappe.set_user("Administrator")
		frappe.db.savepoint("push_test")
		frappe.local.educore_notification_prefs = {}
		self.sent, self.pushed = [], []
		patches = [
			patch.object(mail, "can_send", return_value=True),
			patch("frappe.sendmail", side_effect=lambda **kw: self.sent.append((kw["recipients"][0], kw["subject"]))),
			patch.object(push, "notify", side_effect=lambda user, title, *a, **kw: self.pushed.append((user, title))),
		]
		for p in patches:
			p.start()
			self.addCleanup(p.stop)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="push_test")
		frappe.local.educore_notification_prefs = {}

	def _apply(self, start="2027-05-17", end="2027-05-18"):
		employee = frappe.db.get_value("Employee", {"user_id": LECTURER})
		frappe.set_user(LECTURER)
		doc = leave.apply(employee, leave.ANNUAL, start, end, "Conference")
		frappe.set_user("Administrator")
		return doc

	def test_a_record_about_the_person_is_theirs_and_to_the_one_who_decides_it_is_a_request(self):
		doc = self._apply()
		self.assertEqual(notifications.topic_of(LECTURER, "Leave Application", doc.name), "leave_pay")
		self.assertEqual(notifications.topic_of(HOD, "Leave Application", doc.name), "approvals")
		self.assertEqual(notifications.topic_of(HOD, None, kind=notifications.WAITING), "waiting")
		self.assertEqual(notifications.topic_of(STUDENT, "Mark Sheet"), "results")
		self.assertEqual(notifications.topic_of(LECTURER, "Mark Sheet"), "teaching")
		self.assertEqual(notifications.topic_of(STUDENT, "Facility Booking"), "campus")

	def test_email_turned_off_still_reaches_the_inbox_but_a_decision_is_always_emailed(self):
		notifications.save_preferences(HOD, ["approvals"], [])
		notifications.save_preferences(LECTURER, ["leave_pay"], [])
		doc = self._apply()
		self.assertFalse([s for r, s in self.sent if r == HOD])  # the request to decide: inbox only
		notice = frappe.get_all(notifications.DOCTYPE, filters={"user": HOD, "reference_name": doc.name}, fields=["emailed"])
		self.assertEqual([n.emailed for n in notice], [0])

		frappe.set_user(HOD)
		leave.decide(doc.name, True)
		frappe.set_user("Administrator")
		self.assertTrue([s for r, s in self.sent if r == LECTURER])  # the decision about them: formal, emailed

	def test_push_goes_by_topic(self):
		self._apply()
		self.assertIn(HOD, [u for u, _t in self.pushed])
		self.pushed.clear()
		notifications.save_preferences(HOD, [], ["approvals"])
		self._apply("2027-06-14", "2027-06-15")
		self.assertNotIn(HOD, [u for u, _t in self.pushed])

	def test_choices_are_staff_and_students_own_and_unknown_topics_are_ignored(self):
		frappe.set_user(LECTURER)
		mine = api.settings()
		self.assertTrue(mine["chooses"])
		self.assertIn("approvals", [t["key"] for t in mine["topics"]])
		self.assertNotIn("studies", [t["key"] for t in mine["topics"]])
		self.assertTrue(mine["push_key"])
		saved = api.save_settings('["approvals", "nonsense"]', '["campus"]')
		self.assertFalse(next(t for t in saved["topics"] if t["key"] == "approvals")["email"])
		self.assertFalse(next(t for t in saved["topics"] if t["key"] == "campus")["push"])
		self.assertEqual(frappe.db.get_value(notifications.PREFERENCES, LECTURER, "email_off"), "approvals")

		frappe.set_user(STUDENT)
		self.assertEqual({t["key"] for t in api.settings()["topics"]}, {"studies", "results", "campus"})

		if frappe.db.exists("User", APPLICANT):
			frappe.set_user(APPLICANT)
			self.assertFalse(api.settings()["chooses"])
			self.assertRaises(frappe.PermissionError, api.save_settings, "[]", "[]")

	def test_a_device_is_added_once_and_an_expired_one_removed_when_sent_to(self):
		from pywebpush import WebPushException

		frappe.set_user(LECTURER)
		self.assertRaises(frappe.ValidationError, api.subscribe, {"endpoint": "http://insecure.test/x", "keys": {}})
		api.subscribe(SUBSCRIPTION, "Chrome on Windows")
		data = api.subscribe(SUBSCRIPTION, "Chrome on Windows")
		self.assertEqual([d["device"] for d in data["devices"]], ["Chrome on Windows"])

		gone = WebPushException("gone", response=type("R", (), {"status_code": 410})())
		with patch("pywebpush.webpush", side_effect=gone), patch.object(frappe.db, "commit"):
			self.assertEqual(push.send(LECTURER, {"title": "x"}), 0)
		self.assertFalse(push.has_devices(LECTURER))

		api.subscribe(SUBSCRIPTION, "Chrome on Windows")
		with patch("pywebpush.webpush") as webpush, patch.object(frappe.db, "commit"):
			self.assertEqual(api.test_push.__wrapped__()["sent"], 1)
		self.assertEqual(webpush.call_args.kwargs["subscription_info"]["endpoint"], SUBSCRIPTION["endpoint"])
		self.assertEqual(api.unsubscribe(endpoint=SUBSCRIPTION["endpoint"])["devices"], [])

	def test_only_browser_push_services_are_sent_to(self):
		frappe.set_user(LECTURER)
		for endpoint in (
			"https://10.0.0.5/push",
			"https://intranet.local/x",
			"https://fcm.googleapis.com.evil.test/x",
			"https://fcm.googleapis.com:8443/x",
			"https://user@fcm.googleapis.com/x",
		):
			self.assertRaises(frappe.ValidationError, api.subscribe, {"endpoint": endpoint, "keys": {"p256dh": "k", "auth": "a"}})
		self.assertTrue(push.allowed_endpoint("https://updates.push.services.mozilla.com/wpush/v2/abc"))
		self.assertTrue(push.allowed_endpoint("https://web.push.apple.com/QGx"))
		self.assertTrue(push.allowed_endpoint("https://wns2-db5p.notify.windows.com/w/?token=x"))

	def test_a_person_keeps_at_most_ten_devices(self):
		frappe.set_user(LECTURER)
		for n in range(push.MAX_DEVICES + 3):
			api.subscribe({"endpoint": f"https://fcm.googleapis.com/fcm/send/many-{n}", "keys": {"p256dh": "k", "auth": "a"}}, f"Device {n}")
		self.assertEqual(frappe.db.count(push.DOCTYPE, {"user": LECTURER}), push.MAX_DEVICES)
