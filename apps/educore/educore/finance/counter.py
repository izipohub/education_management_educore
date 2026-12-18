"""The fees counter: payments taken in person, each with a numbered receipt, and the cashier's daily cash-up.

- A cashier receipts a student's payment in cash, by card or by cheque (which the university takes is its own choice,
  Institution Settings > Fees office). The payment is booked at once, as a bank statement payment is
  (educore.finance.student_payments.receive): into the company's cash account, against the student's oldest unpaid
  invoices first. The receipt is numbered (RCT-YYYY-#####) and printed for the student.
- At the end of the day the cashier counts the cash, the card machine's batch total and the cheques, and submits the
  cash-up: what was receipted against what was counted. A difference above the university's limit needs the
  cashier's explanation. Once a cash-up is submitted, that cashier receipts nothing more that day.
- The holder of the "Cash-ups" approval (educore.access.approvals; Finance Officer by default) signs it off, or
  returns it with the reason for the cashier to count again. Nobody signs off their own cash-up.
- A receipt in error is reversed through the fees office's corrections (educore.finance.corrections), approved by
  Finance: never by the cashier who took it.
"""

import frappe
from frappe import _
from frappe.utils import flt, get_datetime, getdate, now_datetime, nowdate

from educore.access import approvals
from educore.institution import rules

RECEIPT_ROLES = ("Cashier",)
SIGN = "cash_up"
CASH, CARD, CHEQUE = "Cash", "Card", "Cheque"
ISSUED, REVERSED = "Issued", "Reversed"
SUBMITTED, SIGNED_OFF, RETURNED = "Submitted", "Signed off", "Returned"


def _has(roles, user: str | None = None) -> bool:
	return bool(set(frappe.get_roles(user)) & set(roles))


def _save(doc):
	doc.flags.educore_write = True
	doc.insert(ignore_permissions=True) if doc.is_new() else doc.save(ignore_permissions=True)
	return doc


def _nad(amount) -> str:
	return frappe.format(flt(amount), {"fieldtype": "Currency", "options": "NAD"})


def methods() -> list[str]:
	out = [CASH]
	if rules.on("counter_card"):
		out.append(CARD)
	if rules.on("counter_cheque"):
		out.append(CHEQUE)
	return out


def can_receipt(user: str | None = None) -> bool:
	return _has(RECEIPT_ROLES, user)


def _in_scope(student: str) -> bool:
	from educore.access.scope import campuses

	campus = frappe.db.get_value("Student", student, "campus")
	return not campus or campus in campuses()


def cash_account(company: str) -> str:
	account = frappe.get_cached_value("Company", company, "default_cash_account")
	if not account:
		frappe.throw(_("Finance has not set the cash account of {0}, where counter payments are booked").format(company))
	return account


def _cash_up_of(user: str, day) -> dict | None:
	return frappe.db.get_value("Cash Up", {"cashier": user, "date": getdate(day)}, ["name", "status"], as_dict=True)


# --- receipting -------------------------------------------------------------------------------------------------


def book(receipt, on=None) -> str:
	"""The receipt's payment, booked into the cash account against the student's oldest unpaid invoices"""
	from educore.finance.student_fees import _as_system
	from educore.finance.student_payments import receive

	customer = frappe.db.get_value("Student", receipt.student, "customer")
	if not customer:
		frappe.throw(_("{0} has no fee account to receive the payment").format(receipt.student))
	campus = receipt.campus
	company = (frappe.db.get_value("Campus", campus, "company") if campus else None) or frappe.defaults.get_global_default("company")
	with _as_system():
		entry = receive(
			customer,
			flt(receipt.amount),
			on or nowdate(),
			cash_account(company),
			company,
			receipt.name,
			_("Student fees, {0}: paid at the counter by {1} ({2})").format(receipt.student, receipt.method.lower(), receipt.name),
		)
	return entry.name


def take(student: str, method: str, amount: float, reference: str | None = None, remarks: str | None = None) -> str:
	user = frappe.session.user
	if not can_receipt(user):
		frappe.throw(_("Payments at the counter are taken by a cashier"), frappe.PermissionError)
	if not student or not frappe.db.exists("Student", student):
		frappe.throw(_("Choose the student"))
	if not _in_scope(student):
		frappe.throw(_("{0} studies on another campus").format(student), frappe.PermissionError)
	if method not in methods():
		frappe.throw(_("The counter does not take payment by {0}").format(_(method).lower()))
	amount = flt(amount, 2)
	if amount <= 0:
		frappe.throw(_("Enter the amount paid"))
	reference = (reference or "").strip()
	if method in (CARD, CHEQUE) and not reference:
		frappe.throw(_("Enter the card slip or cheque number"))
	done = _cash_up_of(user, nowdate())
	if done and done.status != RETURNED:
		frappe.throw(_("You have cashed up for today; take further payments tomorrow"))
	s = frappe.db.get_value("Student", student, ["student_name", "campus"], as_dict=True)
	receipt = frappe.new_doc("Counter Receipt")
	receipt.update(
		{
			"student": student,
			"student_name": s.student_name,
			"campus": s.campus,
			"method": method,
			"amount": amount,
			"reference": reference[:140] or None,
			"received_by": user,
			"received_on": now_datetime(),
			"status": ISSUED,
			"remarks": (remarks or "").strip() or None,
		}
	)
	_save(receipt)
	receipt.payment_entry = book(receipt)
	_save(receipt)
	return receipt.name


