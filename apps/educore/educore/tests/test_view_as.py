"""View as (educore.access.view_as): ICT sees EduCore as one person, read-only; the person is told"""

from types import SimpleNamespace
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from educore.access import view_as

D = "@educore.localhost"
ICT = "ict-administrator" + D
BURSAR = "bursar" + D


class TestViewAs(IntegrationTestCase):
	def setUp(self):
		if not frappe.db.exists("User", ICT) or not frappe.db.exists("User", BURSAR):
			self.skipTest("run the demo setup first")
		self.addCleanup(frappe.set_user, "Administrator")

	def test_only_ict_views_and_never_as_ict_or_the_administrator(self):
		frappe.set_user(BURSAR)
		self.assertRaises(frappe.PermissionError, view_as.people, "")
		self.assertRaises(frappe.PermissionError, view_as.start, ICT, "to check something here")
		frappe.set_user(ICT)
		found = {p["user"] for p in view_as.people("")}
		self.assertNotIn(ICT, found)
		self.assertNotIn("Administrator", found)
		self.assertIn(BURSAR, {p["user"] for p in view_as.people("Shipanga")})
		self.assertRaises(frappe.PermissionError, view_as.start, "Administrator", "to check something here")
		self.assertRaises(frappe.ValidationError, view_as.start, BURSAR, "why")

	def test_the_person_is_told_and_it_is_logged(self):
		frappe.set_user(ICT)
		manager = SimpleNamespace(impersonate=lambda user: None)
		with patch.object(frappe.local, "login_manager", manager, create=True), patch.object(manager, "impersonate") as impersonate:
			view_as.start(BURSAR, "the fee report she sent looks wrong")
		impersonate.assert_called_once_with(BURSAR)
		frappe.set_user("Administrator")
		notice = frappe.get_all("EduCore Notification", filters={"user": BURSAR}, fields=["subject", "message"], order_by="creation desc", limit=1)[0]
		self.assertIn("viewed EduCore as you", notice.subject)
		self.assertIn("the fee report she sent looks wrong", notice.message)
		self.assertTrue(frappe.db.exists("Activity Log", {"user": BURSAR, "operation": "Impersonate"}))

	def test_a_view_as_session_changes_nothing(self):
		session = SimpleNamespace(user=BURSAR, data=frappe._dict(impersonated_by=ICT))
		with patch.object(frappe.local, "session", session):
			for method, path, blocked in (("GET", "/api/method/educore.api.v1.session.me", False), ("POST", "/api/method/educore.api.v1.waivers.approve", True), ("POST", "/api/method/logout", False)):
				with patch.object(frappe.local, "request", SimpleNamespace(method=method, path=path), create=True):
					if blocked:
						self.assertRaises(frappe.PermissionError, view_as.block_changes)
					else:
						view_as.block_changes()
		# an ordinary session is not touched
		with patch.object(frappe.local, "request", SimpleNamespace(method="POST", path="/api/method/x"), create=True):
			view_as.block_changes()
