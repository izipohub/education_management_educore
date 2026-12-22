"""Paying online through DPO (card, and what else DPO offers the university on its page, such as instant EFT).

- A student pays towards their fees from My studies; an applicant pays the application fee from their application.
  The person chooses Pay online, EduCore asks DPO for a payment (createToken) with the Online Payment's number as
  the university's reference, and sends them to DPO's page. Card details never reach EduCore.
- When they come back, and every ten minutes for payments still open, EduCore asks DPO what happened
  (verifyToken). Only DPO's answer counts, never the return address: a payment is booked once DPO says it is paid,
  for the amount and currency it was started for, and never twice.
- Booking is the same as for a payment found on the bank statement: student fees as a Payment Entry against the
  oldest unpaid invoices (what is left an advance), the application fee as a Journal Entry to Application Fees;
  both to the ERPNext bank account Finance keeps for DPO (Online Payment Settings), from which Finance records the
  transfer when DPO settles into the university's bank, and DPO's commission.
- A payment DPO declines, the person cancels, or that passes its time limit is marked so; nothing is booked.
- A payment made while DPO is in test mode (its sandbox) moves no money: it is marked Test and never booked, even
  when DPO's test system says paid.

DPO's API: XML over HTTPS (API v6), the company token from the university's DPO merchant account. Result codes:
000 paid; 001, 003, 005, 007, 900 not finished yet; 901 declined; 903 time limit passed; 904 cancelled; anything
else is noted for Finance.
"""

import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

import frappe
import requests
from frappe import _
from frappe.utils import add_to_date, flt, get_datetime, now_datetime
from educore.institution import money

SETTINGS = "Online Payment Settings"
DOCTYPE = "Online Payment"
LIVE = "https://secure.3gdirectpay.com"
SANDBOX = "https://secure1.sandbox.directpay.online"
FEES, APPLICATION = "Student fees", "Application fee"
STARTED, PAID, NOT_PAID, CANCELLED, EXPIRED = "Started", "Paid", "Not paid", "Cancelled", "Expired"
#: DPO answered something EduCore cannot act on by itself (another amount or currency, an unknown code): Finance
#: books it as received or closes it, with a reason; the poller leaves it alone
ATTENTION, CLOSED = "Needs attention", "Closed"
#: who resolves a payment that needs attention
FINANCE_ROLES = ("Bursar", "Finance Officer", "Accounts Manager")
#: expired payments still waiting at DPO (pending at the bank) are asked about again for this many days
RECHECK_DAYS = 7
#: paid on DPO's test (sandbox) system: no money moved, so nothing is booked
TEST = "Test"
PAID_CODE = "000"
WAITING_CODES = ("001", "003", "005", "007", "900")
OUTCOME = {"901": NOT_PAID, "903": EXPIRED, "904": CANCELLED}
#: the smallest and largest amount one payment may be (a typing slip is not sent to DPO)
def limits() -> tuple[float, float]:
	"""The smallest and largest online payment (Institution Settings; default 10 to 500,000)"""
	from educore.institution import rules

	return rules.number("online_payment_lowest") or 10.0, rules.number("online_payment_highest") or 500000.0


class DPOError(Exception):
	pass


def settings():
	return frappe.get_cached_doc(SETTINGS)


def enabled() -> bool:
	s = settings()
	return bool(s.enabled and s.bank_account and s.get_password("company_token", raise_exception=False))


def _host(test: bool) -> str:
	return SANDBOX if test else LIVE


def call(request: str, body: str, test: bool | None = None, token: str | None = None) -> dict:
	"""One API3G request to DPO; the reply's top-level elements as a dict"""
	s = settings()
	test = s.test_mode if test is None else test
	token = token or s.get_password("company_token", raise_exception=False)
	if not token:
		raise DPOError(_("The DPO company token is not set"))
	xml = (
		'<?xml version="1.0" encoding="utf-8"?><API3G>'
		f"<CompanyToken>{escape(token)}</CompanyToken><Request>{request}</Request>{body}</API3G>"
	)
	try:
		response = requests.post(f"{_host(test)}/API/v6/", data=xml.encode(), headers={"Content-Type": "application/xml"}, timeout=30)
	except requests.RequestException as e:
		raise DPOError(_("DPO could not be reached: {0}").format(type(e).__name__)) from e
	text = response.text or ""
	if "<!DOCTYPE" in text or "<!ENTITY" in text:
		raise DPOError(_("DPO's reply was not understood"))
	try:
		root = ET.fromstring(text)
	except ET.ParseError as e:
		raise DPOError(_("DPO's reply was not understood (HTTP {0})").format(response.status_code)) from e
	return {child.tag: (child.text or "").strip() for child in root}


