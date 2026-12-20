"""The fees office's corrections, asked for by the Student Fees Officer and approved by Finance.

- Reversing a payment: a deposit, a counter receipt or an online payment recorded against the wrong student. On
  approval the payment is cancelled: a bank deposit goes back to the deposits waiting to be assigned, or is recorded
  at once for the student it belongs to; a counter or online payment is recorded again for the right student (the
  money is the university's, so it must belong to someone). A counter receipt is reversed outright only before its
  cash-up, when the cash is handed back.
- Adjusting a student's fees: a credit against an invoice (a credit note on its fee lines) or a further charge (one of
  the university's fee categories).
- A payment arrangement: instalments the student agrees to pay on what they owe, within the university's longest
  term (Institution Settings > Fees office). While the student keeps to it (what they have paid since it began covers
  every instalment due by today), registration and clearance allow for the debt it covers, if the university says
  so. A student behind on it is flagged to the fees office; it ends once paid.
- The holder of the "Fee adjustments" approval (educore.access.approvals; Finance Officer by default) approves or
  declines each; nobody approves what they asked for.
"""

import frappe
from frappe import _
from frappe.utils import add_months, cint, flt, getdate, now_datetime, nowdate

from educore.access import approvals
from educore.institution import rules

REQUEST_ROLES = ("Student Fees Officer", "Finance Officer", "Bursar")
APPROVAL = "fee_correction"
REVERSAL, ADJUSTMENT, ARRANGEMENT = "Payment Reversal", "Fee Adjustment", "Payment Arrangement"
DOCTYPES = (REVERSAL, ADJUSTMENT, ARRANGEMENT)
REQUESTED, APPROVED, DECLINED, WITHDRAWN, ENDED = "Requested", "Approved", "Declined", "Withdrawn", "Ended"
CREDIT, CHARGE = "Credit", "Charge"
KEPT, BEHIND, COMPLETED = "Kept", "Behind", "Completed"


def _has(roles, user: str | None = None) -> bool:
	return bool(set(frappe.get_roles(user)) & set(roles))


def _save(doc):
	doc.flags.educore_write = True
	doc.insert(ignore_permissions=True) if doc.is_new() else doc.save(ignore_permissions=True)
	return doc


def _nad(amount) -> str:
	return frappe.format(flt(amount), {"fieldtype": "Currency", "options": "NAD"})


def can_request(user: str | None = None) -> bool:
	return _has(REQUEST_ROLES, user)


def _require_request():
	if not can_request():
		frappe.throw(_("Corrections to fees are asked for by the fees office"), frappe.PermissionError)


def _student(student: str) -> dict:
	from educore.access.scope import campuses

	s = frappe.db.get_value("Student", student, ["name", "student_name", "campus", "customer"], as_dict=True) if student else None
	if not s:
		frappe.throw(_("Choose the student"))
	if s.campus and s.campus not in campuses():
		frappe.throw(_("{0} studies on another campus").format(student), frappe.PermissionError)
	return s


def _reason(reason: str | None) -> str:
	reason = (reason or "").strip()
	if not reason:
		frappe.throw(_("Give the reason"))
	return reason


def _new(doctype: str, values: dict) -> str:
	doc = frappe.new_doc(doctype)
	doc.update({**values, "status": REQUESTED, "requested_by": frappe.session.user, "requested_on": now_datetime()})
	_save(doc)
	_tell(
		[u for u in approvals.users_holding(APPROVAL) if u != frappe.session.user],
		_("{0} to approve: {1}").format(_(doctype), doc.student_name),
		describe(doc),
		doc,
	)
	return doc.name


def _tell(users, subject: str, message: str, doc):
	from educore import notifications

	for user in set(users):
		notifications.post(user, subject, message, "/fee-corrections", doc)


def describe(doc) -> str:
	if doc.doctype == REVERSAL:
		to = _(", to be recorded for {0}").format(doc.reassign_to) if doc.reassign_to else ""
		return _("Reverse {0} ({1}){2}").format(_nad(doc.amount), doc.payment_entry, to)
	if doc.doctype == ADJUSTMENT:
		if doc.kind == CREDIT:
			return _("Credit {0} against {1}").format(_nad(doc.amount), doc.invoice)
		return _("Charge {0}: {1}").format(_nad(doc.amount), doc.item)
	return _("{0} in {1} instalments, the last on {2}").format(
		_nad(doc.total), len(doc.instalments), frappe.format(doc.instalments[-1].due_date, {"fieldtype": "Date"}) if doc.instalments else ""
	)


