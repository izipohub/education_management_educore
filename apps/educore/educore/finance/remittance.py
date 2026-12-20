"""A sponsor's payment set against the students it paid for (its remittance advice), not its oldest invoices.

A sponsor gets one invoice per student. Large sponsors (government funds, employers) pay in batches and send a list
of the students they are paying for. Set against the oldest invoices first, the money lands on the wrong students:
the per-student "owing" on the sponsor page, the sponsor's own page and whether a sponsorship may be withdrawn are
all wrong.

Where a sponsor pays by remittance (its own choice on the Sponsor, else Institution Settings, fees office, default
on), a deposit matched to it is booked as money paid ahead and left there. Finance then records the remittance: the
payment, and the students and amounts it covers. Each amount is set against that student's sponsor invoices, oldest
first, with ERPNext's Payment Reconciliation; what the remittance does not cover stays as the sponsor's advance.
"""

import frappe
from frappe import _
from frappe.utils import flt, getdate, nowdate

from educore.institution import rules

SETTING = "sponsor_payments_by_remittance"
OLDEST, BY_REMITTANCE = "Oldest invoices first", "By remittance"
#: who sets a sponsor's payment against its students
ROLES = ("Bursar", "Finance Officer", "Student Fees Officer", "Accounts Manager")


def by_remittance(sponsor: str | None) -> bool:
	"""This sponsor's payments wait for its remittance: its own choice, else the university's"""
	if not sponsor:
		return False
	choice = frappe.db.get_value("Sponsor", sponsor, "payment_allocation")
	if choice == OLDEST:
		return False
	if choice == BY_REMITTANCE:
		return True
	return rules.on(SETTING)


def customer_waits(customer: str | None) -> bool:
	"""The customer is a sponsor whose money waits for a remittance (advances.allocate leaves it alone)"""
	if not customer:
		return False
	return by_remittance(frappe.db.get_value("Sponsor", {"customer": customer}, "name"))


def can_record() -> bool:
	return bool(set(frappe.get_roles()) & set(ROLES))


def open_payments(sponsor: str) -> list[dict]:
	"""The sponsor's payments with money not yet set against an invoice, oldest first"""
	customer = frappe.db.get_value("Sponsor", sponsor, "customer")
	if not customer:
		return []
	rows = frappe.get_all(
		"Payment Entry",
		filters={"party_type": "Customer", "party": customer, "docstatus": 1, "payment_type": "Receive", "unallocated_amount": (">", 0)},
		fields=["name", "posting_date", "paid_amount", "unallocated_amount", "reference_no", "company"],
		order_by="posting_date asc, name asc",
	)
	return [{**r, "posting_date": str(r.posting_date)} for r in rows]


def open_invoices(sponsor: str) -> list[dict]:
	"""The sponsor's invoices still owing, one row each, with the student it is for, oldest first"""
	customer = frappe.db.get_value("Sponsor", sponsor, "customer")
	if not customer:
		return []
	rows = frappe.get_all(
		"Sales Invoice",
		filters={"customer": customer, "docstatus": 1, "outstanding_amount": (">", 0)},
		fields=["name", "posting_date", "grand_total", "outstanding_amount", "educore_sponsored_student", "educore_sponsorship", "company"],
		order_by="posting_date asc, name asc",
	)
	names = {r.educore_sponsored_student for r in rows if r.educore_sponsored_student}
	student_names = dict(frappe.get_all("Student", filters={"name": ("in", list(names))}, fields=["name", "student_name"], as_list=True)) if names else {}
	years = {}
	sponsorships = [r.educore_sponsorship for r in rows if r.educore_sponsorship]
	if sponsorships:
		years = dict(frappe.get_all("Sponsorship", filters={"name": ("in", sponsorships)}, fields=["name", "academic_year"], as_list=True))
	return [
		{
			"invoice": r.name,
			"posting_date": str(r.posting_date),
			"total": flt(r.grand_total),
			"owing": flt(r.outstanding_amount),
			"student": r.educore_sponsored_student,
			"student_name": student_names.get(r.educore_sponsored_student),
			"academic_year": years.get(r.educore_sponsorship),
			"company": r.company,
		}
		for r in rows
	]


