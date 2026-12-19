"""Paying online through DPO (educore.finance.online_payments), DPO's replies faked: booked only once DPO says paid,
for the amount started, never twice; declined and cancelled payments book nothing; only the payer sees theirs"""

from types import SimpleNamespace
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import flt

from educore.api.v1 import integrations
from educore.api.v1 import online_payments as api
from educore.finance import online_payments as dpo

D = "@educore.localhost"
STUDENT_USER = "student1.whk" + D
OTHER_STUDENT = "student2.whk" + D


def reply(**fields) -> SimpleNamespace:
	body = "".join(f"<{k}>{v}</{k}>" for k, v in fields.items())
	return SimpleNamespace(text=f'<?xml version="1.0" encoding="utf-8"?><API3G>{body}</API3G>', status_code=200)


class TestOnlinePayments(IntegrationTestCase):
	def setUp(self):
		self.student = frappe.db.get_value("Student", {"user": STUDENT_USER}, ["name", "customer"], as_dict=True)
		self.account = frappe.db.get_value("Bank Account", {"is_company_account": 1})
		if not self.student or not self.student.customer or not self.account:
			self.skipTest("run the demo setup first")
		frappe.set_user("Administrator")
		frappe.db.savepoint("dpo_test")
		integrations.save_payments(
			{"enabled": 1, "test_mode": 0, "company_token": "TEST-COMPANY-TOKEN", "service_type": "3854", "currency": "NAD", "bank_account": self.account}
		)
		frappe.clear_document_cache(dpo.SETTINGS)
		self.requests = []
		self.replies = []

		def post(url, data=None, **kw):
			self.requests.append((url, data.decode()))
			return self.replies.pop(0)

		patcher = patch.object(dpo.requests, "post", side_effect=post)
		patcher.start()
		self.addCleanup(patcher.stop)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="dpo_test")
		frappe.clear_document_cache(dpo.SETTINGS)

	def _start(self, amount=1200, token="TOKEN-1"):
		self.replies.append(reply(Result="000", ResultExplanation="Transaction created", TransToken=token, TransRef="R1"))
		frappe.set_user(STUDENT_USER)
		started = api.pay_fees(amount)
		frappe.set_user("Administrator")
		return started

	def _result(self, ref, user=STUDENT_USER):
		frappe.set_user(user)
		try:
			return api.result(ref)
		finally:
			frappe.set_user("Administrator")

	def test_a_student_pays_and_it_is_booked_once_dpo_says_paid(self):
		started = self._start()
		self.assertEqual(started["url"], f"{dpo.LIVE}/payv2.php?ID=TOKEN-1")
		url, xml = self.requests[0]
		self.assertEqual(url, f"{dpo.LIVE}/API/v6/")
		self.assertIn("<Request>createToken</Request>", xml)
		self.assertIn("<PaymentAmount>1200.00</PaymentAmount><PaymentCurrency>NAD</PaymentCurrency>", xml)
		self.assertIn(f"<CompanyRef>{started['name']}</CompanyRef>", xml)
		self.assertIn("payment-return?ref=", xml)

		# back too early: not paid yet, nothing booked
		self.replies.append(reply(Result="900", ResultExplanation="Transaction not paid yet"))
		self.assertEqual(self._result(started["name"])["status"], dpo.STARTED)

		self.replies.append(reply(Result="000", ResultExplanation="Transaction paid", TransactionAmount="1200.00", TransactionCurrency="NAD"))
		self.assertEqual(self._result(started["name"])["status"], dpo.PAID)
		self.assertIn("<TransactionToken>TOKEN-1</TransactionToken>", self.requests[-1][1])
		doc = frappe.get_doc(dpo.DOCTYPE, started["name"])
		self.assertEqual(doc.voucher_type, "Payment Entry")
		entry = frappe.get_doc("Payment Entry", doc.voucher)
		self.assertEqual((entry.party, flt(entry.paid_amount), entry.docstatus), (self.student.customer, 1200, 1))
		self.assertEqual(entry.paid_to, frappe.db.get_value("Bank Account", self.account, "account"))

		# asked again (or by the ten-minute check): DPO is not asked and nothing is booked twice
		calls = len(self.requests)
		self.assertEqual(self._result(started["name"])["status"], dpo.PAID)
		dpo.check_open()
		self.assertEqual(len(self.requests), calls)
		self.assertEqual(frappe.db.count("Payment Entry", {"reference_no": "R1", "docstatus": 1}), 1)

	def test_a_test_mode_payment_is_never_booked(self):
		integrations.save_payments({"test_mode": 1})
		frappe.clear_document_cache(dpo.SETTINGS)
		started = self._start(token="TOKEN-T")
		self.assertEqual(started["url"], f"{dpo.SANDBOX}/payv2.php?ID=TOKEN-T")
		self.replies.append(reply(Result="000", ResultExplanation="Transaction paid", TransactionAmount="1200.00", TransactionCurrency="NAD"))
		self.assertEqual(self._result(started["name"])["status"], dpo.TEST)
		doc = frappe.get_doc(dpo.DOCTYPE, started["name"])
		self.assertFalse(doc.voucher)
		self.assertIn("nothing was booked", doc.note)
		# not asked again by the ten-minute check, and still nothing booked
		calls = len(self.requests)
		dpo.check_open()
		self.assertEqual(len(self.requests), calls)
		self.assertEqual(frappe.db.count("Payment Entry", {"reference_no": "R1", "docstatus": 1}), 0)

	def test_a_different_amount_is_not_booked_and_finance_is_told(self):
		started = self._start()
		self.replies.append(reply(Result="000", TransactionAmount="12.00", TransactionCurrency="NAD"))
		self.assertEqual(self._result(started["name"])["status"], dpo.ATTENTION)
		doc = frappe.get_doc(dpo.DOCTYPE, started["name"])
		self.assertFalse(doc.voucher)
		self.assertIn("not booked", doc.note)
		# no longer asked every ten minutes; Finance books it once DPO's portal shows what came in
		calls = len(self.requests)
		dpo.check_open()
		self.assertEqual(len(self.requests), calls)
		self.assertRaises(frappe.ValidationError, dpo.resolve, started["name"], True, " ")
		frappe.set_user("bursar@educore.localhost")
		self.assertEqual(dpo.resolve(started["name"], True, "DPO portal shows N$ 1,200 settled"), dpo.PAID)
		frappe.set_user("Administrator")
		doc.reload()
		self.assertTrue(doc.voucher)
		self.assertIn("DPO portal shows", doc.note)

	def test_an_unknown_answer_needs_attention_and_finance_can_close_it(self):
		started = self._start()
		self.replies.append(reply(Result="002", ResultExplanation="Over-paid"))
		self.assertEqual(self._result(started["name"])["status"], dpo.ATTENTION)
		frappe.set_user("bursar@educore.localhost")
		self.assertEqual(dpo.resolve(started["name"], False, "Refunded by DPO"), dpo.CLOSED)
		self.assertRaises(frappe.ValidationError, dpo.resolve, started["name"], True, "again")

	def test_an_expired_payment_still_pending_is_asked_again_and_booked(self):
		started = self._start()
		frappe.db.set_value(dpo.DOCTYPE, started["name"], {"status": dpo.EXPIRED, "result_code": "003"})
		self.replies.append(reply(Result="000", TransactionAmount="1200.00", TransactionCurrency="NAD", ResultExplanation="Paid"))
		dpo.recheck_expired()
		self.assertEqual(frappe.db.get_value(dpo.DOCTYPE, started["name"], "status"), dpo.PAID)

	def test_the_currency_must_match_the_bank_account(self):
		self.assertRaises(frappe.ValidationError, integrations.save_payments, {"currency": "USD"})

	def test_declined_and_cancelled_book_nothing(self):
		for code, status in (("901", dpo.NOT_PAID), ("904", dpo.CANCELLED)):
			started = self._start(token=f"TOKEN-{code}")
			self.replies.append(reply(Result=code, ResultExplanation="no"))
			self.assertEqual(self._result(started["name"])["status"], status)
			self.assertFalse(frappe.db.get_value(dpo.DOCTYPE, started["name"], "voucher"))

	def test_only_the_payer_sees_their_payment_and_off_means_off(self):
		started = self._start()
		self.assertRaises(frappe.PermissionError, self._result, started["name"], OTHER_STUDENT)
		frappe.set_user(STUDENT_USER)
		self.assertRaises(frappe.ValidationError, api.pay_fees, 1)  # under the lowest amount
		frappe.set_user("Administrator")
		integrations.save_payments({"enabled": 0})
		frappe.clear_document_cache(dpo.SETTINGS)
		frappe.set_user(STUDENT_USER)
		self.assertRaises(frappe.ValidationError, api.pay_fees, 500)

	def test_an_applicant_pays_the_application_fee(self):
		applicant = frappe.db.get_value(
			"Student Applicant",
			{"educore_applicant_user": ("is", "set"), "educore_fee_status": "Unpaid", "educore_fee_amount": (">", 0)},
			["name", "educore_applicant_user", "educore_fee_amount"],
			as_dict=True,
		)
		if not applicant:
			self.skipTest("no applicant with an unpaid fee")
		self.replies.append(reply(Result="000", TransToken="TOKEN-A", TransRef="RA"))
		frappe.set_user(applicant.educore_applicant_user)
		started = api.pay_application_fee(applicant.name)
		frappe.set_user("Administrator")
		self.replies.append(reply(Result="000", TransactionAmount=f"{flt(applicant.educore_fee_amount):.2f}", TransactionCurrency="NAD"))
		self.assertEqual(self._result(started["name"], applicant.educore_applicant_user)["status"], dpo.PAID)
		fee = frappe.db.get_value("Student Applicant", applicant.name, ["educore_fee_status", "educore_fee_voucher"], as_dict=True)
		self.assertEqual(fee.educore_fee_status, "Paid")
		self.assertEqual(frappe.db.get_value("Journal Entry", fee.educore_fee_voucher, "docstatus"), 1)

		# not the applicant's own: refused
		frappe.set_user(STUDENT_USER)
		self.assertRaises(frappe.PermissionError, api.pay_application_fee, applicant.name)