# --- reversing a payment ------------------------------------------------------------------------------------------


def source_of(payment_entry: str) -> dict:
	"""Where a payment came from: the bank line, the counter receipt or the online payment"""
	bank = frappe.db.get_value("Bank Transaction Payments", {"payment_document": "Payment Entry", "payment_entry": payment_entry}, "parent")
	receipt = frappe.db.get_value("Counter Receipt", {"payment_entry": payment_entry, "status": "Issued"}, ["name", "cash_up"], as_dict=True)
	online = frappe.db.get_value("Online Payment", {"voucher_type": "Payment Entry", "voucher": payment_entry}, "name")
	if receipt:
		return {"source": "Counter", "counter_receipt": receipt.name, "cashed_up": bool(receipt.cash_up)}
	if bank:
		return {"source": "Bank statement", "bank_transaction": bank}
	if online:
		return {"source": "Online", "online_payment": online}
	return {"source": "Other"}


def request_reversal(payment_entry: str, reason: str, reassign_to: str | None = None) -> str:
	_require_request()
	pe = frappe.db.get_value(
		"Payment Entry", payment_entry, ["name", "docstatus", "payment_type", "party_type", "party", "paid_amount"], as_dict=True
	) if payment_entry else None
	if not pe or pe.docstatus != 1 or pe.payment_type != "Receive" or pe.party_type != "Customer":
		frappe.throw(_("Choose a payment received from a student"))
	student = frappe.db.get_value("Student", {"customer": pe.party}, "name")
	if not student:
		frappe.throw(_("{0} is not a student's payment").format(payment_entry))
	s = _student(student)
	if frappe.db.exists(REVERSAL, {"payment_entry": payment_entry, "status": REQUESTED}):
		frappe.throw(_("Reversing {0} is asked for already").format(payment_entry))
	if reassign_to:
		if reassign_to == student:
			frappe.throw(_("The payment is {0}'s already").format(student))
		_student(reassign_to)
	src = source_of(payment_entry)
	if src["source"] in ("Online", "Other") and not reassign_to:
		frappe.throw(_("Say which student the payment belongs to: the money was received and stays recorded"))
	if src["source"] == "Counter" and src["cashed_up"] and not reassign_to:
		frappe.throw(_("The receipt is in a cash-up already: say which student the payment belongs to"))
	return _new(
		REVERSAL,
		{
			"payment_entry": payment_entry,
			"student": student,
			"student_name": s.student_name,
			"amount": flt(pe.paid_amount),
			"source": src["source"],
			"bank_transaction": src.get("bank_transaction"),
			"counter_receipt": src.get("counter_receipt"),
			"reassign_to": reassign_to or None,
			"reason": _reason(reason),
		},
	)


def _apply_reversal(doc):
	from educore.finance import counter
	from educore.finance.student_fees import _as_system
	from educore.finance.student_payments import receive, record_payment

	with _as_system():
		pe = frappe.get_doc("Payment Entry", doc.payment_entry)
		if pe.docstatus != 1:
			frappe.throw(_("{0} is cancelled already").format(pe.name))
		pe.flags.ignore_permissions = True
		pe.cancel()
		if doc.counter_receipt:
			frappe.db.set_value("Counter Receipt", doc.counter_receipt, "status", counter.REVERSED)
	if not doc.reassign_to:
		return None
	if doc.source == "Bank statement" and doc.bank_transaction:
		return record_payment(doc.reassign_to, doc.bank_transaction)
	if doc.source == "Counter" and doc.counter_receipt:
		old = frappe.get_doc("Counter Receipt", doc.counter_receipt)
		s = frappe.db.get_value("Student", doc.reassign_to, ["student_name", "campus"], as_dict=True)
		new = frappe.new_doc("Counter Receipt")
		new.update(
			{
				"student": doc.reassign_to,
				"student_name": s.student_name,
				"campus": old.campus,
				"method": old.method,
				"amount": old.amount,
				"reference": old.reference,
				"received_by": old.received_by,
				"received_on": old.received_on,
				"status": counter.ISSUED,
				"cash_up": old.cash_up,
				"remarks": _("Replaces {0} ({1})").format(old.name, doc.name),
			}
		)
		_save(new)
		new.payment_entry = counter.book(new, on=getdate(old.received_on))
		_save(new)
		return new.payment_entry
	customer = frappe.db.get_value("Student", doc.reassign_to, "customer")
	if not customer:
		frappe.throw(_("{0} has no fee account to receive the payment").format(doc.reassign_to))
	with _as_system():
		entry = receive(
			customer, flt(pe.paid_amount), pe.posting_date, pe.paid_to, pe.company, pe.reference_no or pe.name,
			_("Student fees, {0}: recorded again from {1} ({2})").format(doc.reassign_to, pe.name, doc.name),
		)
	online = frappe.db.get_value("Online Payment", {"voucher_type": "Payment Entry", "voucher": pe.name}, "name")
	if online:
		frappe.db.set_value("Online Payment", online, {"voucher": entry.name, "student": doc.reassign_to, "customer": customer})
	return entry.name


