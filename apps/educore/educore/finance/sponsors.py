"""Sponsors: bursaries, scholarships, loan funds (NSFAF), training levies (NTA) and employers that pay students' fees.

A Sponsor is an ERPNext Customer in the "Sponsor" customer group, with its own receivable account (Sponsor
Debtors), so what sponsors owe is kept apart from what students owe. Its number (SPN-00001) is the reference on its
EFT payments.

A Sponsorship is one sponsor paying one student's fees for one academic year: full fees, a percent of them, or an
amount. Once the student's invoice for that year exists (it is made when the registration is approved,
educore.finance.student_fees), apply() moves the sponsor's share off it:

- a credit note to the student against their invoice, "Sponsored by <sponsor>", line by line in proportion, so the
  student owes only the rest (and the registration deposit is worked out on that rest);
- an invoice to the sponsor for the same lines, naming the student, posted to the same campus cost centre.

Income is booked once (the student's invoice) and moved, never doubled. A late registration fee is the student's own
and is never sponsored. Withdrawing a sponsorship cancels both, as long as the sponsor has not paid towards it.

A new sponsorship waits for the approval matrix's "sponsorship" (the Bursar by default), never given by the person
who recorded it, before any fees move (Institution Settings can turn this off). One that comes from an awarded
bursary was approved with the award.
"""

import re

import frappe

from frappe import _
from frappe.utils import add_days, flt, getdate, nowdate

from educore.finance import taxes

SPONSOR_DEBTORS = "Sponsor Debtors"
CUSTOMER_GROUP = "Sponsor"
FULL, PERCENT, AMOUNT = "Full fees", "Percent of fees", "Amount"
WAITING, RECORDED, INVOICED, WITHDRAWN = "Waiting for approval", "Recorded", "Invoiced", "Withdrawn"
#: another sponsor or a waiver already covers what this sponsorship would pay
NOTHING = "Nothing to invoice"
APPROVAL = "sponsorship"
#: set only by approve(), decline(), apply() and withdraw(), never by a save
DECISION_FIELDS = ("status", "amount", "sponsor_invoice", "credit_note", "recorded_by", "approved_by", "approved_on", "decision_note")
#: what the sponsor pays; fixed once it is approved
TERMS = ("sponsor", "student", "academic_year", "cover_type", "cover_value")
#: fee lines a sponsor never pays
NOT_SPONSORED = ("Late Registration Fee",)
#: a sponsor number in free text, e.g. "SPN-00001"
SPONSOR_NUMBER = re.compile(r"\bSPN-\d{5,}\b", re.IGNORECASE)


# --- setup ---------------------------------------------------------------------------------------------


def ensure_sponsor_setup(company: str):
	"""The Sponsor Debtors account and the Sponsor customer group that uses it (from ensure_fee_setup)"""
	from educore.finance.student_fees import _account

	debtors = _account(company, SPONSOR_DEBTORS, "Accounts Receivable", "Receivable")
	if not frappe.db.exists("Customer Group", CUSTOMER_GROUP):
		frappe.get_doc(
			{"doctype": "Customer Group", "customer_group_name": CUSTOMER_GROUP, "parent_customer_group": "All Customer Groups"}
		).insert(ignore_permissions=True)
	group = frappe.get_doc("Customer Group", CUSTOMER_GROUP)
	if not any(row.company == company for row in group.accounts):
		group.append("accounts", {"company": company, "account": debtors})
		group.save(ignore_permissions=True)


def _company() -> str:
	return frappe.db.get_value("Campus", {"is_main_campus": 1}, "company") or frappe.defaults.get_global_default("company")


def validate_sponsor(doc, method=None):
	doc.sponsor_name = (doc.sponsor_name or "").strip()
	if doc.payment_days is not None and doc.payment_days < 0:
		frappe.throw(_("Days to pay cannot be negative"))


def ensure_customer(doc, method=None):
	"""The sponsor's ERPNext Customer, made with the sponsor"""
	if doc.customer and frappe.db.exists("Customer", doc.customer):
		return doc.customer
	ensure_sponsor_setup(_company())
	customer = frappe.get_doc(
		{
			"doctype": "Customer",
			"customer_name": doc.sponsor_name,
			"customer_group": CUSTOMER_GROUP,
			"customer_type": "Company",
			"territory": frappe.db.get_single_value("Selling Settings", "territory") or "All Territories",
		}
	).insert(ignore_permissions=True)
	doc.db_set("customer", customer.name)
	return customer.name


