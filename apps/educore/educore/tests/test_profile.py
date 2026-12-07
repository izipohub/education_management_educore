"""My profile (educore.api.v1.profile): who the person is, and their password changed only after the current one"""

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils.password import check_password

from educore.api.v1 import profile

D = "@educore.localhost"
STUDENT = "student1.whk" + D
LECTURER = "lecturer.comp.whk" + D
PASSWORD = "Campus-Demo-2026"


class TestProfile(IntegrationTestCase):
	def setUp(self):
		if not frappe.db.exists("User", STUDENT) or not frappe.db.exists("Employee", {"user_id": LECTURER}):
			self.skipTest("run the demo setup first")
		frappe.db.savepoint("profile_test")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="profile_test")

	def test_who_they_are(self):
		frappe.set_user(STUDENT)
		me = profile.me()
		self.assertEqual(me["user"], STUDENT)
		self.assertTrue(me["student"]["name"])
		self.assertIsNone(me["employee"])
		frappe.set_user(LECTURER)
		me = profile.me()
		self.assertIn("Lecturer", me["positions"])
		self.assertTrue(me["employee"]["name"])

	def test_the_password_changes_only_after_the_current_one(self):
		frappe.set_user(STUDENT)
		self.assertRaises(frappe.ValidationError, profile.change_password, "wrong", "Kalahari-Sunrise-2027")
		self.assertRaises(frappe.ValidationError, profile.change_password, PASSWORD, "short")
		self.assertRaises(frappe.ValidationError, profile.change_password, PASSWORD, PASSWORD)
		self.assertTrue(profile.change_password(PASSWORD, "Kalahari-Sunrise-2027")["changed"])
		self.assertEqual(check_password(STUDENT, "Kalahari-Sunrise-2027", delete_tracker_cache=False), STUDENT)
		profile.change_password("Kalahari-Sunrise-2027", PASSWORD)  # back to the demo password