# --- adjusting fees -----------------------------------------------------------------------------------------------


def fee_items() -> list[str]:
	return frappe.get_all("Fee Category", pluck="name", order_by="name asc")


def creditable(invoice: str) -> float:
	"""What of the invoice is not credited yet"""
	from educore.finance.student_fees import credited

	total = flt(frappe.db.get_value("Sales Invoice", invoice, "grand_total"))
	return flt(total - sum(credited(invoice).values()), 2)


def request_adjustment(student: str, kind: str, amount: float, reason: str, invoice: str | None = None, item: str | None = None) -> str:
	_require_request()
	s = _student(student)
	amount = flt(amount, 2)
	if amount <= 0:
		frappe.throw(_("Enter the amount"))
	if kind == CREDIT:
		inv = frappe.db.get_value("Sales Invoice", invoice, ["customer", "docstatus", "is_return"], as_dict=True) if invoice else None
		if not inv or inv.customer != s.customer or inv.docstatus != 1 or inv.is_return:
			frappe.throw(_("Choose one of the student's invoices"))
		left = creditable(invoice)
		if amount > left:
			frappe.throw(_("At most {0} of {1} can still be credited").format(_nad(left), invoice))
		item = None
	elif kind == CHARGE:
		if item not in fee_items():
			frappe.throw(_("Choose the fee to charge"))
		invoice = None
	else:
		frappe.throw(_("Choose a credit or a charge"))
	return _new(
		ADJUSTMENT,
		{"student": student, "student_name": s.student_name, "kind": kind, "invoice": invoice, "item": item, "amount": amount, "reason": _reason(reason)},
	)


def _apply_adjustment(doc):
	from educore.finance import charges
	from educore.finance.student_fees import _as_system, credit_note, split

	if doc.kind == CHARGE:
		campus = frappe.db.get_value("Student", doc.student, "campus")
		doc.charge_invoice = charges.invoice(doc.student, campus, doc.item, doc.reason, doc.amount, _("Fee adjustment {0}").format(doc.name))
		return
	if doc.amount > creditable(doc.invoice):
		frappe.throw(_("{0} has less left to credit now; ask again").format(doc.invoice))
	with _as_system():
		inv = frappe.get_doc("Sales Invoice", doc.invoice)
		base = sum(flt(i.amount) for i in inv.items)
		doc.credit_note = credit_note(inv, split(inv.items, flt(doc.amount), base), _("Fee adjustment {0}: {1}").format(doc.name, doc.reason)[:140])


# --- payment arrangements -------------------------------------------------------------------------------------------


def request_arrangement(student: str, instalments: list[dict], reason: str) -> str:
	from educore.finance.clearance import owing

	_require_request()
	if not rules.on("arrangements_allowed"):
		frappe.throw(_("The university does not agree payment arrangements"))
	s = _student(student)
	owed = owing(student)
	if owed <= 0:
		frappe.throw(_("{0} owes nothing").format(s.student_name))
	if frappe.db.exists(ARRANGEMENT, {"student": student, "status": ("in", (REQUESTED, APPROVED))}):
		frappe.throw(_("{0} has a payment arrangement already").format(s.student_name))
	rows, seen = [], set()
	today = getdate(nowdate())
	last = getdate(add_months(today, cint(rules.number("arrangement_max_months")) or 6))
	for raw in instalments or []:
		r = frappe._dict(raw)
		if not r.due_date or flt(r.amount) <= 0:
			frappe.throw(_("Each instalment needs its date and amount"))
		due = getdate(r.due_date)
		if due < today:
			frappe.throw(_("An instalment falls due today or later"))
		if due > last:
			frappe.throw(_("The last instalment falls due by {0}").format(frappe.format(last, {"fieldtype": "Date"})))
		if due in seen:
			frappe.throw(_("Two instalments fall due on the same day"))
		seen.add(due)
		rows.append({"due_date": due, "amount": flt(r.amount, 2)})
	if not rows:
		frappe.throw(_("Add the instalments"))
	rows.sort(key=lambda r: r["due_date"])
	total = flt(sum(r["amount"] for r in rows), 2)
	if total > owed:
		frappe.throw(_("The instalments add up to {0}, more than the {1} owed").format(_nad(total), _nad(owed)))
	doc = frappe.new_doc(ARRANGEMENT)
	doc.update({"student": student, "student_name": s.student_name, "owing": owed, "total": total, "reason": _reason(reason)})
	for r in rows:
		doc.append("instalments", r)
	doc.update({"status": REQUESTED, "requested_by": frappe.session.user, "requested_on": now_datetime()})
	_save(doc)
	_tell([u for u in approvals.users_holding(APPROVAL) if u != frappe.session.user], _("{0} to approve: {1}").format(_(ARRANGEMENT), doc.student_name), describe(doc), doc)
	return doc.name


