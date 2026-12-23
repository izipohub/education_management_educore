"""Signing in with the university's own accounts (educore.access.sign_in)"""

from urllib.parse import parse_qs, urlparse

import frappe
from frappe.tests import IntegrationTestCase
from werkzeug.exceptions import HTTPException

from educore.access import sign_in


class TestSignIn(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		for key in ("office_365", "google", "keycloak"):
			if frappe.db.exists("Social Login Key", key):
				frappe.delete_doc("Social Login Key", key, force=True, ignore_permissions=True)
		frappe.db.set_single_value("Institution Settings", {"sign_in_domains": None, "password_sign_in_off": 0})

	def tearDown(self):
		frappe.db.set_single_value("Institution Settings", {"sign_in_domains": None, "password_sign_in_off": 0})

	def test_microsoft_for_one_tenant_never_makes_accounts(self):
		out = sign_in.save("microsoft", {"enabled": 1, "client_id": "abc", "client_secret": "shh", "tenant": "example.edu"})
		self.assertTrue(out["enabled"] and out["has_secret"])
		self.assertEqual(out["tenant"], "example.edu")
		self.assertTrue(out["redirect_uri"].endswith("/api/method/frappe.integrations.oauth2_logins.login_via_office365"))
		doc = frappe.get_doc("Social Login Key", "office_365")
		self.assertEqual(doc.sign_ups, "Deny")
		self.assertEqual(doc.authorize_url, "https://login.microsoftonline.com/example.edu/oauth2/authorize")
		self.assertEqual(sign_in.enabled(), [{"provider": "microsoft", "label": "Microsoft"}])

	def test_start_goes_to_the_provider_and_back_only_into_educore(self):
		sign_in.save("microsoft", {"enabled": 1, "client_id": "abc", "client_secret": "shh"})
		url = urlparse(sign_in.start_url("microsoft", "//evil.example/x"))
		self.assertEqual(url.netloc, "login.microsoftonline.com")
		self.assertEqual(parse_qs(url.query)["client_id"], ["abc"])
		with self.assertRaises(frappe.ValidationError):
			sign_in.start_url("google", "/")

	def test_keycloak_needs_its_realm(self):
		with self.assertRaises(frappe.ValidationError):
			sign_in.save("keycloak", {"enabled": 1, "client_id": "abc", "client_secret": "shh"})
		out = sign_in.save("keycloak", {"enabled": 1, "client_id": "abc", "client_secret": "shh", "base_url": "https://id.example.edu/realms/uni"})
		self.assertEqual(out["base_url"], "https://id.example.edu/realms/uni")

	def test_only_the_university_domains(self):
		frappe.db.set_single_value("Institution Settings", "sign_in_domains", "example.edu\n@students.example.edu")
		sign_in.on_social_login("a@students.example.edu", "office_365", {"email": "a@students.example.edu"})
		with self.assertRaises(HTTPException):
			sign_in.on_social_login("a@gmail.com", "office_365", {"email": "a@gmail.com"})

	def test_passwords_off_only_once_a_provider_is_on(self):
		frappe.db.set_single_value("Institution Settings", "password_sign_in_off", 1)
		self.assertFalse(sign_in.passwords_off())
		self.assertTrue(sign_in.login_page()["passwords"])
		sign_in.save("google", {"enabled": 1, "client_id": "abc", "client_secret": "shh"})
		self.assertTrue(sign_in.passwords_off())
		page = sign_in.login_page()
		self.assertFalse(page["passwords"])
		self.assertEqual([p["provider"] for p in page["providers"]], ["google"])