# --- sponsorships --------------------------------------------------------------------------------------


def needs_approval() -> bool:
	from educore.institution import rules

	return rules.on("sponsorships_need_approval")


def _guard(doc):
	"""A save (the screens, or Frappe's REST API) only records a sponsorship or changes one still waiting; approving
	it, and moving the fees, is approve(), which checks the approval matrix"""
	if doc.is_new():
		approved = doc.flags.educore_approved or not needs_approval()
		doc.status = RECORDED if approved else WAITING
		for field in ("amount", "sponsor_invoice", "credit_note", "approved_by", "approved_on", "decision_note"):
			doc.set(field, None)
		if approved:
			doc.approved_by, doc.approved_on = frappe.session.user, nowdate()
		if frappe.session.user != "Administrator" or not doc.recorded_by:
			doc.recorded_by = frappe.session.user
		return
	if doc.flags.educore_decision:
		return
	if any(doc.has_value_changed(f) for f in DECISION_FIELDS):
		frappe.throw(_("A sponsorship is approved by the holder of the Sponsorships approval"), frappe.PermissionError)
	if doc.status != WAITING and any(doc.has_value_changed(f) for f in TERMS):
		frappe.throw(_("This sponsorship is {0}; it can no longer be changed").format(doc.status.lower()), frappe.PermissionError)


def validate_sponsorship(doc, method=None):
	_guard(doc)
	if frappe.db.get_value("Sponsor", doc.sponsor, "disabled"):
		frappe.throw(_("{0} is no longer sponsoring").format(doc.sponsor_name or doc.sponsor))
	if doc.cover_type == PERCENT and not 0 < flt(doc.cover_value) <= 100:
		frappe.throw(_("The percent must be more than 0 and at most 100"))
	if doc.cover_type == AMOUNT and flt(doc.cover_value) <= 0:
		frappe.throw(_("Enter the amount the sponsor pays"))
	if doc.cover_type == FULL:
		doc.cover_value = 0
	if doc.status != WITHDRAWN and frappe.db.exists(
		"Sponsorship",
		{"sponsor": doc.sponsor, "student": doc.student, "academic_year": doc.academic_year, "status": ("!=", WITHDRAWN), "name": ("!=", doc.name or "")},
	):
		frappe.throw(_("{0} already sponsors {1} in {2}").format(doc.sponsor_name or doc.sponsor, doc.student_name or doc.student, doc.academic_year))


def year_invoice(student: str, academic_year: str) -> str | None:
	"""The student's invoice for the year's fees (made when the year's registration was approved)"""
	enrolments = frappe.get_all(
		"Program Enrollment", filters={"student": student, "academic_year": academic_year, "docstatus": 1}, pluck="name"
	)
	if not enrolments:
		return None
	return frappe.db.get_value(
		"Sales Invoice", {"educore_program_enrollment": ("in", enrolments), "docstatus": 1, "is_return": 0}, "name"
	)


def _share(cover_type: str, cover_value: float, base: float, left: float) -> float:
	"""What the sponsor pays of the year's sponsorable fees (base), with what other sponsors leave (left)"""
	if cover_type == FULL:
		wanted = base
	elif cover_type == PERCENT:
		wanted = base * flt(cover_value) / 100
	else:
		wanted = flt(cover_value)
	return flt(max(0.0, min(wanted, left)), 2)


def sponsored_estimate(student: str, academic_year: str, year_fees: float) -> float:
	"""The sponsors' share of a year's fees before it is invoiced (the registration deposit is on the rest)"""
	left = flt(year_fees)
	total = 0.0
	for s in frappe.get_all(
		"Sponsorship",
		filters={"student": student, "academic_year": academic_year, "status": ("in", (RECORDED, INVOICED))},
		fields=["cover_type", "cover_value", "amount", "status"],
		order_by="creation asc",
	):
		share = flt(s.amount) if s.status == INVOICED else _share(s.cover_type, s.cover_value, year_fees, left)
		total += share
		left -= share
	return flt(min(total, year_fees), 2)