def _clean(rows) -> list[dict]:
	"""Rows of {student or invoice, amount}, merged per student and per invoice, nothing below a cent"""
	out = []
	for row in frappe.parse_json(rows) or []:
		row = frappe._dict(row)
		amount = flt(row.amount, 2)
		if amount <= 0:
			continue
		if not (row.get("invoice") or row.get("student")):
			frappe.throw(_("Each line needs a student"))
		out.append(frappe._dict(invoice=row.get("invoice"), student=row.get("student"), amount=amount))
	if not out:
		frappe.throw(_("Enter at least one student and the amount the sponsor paid for them"))
	return out


def plan(sponsor: str, rows) -> list[dict]:
	"""Each line of the remittance as amounts on the sponsor's own open invoices. A line naming a student is spread
	over that student's open sponsor invoices, oldest first; a line naming an invoice goes on that invoice. Refuses a
	student the sponsor has nothing open for, and an amount above what it owes for them."""
	invoices = open_invoices(sponsor)
	left = {i["invoice"]: i["owing"] for i in invoices}
	by_student: dict[str, list[dict]] = {}
	for i in invoices:
		if i["student"]:
			by_student.setdefault(i["student"], []).append(i)
	info = {i["invoice"]: i for i in invoices}

	out: dict[str, float] = {}
	for line in _clean(rows):
		if line.invoice:
			if line.invoice not in left:
				frappe.throw(_("{0} is not an invoice of this sponsor that is still owing").format(line.invoice))
			targets = [info[line.invoice]]
			label = info[line.invoice]["student_name"] or line.invoice
		else:
			targets = by_student.get(line.student) or []
			if not targets:
				frappe.throw(_("The sponsor owes nothing for {0}: check the student number").format(line.student))
			label = targets[0]["student_name"] or line.student
		owing = flt(sum(left[t["invoice"]] for t in targets), 2)
		if line.amount - owing > 0.005:
			frappe.throw(_("{0}: the sponsor owes {1} for this student, not {2}").format(label, frappe.format(owing, "Currency"), frappe.format(line.amount, "Currency")))
		rest = line.amount
		for t in targets:
			if rest <= 0:
				break
			part = flt(min(rest, left[t["invoice"]]), 2)
			if part <= 0:
				continue
			left[t["invoice"]] = flt(left[t["invoice"]] - part, 2)
			out[t["invoice"]] = flt(out.get(t["invoice"], 0) + part, 2)
			rest = flt(rest - part, 2)
	return [{**info[name], "amount": amount} for name, amount in out.items()]