def receipts(user: str | None = None, day=None) -> list[dict]:
	"""A cashier's receipts on a day (today by default)"""
	day = getdate(day or nowdate())
	return frappe.get_all(
		"Counter Receipt",
		filters={"received_by": user or frappe.session.user, "received_on": ("between", (f"{day} 00:00:00", f"{day} 23:59:59.999999"))},
		fields=["name", "student", "student_name", "method", "amount", "reference", "received_on", "status", "cash_up", "payment_entry"],
		order_by="received_on asc",
	)


def expected(rows: list[dict]) -> dict:
	out = {CASH: 0.0, CARD: 0.0, CHEQUE: 0.0}
	for r in rows:
		if r["status"] == ISSUED:
			out[r["method"]] = flt(out[r["method"]] + flt(r["amount"]), 2)
	return out


def can_see(name: str, user: str | None = None) -> bool:
	"""The cashier who took it, the fees office, Finance and the auditor, and the student who paid"""
	user = user or frappe.session.user
	r = frappe.db.get_value("Counter Receipt", name, ["received_by", "student"], as_dict=True)
	if not r:
		return False
	if r.received_by == user or _has(("Student Fees Officer", "Finance Officer", "Bursar", "Internal Auditor"), user):
		return True
	return frappe.db.get_value("Student", r.student, "user") == user


def receipt_html(name: str) -> str:
	from educore.api.v1.documents import _e, _page

	r = frappe.get_doc("Counter Receipt", name)
	when = get_datetime(r.received_on)
	lines = [
		(_("Receipt number"), r.name),
		(_("Date"), when.strftime("%d %B %Y, %H:%M")),
		(_("Received from"), f"{r.student_name} ({r.student})"),
		(_("Amount"), _nad(r.amount)),
		(_("Paid by"), _(r.method) + (f", {r.reference}" if r.reference else "")),
		(_("Received by"), frappe.utils.get_fullname(r.received_by)),
	]
	rows = "".join(f"<tr><td class='k'>{_e(k)}</td><td><b>{_e(v)}</b></td></tr>" for k, v in lines)
	void = f"<p><b>{_e(_('This receipt was reversed.'))}</b></p>" if r.status == REVERSED else ""
	body = (
		f"<h1 class='letter'>{_e(_('Receipt'))}</h1>{void}<div class='box'><div class='cap'>{_e(_('Payment received'))}</div><table>{rows}</table></div>"
		f"<p>{_e(_('Received towards student fees and set against the oldest amounts owed. Keep this receipt.'))}</p>"
	)
	return _page(_("Fees office"), body)


# --- cash-up ----------------------------------------------------------------------------------------------------


def today(user: str | None = None) -> dict:
	"""The cashier's day: receipts, what they add up to, and the cash-up if submitted"""
	user = user or frappe.session.user
	rows = receipts(user)
	for r in rows:
		r["received_on"] = str(r["received_on"])
	cash_up = _cash_up_of(user, nowdate())
	return {
		"receipts": rows,
		"expected": expected(rows),
		"cash_up": _row(frappe.get_doc("Cash Up", cash_up.name)) if cash_up else None,
	}