def apply_for(student: str, academic_year: str) -> list[str]:
	"""Every recorded sponsorship of the student's year, once its invoice exists (oldest first)"""
	done = []
	for name in frappe.get_all(
		"Sponsorship", filters={"student": student, "academic_year": academic_year, "status": RECORDED}, pluck="name", order_by="creation asc"
	):
		# on registration approval: a sponsorship with nothing left to pay is marked, never stops the approval
		if apply(name, quiet=True):
			done.append(name)
	return done


def apply(sponsorship: str, quiet: bool = False) -> str | None:
	"""Move the sponsor's share off the student's invoice onto an invoice to the sponsor; the sponsor invoice.
	quiet: when others already cover the fees, mark it "Nothing to invoice" instead of refusing."""
	from educore.finance.student_fees import _as_system

	with _as_system():
		return _apply(sponsorship, quiet)


def _sponsorable(invoice) -> list:
	return [item for item in invoice.items if item.item_code not in NOT_SPONSORED and flt(item.amount) > 0]


def _apply(name: str, quiet: bool = False) -> str | None:
	from educore.finance.student_fees import credit_note, credited, ensure_fiscal_year, split

	doc = frappe.get_doc("Sponsorship", name)
	if doc.status != RECORDED:
		return doc.sponsor_invoice
	invoice_name = year_invoice(doc.student, doc.academic_year)
	if not invoice_name:
		return None  # applied when the year's registration is approved and invoiced
	invoice = frappe.get_doc("Sales Invoice", invoice_name)
	lines = _sponsorable(invoice)
	base = flt(sum(flt(i.amount) for i in lines), 2)
	# what earlier sponsors and fee waivers took off these lines already
	off = credited(invoice.name)
	taken = flt(sum(off.get(i.item_code, 0) for i in lines), 2)
	amount = _share(doc.cover_type, doc.cover_value, base, base - taken)
	if amount <= 0:
		message = _("{0}'s fees for {1} are sponsored or waived in full already").format(doc.student_name, doc.academic_year)
		if not quiet:
			frappe.throw(message)
		doc.db_set("status", NOTHING)
		doc.add_comment("Info", message)
		frappe.msgprint(_("{0}: {1} has nothing to invoice").format(message, doc.sponsor_name), alert=True)
		return None

	shares = split(lines, amount, base)
	sponsor = frappe.get_doc("Sponsor", doc.sponsor)
	customer = ensure_customer(sponsor)
	posting_date = max(getdate(invoice.posting_date), getdate(nowdate()))
	ensure_fiscal_year(posting_date, invoice.company)
	what = _("Sponsored by {0}, {1}").format(sponsor.sponsor_name, doc.academic_year)
	credit = credit_note(invoice, shares, what, educore_sponsorship=doc.name)

	student_label = f"{doc.student_name} ({doc.student})"
	bill = frappe.new_doc("Sales Invoice")
	bill.update(
		{
			"customer": customer,
			"company": invoice.company,
			"set_posting_time": 1,
			"posting_date": posting_date,
			"due_date": add_days(posting_date, sponsor.payment_days or 0),
			"debit_to": f"{SPONSOR_DEBTORS} - {frappe.get_cached_value('Company', invoice.company, 'abbr')}",
			"cost_center": invoice.cost_center,
			"campus": invoice.get("campus"),
			"educore_sponsorship": doc.name,
			"educore_sponsored_student": doc.student,
			"po_no": (doc.sponsor_reference or "")[:140] or None,
			"remarks": _("Fees {0} of {1}{2}").format(
				doc.academic_year, student_label, f", {doc.sponsor_reference}" if doc.sponsor_reference else ""
			),
		}
	)
	for item, part in shares:
		bill.append(
			"items",
			{
				"item_code": item.item_code,
				"item_name": item.item_name,
				"description": _("{0} {1}, {2}").format(item.item_name, doc.academic_year, student_label),
				"qty": 1,
				"rate": part,
				"cost_center": item.cost_center,
				"income_account": item.income_account,
			},
		)
	taxes.apply(bill)
	bill.insert(ignore_permissions=True)
	bill.submit()

	doc.db_set({"status": INVOICED, "amount": amount, "sponsor_invoice": bill.name, "credit_note": credit})
	# what the sponsor paid ahead pays this bill (a credit the student is left with is set off by the daily run)
	from educore.finance import advances

	advances.allocate(customer, invoice.company)
	return bill.name