def _tag(name: str, value) -> str:
	return f"<{name}>{escape(str(value))}</{name}>" if value not in (None, "") else ""


# --- starting a payment ---------------------------------------------------------------------------------


def start(purpose: str, amount: float, user: str, student: str | None = None, applicant: str | None = None) -> dict:
	"""A payment on DPO's page: {"name", "url"} to send the person to"""
	from educore.academics.notify import app_url

	if not enabled():
		frappe.throw(_("Paying online is not available yet"))
	s = settings()
	check_currency(s)
	amount = round(flt(amount), 2)
	lowest, highest = limits()
	if amount < lowest or amount > highest:
		frappe.throw(_("Pay between {0} and {1} at a time").format(money.fmt(lowest), money.fmt(highest)))
	payer, email, customer = _payer(purpose, student, applicant)
	doc = frappe.get_doc(
		{
			"doctype": DOCTYPE,
			"purpose": purpose,
			"student": student,
			"applicant": applicant,
			"customer": customer,
			"payer_name": payer.get("name"),
			"amount": amount,
			"currency": s.currency or money.currency(),
			"status": STARTED,
			"started_by": user,
			"test_mode": 1 if s.test_mode else 0,
		}
	).insert(ignore_permissions=True)
	what = _("Student fees {0}").format(student) if purpose == FEES else _("Application fee {0}").format(applicant)
	back = app_url(f"payment-return?ref={doc.name}")
	body = (
		"<Transaction>"
		+ _tag("PaymentAmount", f"{amount:.2f}")
		+ _tag("PaymentCurrency", doc.currency)
		+ _tag("CompanyRef", doc.name)
		+ _tag("RedirectURL", back)
		+ _tag("BackURL", back)
		+ _tag("CompanyRefUnique", 1)
		+ _tag("PTL", s.time_limit_hours or 5)
		+ _tag("customerFirstName", payer.get("first"))
		+ _tag("customerLastName", payer.get("last"))
		+ _tag("customerEmail", email)
		+ "</Transaction><Services><Service>"
		+ _tag("ServiceType", s.service_type)
		+ _tag("ServiceDescription", what[:100])
		+ _tag("ServiceDate", now_datetime().strftime("%Y/%m/%d %H:%M"))
		+ "</Service></Services>"
	)
	try:
		reply = call("createToken", body)
	except DPOError as e:
		_close(doc.name, NOT_PAID, None, str(e))
		frappe.throw(_("Paying online is not working just now: {0}. Try again later, or pay by EFT.").format(e))
	if reply.get("Result") != PAID_CODE or not reply.get("TransToken"):
		_close(doc.name, NOT_PAID, reply.get("Result"), reply.get("ResultExplanation"))
		frappe.log_error(title="DPO createToken refused", message=f"{doc.name}: {reply}")
		frappe.throw(_("DPO did not accept the payment ({0}). Try again later, or pay by EFT.").format(reply.get("ResultExplanation") or reply.get("Result")))
	frappe.db.set_value(DOCTYPE, doc.name, {"trans_token": reply["TransToken"], "trans_ref": reply.get("TransRef")}, update_modified=False)
	return {"name": doc.name, "url": f"{_host(bool(s.test_mode))}/payv2.php?ID={reply['TransToken']}"}


def _payer(purpose: str, student: str | None, applicant: str | None) -> tuple[dict, str | None, str | None]:
	if purpose == FEES:
		row = frappe.db.get_value("Student", student, ["first_name", "last_name", "student_name", "student_email_id", "customer"], as_dict=True)
		if not row or not row.customer:
			frappe.throw(_("Your fee account is not open yet: pay once your registration is approved, or by EFT"))
		return {"name": row.student_name, "first": row.first_name, "last": row.last_name}, row.student_email_id, row.customer
	row = frappe.db.get_value("Student Applicant", applicant, ["first_name", "last_name", "title", "student_email_id"], as_dict=True)
	return {"name": row.title or row.first_name, "first": row.first_name, "last": row.last_name}, row.student_email_id, None


def _close(name: str, status: str, code: str | None, text: str | None):
	frappe.db.set_value(DOCTYPE, name, {"status": status, "result_code": code, "result_text": text, "checked_on": now_datetime()}, update_modified=False)


# --- finding out what happened ---------------------------------------------------------------------------