def paid_since(student: str, since) -> float:
	customer = frappe.db.get_value("Student", student, "customer")
	if not customer:
		return 0.0
	return flt(
		frappe.db.sql(
			"""select sum(paid_amount) from `tabPayment Entry` where docstatus = 1 and payment_type = 'Receive'
			and party_type = 'Customer' and party = %s and posting_date >= %s""",
			(customer, getdate(since)),
		)[0][0],
		2,
	)


def standing(doc) -> dict:
	"""Paid since the arrangement began, what is due by today, and whether the student keeps to it"""
	paid = paid_since(doc.student, doc.starts_on or nowdate())
	today = getdate(nowdate())
	due = flt(sum(flt(r.amount) for r in doc.instalments if getdate(r.due_date) <= today), 2)
	if paid >= flt(doc.total):
		state = COMPLETED
	elif paid + 0.005 < due:
		state = BEHIND
	else:
		state = KEPT
	upcoming = [r for r in doc.instalments if getdate(r.due_date) > today]
	return {"paid": paid, "due": due, "state": state, "next_due": str(upcoming[0].due_date) if upcoming else None, "covers": max(0.0, flt(doc.total - paid, 2))}


def active(student: str):
	name = frappe.db.get_value(ARRANGEMENT, {"student": student, "status": APPROVED}, "name")
	return frappe.get_doc(ARRANGEMENT, name) if name else None


def covered(student: str) -> float:
	"""The debt a kept arrangement covers, which registration and clearance allow for (0 when behind or none)"""
	if not rules.on("arrangement_clears"):
		return 0.0
	doc = active(student)
	if not doc:
		return 0.0
	s = standing(doc)
	return s["covers"] if s["state"] == KEPT else 0.0


def review_arrangements():
	"""Daily: ends paid arrangements, and tells the fees office of a student who fell behind"""
	for name in frappe.get_all(ARRANGEMENT, filters={"status": APPROVED}, pluck="name"):
		doc = frappe.get_doc(ARRANGEMENT, name)
		s = standing(doc)
		if s["state"] == doc.state:
			continue
		doc.state = s["state"]
		if s["state"] == COMPLETED:
			doc.status = ENDED
		_save(doc)
		if s["state"] == BEHIND:
			from educore import notifications

			for user in {doc.requested_by, *frappe.get_all("Has Role", filters={"role": "Student Fees Officer", "parenttype": "User"}, pluck="parent")}:
				if user:
					notifications.post(user, _("Behind on a payment arrangement: {0}").format(doc.student_name), _("{0} paid of {1} due").format(_nad(s["paid"]), _nad(s["due"])), "/fee-corrections?tab=arrangements", doc)


# --- deciding -------------------------------------------------------------------------------------------------------


def can_decide(doc, user: str | None = None) -> bool:
	user = user or frappe.session.user
	return doc.status == REQUESTED and doc.requested_by != user and approvals.can(APPROVAL, user)


def _get(doctype: str, name: str):
	if doctype not in DOCTYPES:
		frappe.throw(_("Not a fee correction"))
	doc = frappe.get_doc(doctype, name)
	_student(doc.student)
	return doc


