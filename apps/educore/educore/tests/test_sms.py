"""Formal notices also by text through Twilio (educore.sms), Twilio faked: only formal notices, only with texts on,
to the number EduCore holds, written internationally; a short text pointing to EduCore"""

from types import SimpleNamespace
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from educore import sms
from educore.admissions import notify as mail
from educore.api.v1 import integrations
from educore.staff import leave

D = "@educore.localhost"
LECTURER = "lecturer.comp.whk" + D
HOD = "head-of-department.comp" + D


class TestTexts(IntegrationTestCase):
	def setUp(self):
		if not frappe.db.exists("Employee", {"user_id": LECTURER}):
			self.skipTest("run the demo setup first")
		frappe.set_user("Administrator")
		frappe.db.savepoint("sms_test")
		integrations.save_texts({"enabled": 1, "account_sid": "AC123", "auth_token": "secret", "sender": "+12025550100", "country_code": "264"})
		frappe.clear_document_cache(sms.SETTINGS)
		frappe.db.set_value("Employee", {"user_id": LECTURER}, "cell_number", "081 234 5678")
		self.texts = []
		for p in (
			patch.object(mail, "can_send", return_value=True),
			patch("frappe.sendmail"),
			patch.object(frappe, "enqueue", side_effect=lambda method, **kw: self.texts.append(kw) if method == "educore.sms.send" else None),
		):
			p.start()
			self.addCleanup(p.stop)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="sms_test")
		frappe.clear_document_cache(sms.SETTINGS)

	def test_numbers_are_written_internationally(self):
		self.assertEqual(sms.normalise("081 234 5678", "264"), "+264812345678")
		self.assertEqual(sms.normalise("00264-81-234-5678"), "+264812345678")
		self.assertEqual(sms.normalise("+27 82 123 4567"), "+27821234567")
		self.assertIsNone(sms.normalise("n/a"))
		self.assertIsNone(sms.normalise(""))

	def test_a_decision_is_texted_and_a_request_to_decide_is_not(self):
		employee = frappe.db.get_value("Employee", {"user_id": LECTURER})
		frappe.set_user(LECTURER)
		doc = leave.apply(employee, leave.ANNUAL, "2027-07-12", "2027-07-13", "Family")
		self.assertEqual(self.texts, [])  # the manager's request to decide is not formal
		frappe.set_user(HOD)
		leave.decide(doc.name, True)
		frappe.set_user("Administrator")
		self.assertEqual(len(self.texts), 1)
		self.assertEqual(self.texts[0]["to"], "+264812345678")
		self.assertIn("my-hr", self.texts[0]["body"])
		self.assertLessEqual(len(self.texts[0]["body"]), sms.LONGEST)

	def test_nothing_is_texted_with_texts_off(self):
		integrations.save_texts({"enabled": 0})
		frappe.clear_document_cache(sms.SETTINGS)
		sms.formal(LECTURER, "Your leave is approved", "/my-hr")
		self.assertEqual(self.texts, [])

	def test_twilio_is_sent_the_text_and_a_refusal_is_logged(self):
		calls = []

		def post(url, data=None, auth=None, timeout=None):
			calls.append((url, data, auth))
			if data["To"] == "+264810000000":
				return SimpleNamespace(status_code=400, content=b"x", json=lambda: {"code": 21211, "message": "Invalid 'To' Phone Number"})
			return SimpleNamespace(status_code=201, content=b"x", json=lambda: {"sid": "SM1", "status": "queued"})

		with patch.object(sms.requests, "post", side_effect=post):
			self.assertEqual(sms.send("+264812345678", "Hello"), "SM1")
			self.assertIsNone(sms.send("+264810000000", "Hello"))
			integrations.save_texts({"sender": "MG999"})
			frappe.clear_document_cache(sms.SETTINGS)
			sms.send("+264812345678", "Hello")
		url, data, auth = calls[0]
		self.assertEqual(url, "https://api.twilio.com/2010-04-01/Accounts/AC123/Messages.json")
		self.assertEqual((data["From"], auth), ("+12025550100", ("AC123", "secret")))
		self.assertEqual(calls[2][1]["MessagingServiceSid"], "MG999")
		self.assertNotIn("From", calls[2][1])