def check_currency(s=None):
	"""DPO's currency is the currency of the account its money is booked to: a payment in another currency would be
	booked one-for-one against fees in the company's currency"""
	s = s or settings()
	if not s.bank_account:
		return
	gl = frappe.db.get_value("Bank Account", s.bank_account, "account")
	currency = frappe.db.get_value("Account", gl, "account_currency") if gl else None
	if currency and (s.currency or "").upper() != currency.upper():
		frappe.throw(
			_("Online payments are set up in {0}, but the bank account they are booked to is in {1}: Finance sets them to match").format(
				s.currency, currency
			)
		)


def check(name: str, again: bool = False) -> str:
	"""Ask DPO about a payment still open and act on the answer; its status after. again: an expired payment that was
	still waiting at DPO (pending at the bank), asked once more"""
	row = frappe.db.get_value(DOCTYPE, name, ["status", "trans_token", "test_mode", "creation"], as_dict=True)
	if not row or row.status not in ((STARTED, EXPIRED) if again else (STARTED,)) or not row.trans_token:
		return row.status if row else None
	try:
		reply = call("verifyToken", _tag("TransactionToken", row.trans_token), test=bool(row.test_mode))
	except DPOError as e:
		frappe.db.set_value(DOCTYPE, name, {"result_text": str(e), "checked_on": now_datetime()}, update_modified=False)
		return STARTED
	code = reply.get("Result")
	if code == PAID_CODE:
		return _paid(name, reply)
	if code in OUTCOME:
		_close(name, OUTCOME[code], code, reply.get("ResultExplanation"))
		return OUTCOME[code]
	values = {"result_code": code, "result_text": reply.get("ResultExplanation"), "checked_on": now_datetime()}
	if code not in WAITING_CODES:
		# neither paid, failed nor waiting: Finance looks at it in DPO's portal; no longer asked every ten minutes
		values["status"] = ATTENTION
		values["note"] = _("DPO answered {0}: {1}. Check it in DPO's portal, then book it as received or close it.").format(
			code, reply.get("ResultExplanation") or ""
		)
	elif row.status == EXPIRED:
		frappe.db.set_value(DOCTYPE, name, {"checked_on": now_datetime()}, update_modified=False)
		return EXPIRED  # still waiting at the bank: asked again tomorrow, for a week
	limit = (settings().time_limit_hours or 5) + 1
	if code in WAITING_CODES and get_datetime(row.creation) < add_to_date(now_datetime(), hours=-max(limit, 24)):
		values["status"] = EXPIRED  # long past DPO's own time limit: given up
	frappe.db.set_value(DOCTYPE, name, values, update_modified=False)
	return values.get("status", STARTED)


def _paid(name: str, reply: dict) -> str:
	from educore.finance.student_fees import _as_system

	doc = frappe.get_doc(DOCTYPE, name, for_update=True)
	if doc.status in (PAID, CLOSED):
		return doc.status
	amount, currency = reply.get("TransactionAmount"), reply.get("TransactionCurrency")
	if (amount and abs(flt(amount) - flt(doc.amount)) > 0.009) or (currency and currency != doc.currency):
		doc.db_set(
			{
				"status": ATTENTION,
				"result_code": PAID_CODE,
				"result_text": reply.get("ResultExplanation"),
				"checked_on": now_datetime(),
				"note": _("DPO says {0} {1} was paid, not {2} {3}: not booked, check it in DPO's portal.").format(currency, amount, doc.currency, doc.amount),
			},
			update_modified=False,
		)
		return ATTENTION
	if doc.test_mode:
		# DPO's sandbox: no money moved, so nothing is booked and the person's balance stays as it was
		doc.db_set(
			{
				"status": TEST,
				"result_code": PAID_CODE,
				"result_text": reply.get("ResultExplanation"),
				"checked_on": now_datetime(),
				"note": _("A test payment on DPO's test system: no money moved, so nothing was booked."),
			},
			update_modified=False,
		)
		return TEST
	with _as_system():
		voucher_type, voucher, note = _book(doc)
	doc.db_set(
		{
			"status": PAID,
			"paid_on": now_datetime(),
			"result_code": PAID_CODE,
			"result_text": reply.get("ResultExplanation"),
			"checked_on": now_datetime(),
			"voucher_type": voucher_type,
			"voucher": voucher,
			"note": note,
		},
		update_modified=False,
	)
	_tell(doc)
	return PAID