def approve(doctype: str, name: str, note: str | None = None):
	doc = _get(doctype, name)
	if doc.requested_by == frappe.session.user:
		frappe.throw(_("What you asked for is approved by someone else"), frappe.PermissionError)
	approvals.require(APPROVAL)
	if doc.status != REQUESTED:
		frappe.throw(_("This is not waiting for approval"))
	if doctype == REVERSAL:
		doc.new_payment_entry = _apply_reversal(doc)
	elif doctype == ADJUSTMENT:
		_apply_adjustment(doc)
	else:
		doc.starts_on = nowdate()
		doc.state = KEPT
	doc.update({"status": APPROVED, "decided_by": frappe.session.user, "decided_on": now_datetime(), "decision_note": (note or "").strip() or None})
	_save(doc)
	_tell([doc.requested_by], _("Approved: {0}, {1}").format(_(doctype).lower(), doc.student_name), describe(doc), doc)


def decline(doctype: str, name: str, note: str):
	doc = _get(doctype, name)
	approvals.require(APPROVAL)
	if doc.requested_by == frappe.session.user:
		frappe.throw(_("What you asked for is decided by someone else"), frappe.PermissionError)
	if doc.status != REQUESTED:
		frappe.throw(_("This is not waiting for approval"))
	doc.update({"status": DECLINED, "decided_by": frappe.session.user, "decided_on": now_datetime(), "decision_note": _reason(note)})
	_save(doc)
	_tell([doc.requested_by], _("Declined: {0}, {1}").format(_(doctype).lower(), doc.student_name), doc.decision_note, doc)


def withdraw(doctype: str, name: str):
	doc = _get(doctype, name)
	if doc.requested_by != frappe.session.user:
		frappe.throw(_("Only who asked for it withdraws it"), frappe.PermissionError)
	if doc.status != REQUESTED:
		frappe.throw(_("This is decided already"))
	doc.status = WITHDRAWN
	_save(doc)


def end_arrangement(name: str, note: str):
	"""Finance ends an arrangement the student no longer keeps to"""
	doc = _get(ARRANGEMENT, name)
	approvals.require(APPROVAL)
	if doc.status != APPROVED:
		frappe.throw(_("This arrangement is not running"))
	doc.update({"status": ENDED, "decision_note": _reason(note)})
	_save(doc)


# --- lists ----------------------------------------------------------------------------------------------------------

COMMON = ["name", "student", "student_name", "status", "reason", "requested_by", "requested_on", "decided_by", "decided_on", "decision_note"]
FIELDS = {
	REVERSAL: [*COMMON, "payment_entry", "amount", "source", "bank_transaction", "counter_receipt", "reassign_to", "new_payment_entry"],
	ADJUSTMENT: [*COMMON, "kind", "invoice", "item", "amount", "credit_note", "charge_invoice"],
	ARRANGEMENT: [*COMMON, "owing", "total", "starts_on", "state"],
}


def rows(doctype: str, status: str | None = None, limit: int = 100) -> list[dict]:
	from educore.access.scope import campuses

	allowed = campuses()
	filters = {"status": status} if status else {}
	out = []
	for r in frappe.get_all(doctype, filters=filters, fields=FIELDS[doctype], order_by="requested_on desc", limit=limit):
		campus = frappe.db.get_value("Student", r.student, "campus")
		if campus and campus not in allowed:
			continue
		doc = frappe._dict(r)
		row = {k: (str(v) if k in ("requested_on", "decided_on", "starts_on") and v else v) for k, v in r.items()}
		row["kind_of"] = doctype
		row["requested_by_name"] = frappe.utils.get_fullname(r.requested_by) if r.requested_by else None
		row["decided_by_name"] = frappe.utils.get_fullname(r.decided_by) if r.decided_by else None
		row["can_decide"] = can_decide(doc)
		row["can_withdraw"] = r.status == REQUESTED and r.requested_by == frappe.session.user
		if doctype == ARRANGEMENT:
			full = frappe.get_doc(ARRANGEMENT, r.name)
			row["instalments"] = [{"due_date": str(i.due_date), "amount": flt(i.amount)} for i in full.instalments]
			row["standing"] = standing(full) if r.status == APPROVED else None
		out.append(row)
	return out


def to_decide(user: str | None = None) -> int:
	user = user or frappe.session.user
	if not approvals.can(APPROVAL, user):
		return 0
	return sum(1 for d in DOCTYPES for r in rows(d, REQUESTED) if r["can_decide"])


def behind() -> int:
	return frappe.db.count(ARRANGEMENT, {"status": APPROVED, "state": BEHIND})