def cash_up(counted_cash: float = 0, counted_card: float = 0, counted_cheque: float = 0, note: str | None = None) -> str:
	user = frappe.session.user
	if not can_receipt(user):
		frappe.throw(_("Cash-ups are a cashier's"), frappe.PermissionError)
	day = nowdate()
	rows = [r for r in receipts(user, day)]
	if not rows:
		frappe.throw(_("You have taken no payments today"))
	existing = _cash_up_of(user, day)
	if existing and existing.status != RETURNED:
		frappe.throw(_("You have cashed up for today already"))
	want = expected(rows)
	counted = {CASH: flt(counted_cash, 2), CARD: flt(counted_card, 2), CHEQUE: flt(counted_cheque, 2)}
	if any(v < 0 for v in counted.values()):
		frappe.throw(_("A count is never below zero"))
	variance = flt(sum(counted.values()) - sum(want.values()), 2)
	note = (note or "").strip()
	if abs(variance) > flt(rules.number("cash_up_note_over")) and not note:
		frappe.throw(_("The count is {0} out: explain the difference").format(_nad(variance)))
	doc = frappe.get_doc("Cash Up", existing.name) if existing else frappe.new_doc("Cash Up")
	doc.update(
		{
			"cashier": user,
			"cashier_name": frappe.utils.get_fullname(user),
			"date": day,
			"campus": frappe.db.get_value("Counter Receipt", rows[0]["name"], "campus"),
			"receipts": len([r for r in rows if r["status"] == ISSUED]),
			"expected_cash": want[CASH],
			"expected_card": want[CARD],
			"expected_cheque": want[CHEQUE],
			"counted_cash": counted[CASH],
			"counted_card": counted[CARD],
			"counted_cheque": counted[CHEQUE],
			"variance": variance,
			"note": note or None,
			"status": SUBMITTED,
			"submitted_on": now_datetime(),
			"decision_note": None,
		}
	)
	_save(doc)
	for r in rows:
		if not r["cash_up"]:
			frappe.db.set_value("Counter Receipt", r["name"], "cash_up", doc.name)
	message = _("{0} receipts, {1} out").format(doc.receipts, _nad(variance)) if variance else _("{0} receipts, no difference").format(doc.receipts)
	_tell([u for u in approvals.users_holding(SIGN) if u != user], _("Cash-up to sign off: {0}").format(doc.cashier_name), message, doc, "cash-ups")
	return doc.name


def _tell(users, subject: str, message: str, doc, tab: str):
	from educore import notifications

	for user in set(users):
		notifications.post(user, subject, message, f"/counter?tab={tab}", doc)


def can_sign(doc, user: str | None = None) -> bool:
	user = user or frappe.session.user
	return doc.status == SUBMITTED and doc.cashier != user and approvals.can(SIGN, user)


def _decide(name: str, status: str, note: str | None):
	doc = frappe.get_doc("Cash Up", name)
	if doc.cashier == frappe.session.user:
		frappe.throw(_("Your own cash-up is signed off by someone else"), frappe.PermissionError)
	approvals.require(SIGN)
	if doc.status != SUBMITTED:
		frappe.throw(_("This cash-up is not waiting to be signed off"))
	from educore.access.scope import campuses

	if doc.campus and doc.campus not in campuses():
		frappe.throw(_("This cash-up is another campus's"), frappe.PermissionError)
	doc.update({"status": status, "decision_note": (note or "").strip() or None})
	if status == SIGNED_OFF:
		doc.update({"signed_off_by": frappe.session.user, "signed_off_on": now_datetime()})
	_save(doc)
	return doc


def sign_off(name: str, note: str | None = None):
	_decide(name, SIGNED_OFF, note)


def return_cash_up(name: str, reason: str):
	if not (reason or "").strip():
		frappe.throw(_("Say why the cash-up goes back"))
	doc = _decide(name, RETURNED, reason)
	_tell([doc.cashier], _("Your cash-up of {0} was returned").format(frappe.format(doc.date, {"fieldtype": "Date"})), doc.decision_note, doc, "today")


CASH_UP_FIELDS = [
	"name", "cashier", "cashier_name", "date", "campus", "receipts", "status", "expected_cash", "expected_card", "expected_cheque",
	"counted_cash", "counted_card", "counted_cheque", "variance", "note", "submitted_on", "signed_off_by", "signed_off_on", "decision_note",
]


def _row(doc, user: str | None = None) -> dict:
	out = {f: doc.get(f) for f in CASH_UP_FIELDS}
	for f in ("date", "submitted_on", "signed_off_on"):
		out[f] = str(out[f]) if out[f] else None
	out["can_sign"] = can_sign(doc, user)
	return out


def cash_ups(user: str | None = None, limit: int = 60) -> list[dict]:
	"""Recent cash-ups for Finance, those waiting first, within the user's campuses"""
	from educore.access.scope import campuses

	allowed = campuses()
	rows = frappe.get_all("Cash Up", fields=["name", "status"], order_by="date desc, modified desc", limit=limit)
	rows.sort(key=lambda r: r.status != SUBMITTED)
	out = []
	for r in rows:
		doc = frappe.get_doc("Cash Up", r.name)
		if doc.campus and doc.campus not in allowed:
			continue
		out.append(_row(doc, user))
	return out


def to_sign(user: str | None = None) -> int:
	user = user or frappe.session.user
	if not approvals.can(SIGN, user):
		return 0
	return sum(1 for c in cash_ups(user) if c["can_sign"])