def record(sponsor: str, payment_entry: str, rows, reference: str | None = None, note: str | None = None) -> str:
	"""Finance records the sponsor's remittance: the payment is set against the students it lists. Answers the
	Sponsor Remittance."""
	if not can_record():
		frappe.throw(_("Setting a sponsor's payment against its students is Finance's"), frappe.PermissionError)
	customer = frappe.db.get_value("Sponsor", sponsor, "customer")
	payment = frappe.db.get_value(
		"Payment Entry",
		payment_entry,
		["party_type", "party", "docstatus", "payment_type", "unallocated_amount", "company", "posting_date", "paid_amount"],
		as_dict=True,
	)
	if not payment or not customer or payment.party_type != "Customer" or payment.party != customer or payment.docstatus != 1 or payment.payment_type != "Receive":
		frappe.throw(_("{0} is not a payment from this sponsor").format(payment_entry))
	lines = plan(sponsor, rows)
	if any(line["company"] != payment.company for line in lines):
		frappe.throw(_("The payment and the invoices are in different companies"))
	total = flt(sum(line["amount"] for line in lines), 2)
	if total - flt(payment.unallocated_amount) > 0.005:
		frappe.throw(
			_("The students add up to {0}, but only {1} of this payment is not yet set against an invoice").format(
				frappe.format(total, "Currency"), frappe.format(payment.unallocated_amount, "Currency")
			)
		)

	_reconcile(customer, payment.company, payment_entry, lines)

	doc = frappe.new_doc("Sponsor Remittance")
	doc.update(
		{
			"sponsor": sponsor,
			"payment_entry": payment_entry,
			"payment_date": payment.posting_date,
			"paid_amount": payment.paid_amount,
			"reference": (reference or "").strip()[:140] or None,
			"note": note,
			"total": total,
			"recorded_by": frappe.session.user,
			"recorded_on": nowdate(),
		}
	)
	for line in lines:
		doc.append(
			"students",
			{"student": line["student"], "student_name": line["student_name"], "academic_year": line["academic_year"], "sponsor_invoice": line["invoice"], "amount": line["amount"]},
		)
	doc.flags.educore_write = True
	doc.insert(ignore_permissions=True)
	return doc.name


def _reconcile(customer: str, company: str, payment_entry: str, lines: list[dict]):
	"""Set the payment against exactly these invoices and amounts, with ERPNext's Payment Reconciliation"""
	from erpnext.accounts.party import get_party_account

	from educore.finance.student_fees import _as_system

	with _as_system():
		pr = frappe.new_doc("Payment Reconciliation")
		pr.update(
			{
				"company": company,
				"party_type": "Customer",
				"party": customer,
				"receivable_payable_account": get_party_account("Customer", customer, company),
				"invoice_limit": 0,
				"payment_limit": 0,
			}
		)
		pr.get_unreconciled_entries()
		payments = [row.as_dict() for row in pr.get("payments") or [] if row.reference_type == "Payment Entry" and row.reference_name == payment_entry]
		if not payments:
			frappe.throw(_("{0} has nothing left to set against an invoice").format(payment_entry))
		wanted = {line["invoice"]: line["amount"] for line in lines}
		invoices = []
		for row in pr.get("invoices") or []:
			if row.invoice_type == "Sales Invoice" and row.invoice_number in wanted:
				inv = row.as_dict()
				# allocate_entries gives each invoice up to its outstanding amount: hand it the remittance's amount
				inv["outstanding_amount"] = wanted.pop(row.invoice_number)
				invoices.append(inv)
		if wanted:
			frappe.throw(_("These invoices are no longer owing: {0}").format(", ".join(wanted)))
		pr.allocate_entries({"invoices": invoices, "payments": payments[:1]})
		got = flt(sum(flt(r.allocated_amount) for r in pr.get("allocation") or []), 2)
		if abs(got - flt(sum(line["amount"] for line in lines), 2)) > 0.005:
			frappe.throw(_("Could not set the whole remittance against the payment: reconcile it in Desk"))
		muted = frappe.flags.mute_messages
		frappe.flags.mute_messages = True
		try:
			pr.reconcile()
		finally:
			frappe.flags.mute_messages = muted


def recent(sponsor: str, limit: int = 20) -> list[dict]:
	rows = frappe.get_all(
		"Sponsor Remittance",
		filters={"sponsor": sponsor},
		fields=["name", "payment_entry", "payment_date", "reference", "total", "recorded_by", "recorded_on"],
		order_by="creation desc",
		limit=limit,
	)
	from frappe.utils import get_fullname

	return [
		{
			**r,
			"payment_date": str(r.payment_date) if r.payment_date else None,
			"recorded_on": str(getdate(r.recorded_on)) if r.recorded_on else None,
			"recorded_by_name": get_fullname(r.recorded_by) if r.recorded_by else None,
			"students": frappe.db.count("Sponsor Remittance Student", {"parent": r.name}),
		}
		for r in rows
	]