def _decide(name: str):
	from educore.access import approvals

	approvals.require(APPROVAL, _("You may not approve sponsorships"))
	doc = frappe.get_doc("Sponsorship", name)
	if doc.status != WAITING:
		frappe.throw(_("This sponsorship is {0} already").format(doc.status.lower()))
	if doc.recorded_by == frappe.session.user:
		frappe.throw(_("Someone else approves a sponsorship you recorded"), frappe.PermissionError)
	return doc


def approve(name: str, note: str | None = None) -> str | None:
	"""Approve the sponsorship; the fees move to the sponsor now if the year is invoiced, else when it is"""
	doc = _decide(name)
	doc.db_set({"status": RECORDED, "approved_by": frappe.session.user, "approved_on": nowdate(), "decision_note": (note or "").strip() or None})
	return apply(name)


def decline(name: str, note: str):
	"""Not approved: nothing moves, and it is kept as withdrawn with the reason"""
	if not (note or "").strip():
		frappe.throw(_("Say why the sponsorship is declined"))
	doc = _decide(name)
	doc.db_set({"status": WITHDRAWN, "approved_by": frappe.session.user, "approved_on": nowdate(), "decision_note": _("Declined: {0}").format(note.strip())})


def to_approve() -> list[str]:
	"""Sponsorships waiting that the signed-in user may approve (not their own)"""
	from educore.access import approvals

	if not approvals.can(APPROVAL):
		return []
	return frappe.get_all("Sponsorship", filters={"status": WAITING, "recorded_by": ("!=", frappe.session.user)}, pluck="name")


def withdraw(name: str):
	"""The sponsor does not pay after all: its invoice and the student's credit note are cancelled"""
	from educore.finance.student_fees import _as_system

	doc = frappe.get_doc("Sponsorship", name)
	if doc.status == WITHDRAWN:
		return
	if doc.status == INVOICED:
		total, outstanding = frappe.db.get_value("Sales Invoice", doc.sponsor_invoice, ["grand_total", "outstanding_amount"])
		if flt(outstanding) < flt(total):
			frappe.throw(_("{0} has paid towards this sponsorship: reverse the payment first").format(doc.sponsor_name))
		with _as_system():
			for invoice in (doc.sponsor_invoice, doc.credit_note):
				if invoice and frappe.db.get_value("Sales Invoice", invoice, "docstatus") == 1:
					frappe.get_doc("Sales Invoice", invoice).cancel()
	doc.db_set("status", WITHDRAWN)


# --- payments ------------------------------------------------------------------------------------------


def sponsor_numbers_in(*texts) -> list[str]:
	found = []
	for text in texts:
		for match in SPONSOR_NUMBER.findall(text or ""):
			number = match.upper()
			if number not in found:
				found.append(number)
	return found


def record_payment(sponsor: str, bank_transaction: str) -> str | None:
	from educore.finance import remittance
	from educore.finance.student_fees import _as_system
	from educore.finance.student_payments import book_receipt

	sponsor_doc = frappe.get_doc("Sponsor", sponsor)
	with _as_system():
		customer = ensure_customer(sponsor_doc)
		# a sponsor that pays by remittance: the money waits as an advance for Finance to set against its students
		return book_receipt(
			customer, bank_transaction, _("Sponsor payment, {0}").format(sponsor_doc.sponsor_name), allocate=not remittance.by_remittance(sponsor)
		)


def match_bank_transactions() -> int:
	"""Scheduled hourly: a deposit naming one sponsor number is that sponsor's payment"""
	from educore.finance.student_payments import book_each, unallocated_deposits

	def book(deposit):
		numbers = [n for n in sponsor_numbers_in(deposit.description, deposit.reference_number) if frappe.db.exists("Sponsor", n)]
		return len(numbers) == 1 and record_payment(numbers[0], deposit.name)

	return book_each(unallocated_deposits(mentioning="SPN-"), book)