def _book(doc) -> tuple[str, str, str | None]:
	from educore.admissions import fees
	from educore.finance.student_payments import receive

	account = settings().bank_account
	bank_gl, company = frappe.db.get_value("Bank Account", account, ["account", "company"])
	reference = doc.trans_ref or doc.name
	if doc.purpose == FEES:
		entry = receive(doc.customer, flt(doc.amount), now_datetime().date(), bank_gl, company, reference, _("Student fees, {0}: paid online ({1})").format(doc.student, doc.name))
		return "Payment Entry", entry.name, None
	applicant = frappe.get_doc("Student Applicant", doc.applicant)
	entry = fees.book_fee(applicant, flt(doc.amount), now_datetime().date(), bank_gl, company, reference)
	if fees.settled(applicant):
		return "Journal Entry", entry.name, _("The application fee was already settled: refund this payment.")
	values = {
		"educore_fee_status": "Paid",
		"educore_fee_amount": flt(doc.amount),
		"educore_fee_paid_on": now_datetime().date(),
		"educore_fee_voucher": entry.name,
		"educore_fee_note": None,
	}
	frappe.db.set_value("Student Applicant", doc.applicant, values)
	applicant.add_comment("Info", _("Application fee paid online: {0} ({1})").format(entry.name, doc.name))
	return "Journal Entry", entry.name, None


def _tell(doc):
	from educore import notifications

	link = "/application" if doc.purpose == APPLICATION else "/my-studies/fees"
	notifications.post(
		doc.started_by,
		_("Payment received: {0}").format(money.fmt(doc.amount)),
		_("Your {0} payment {1} was received. Thank you.").format(_(doc.purpose).lower(), doc.name),
		link,
		doc,
	)


def check_open():
	"""Every ten minutes: payments still open (the person may have closed the page before coming back)"""
	if not frappe.db.exists(DOCTYPE, {"status": STARTED}):
		return
	for name in frappe.get_all(DOCTYPE, filters={"status": STARTED, "trans_token": ("is", "set")}, pluck="name", order_by="creation asc", limit=200):
		try:
			check(name)
			frappe.db.commit()
		except Exception:
			frappe.db.rollback()
			frappe.log_error(title=f"DPO check {name}")


def recheck_expired():
	"""Daily: a payment given up while still waiting at DPO (pending at the bank) is asked about once a day for a week,
	because some settle late: the money would otherwise reach the university and never be booked"""
	since = add_to_date(now_datetime(), days=-RECHECK_DAYS)
	for name in frappe.get_all(
		DOCTYPE,
		filters={"status": EXPIRED, "result_code": ("in", WAITING_CODES), "creation": (">=", since), "trans_token": ("is", "set")},
		pluck="name",
	):
		try:
			check(name, again=True)
			if not frappe.flags.in_test:
				frappe.db.commit()
		except Exception:
			frappe.db.rollback()
			frappe.log_error(title=f"DPO re-check {name}")


def resolve(name: str, book: bool, reason: str) -> str:
	"""Finance, after checking DPO's portal: book a payment that needs attention (or expired) as received, or close
	it. Who and why are kept on the payment."""
	from frappe.utils import get_fullname

	from educore.finance.student_fees import _as_system

	if not set(frappe.get_roles()) & set(FINANCE_ROLES):
		frappe.throw(_("Finance resolves an online payment"), frappe.PermissionError)
	reason = (reason or "").strip()
	if not reason:
		frappe.throw(_("Say what DPO's portal shows"))
	doc = frappe.get_doc(DOCTYPE, name, for_update=True)
	if doc.status not in (ATTENTION, EXPIRED):
		frappe.throw(_("{0} is {1}: only a payment that needs attention or expired is resolved here").format(name, _(doc.status).lower()))
	who = _("{0} by {1}: {2}").format(_("Booked as received") if book else _("Closed"), get_fullname(frappe.session.user), reason[:500])
	if not book:
		doc.db_set({"status": CLOSED, "note": f"{doc.note or ''}\n{who}".strip(), "checked_on": now_datetime()}, update_modified=False)
		return CLOSED
	if doc.test_mode:
		frappe.throw(_("A test payment moved no money: close it instead"))
	with _as_system():
		voucher_type, voucher, note = _book(doc)
	doc.db_set(
		{
			"status": PAID,
			"paid_on": now_datetime(),
			"voucher_type": voucher_type,
			"voucher": voucher,
			"note": "\n".join(x for x in (doc.note, who, note) if x),
			"checked_on": now_datetime(),
		},
		update_modified=False,
	)
	_tell(doc)
	return PAID
