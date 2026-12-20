"""Refunds: what a student gets back when they withdraw, and paying back a credit balance.

Each university sets its refund schedule in the fee settings (Registration Settings, the Bursar's): the share
refunded for withdrawing before classes start (100% by default), steps after that ("up to 30 days after classes
start: 50%"; nothing after the last step) and whether only the tuition is refunded (the default) or all fees.

- A cancellation or interruption of studies (educore.api.v1.studies_requests): once approved, a credit note per
  invoice of the year takes off the refunded share of what the student is still charged on the refundable lines
  (after sponsors and waivers), against the start of the academic year. The day it counts from is a setting: the
  last day the student says they attended, the day they asked, or the later of the two (the default), so a request
  made weeks after leaving is not refunded as if it came on time.
- A module dropped on fees per credit or module (educore.finance.fee_basis): its tuition is credited by the same
  schedule, against the start of the semester it runs in.
- A credit balance (payments not set against an invoice, or credits left over) is paid back on request: Finance
  asks, the holder of the "fee_refund" approval (the Bursar by default) approves, never their own request, and
  approving makes a draft Payment Entry to the student that Finance completes and submits in ERPNext. The refund is
  Paid once that payment is submitted.
"""

import frappe
from frappe import _
from frappe.utils import date_diff, flt, getdate, nowdate

TUITION_ONLY, ALL_FEES = "Tuition only", "All fees"
REQUESTED, APPROVED, PAID, REJECTED = "Requested", "Approved", "Paid", "Rejected"
DOCTYPE = "Fee Refund"
#: where a university starts: change them in the fee settings
DEFAULT_RULES = ((30, 50),)
#: the day a withdrawal is refunded from (Registration Settings.refund_date_basis)
LATER, LAST_DAY, REQUEST_DATE = "Later of last day and request date", "Last day attending", "Request date"
DATE_BASES = (LATER, LAST_DAY, REQUEST_DATE)
#: a last day attending older than this before the request is checked by the Registry (last_day_check_days)
DEFAULT_CHECK_DAYS = 14


def seed():
	"""The schedule to start from, the first time"""
	if frappe.db.count("Refund Rule", {"parent": "Registration Settings", "parentfield": "refund_rules"}):
		return
	for i, (days, share) in enumerate(DEFAULT_RULES, start=1):
		frappe.get_doc(
			{
				"doctype": "Refund Rule",
				"parent": "Registration Settings",
				"parenttype": "Registration Settings",
				"parentfield": "refund_rules",
				"idx": i,
				"within_days": days,
				"share": share,
			}
		).db_insert()
	frappe.clear_document_cache("Registration Settings", "Registration Settings")


def schedule() -> dict:
	s = frappe.get_cached_doc("Registration Settings")
	before = s.get("refund_before_start")
	check = s.get("last_day_check_days")
	return {
		"before_start": 100.0 if before is None else flt(before),
		"lines": s.get("refund_lines") or TUITION_ONLY,
		"date_basis": s.get("refund_date_basis") if s.get("refund_date_basis") in DATE_BASES else LATER,
		"check_days": DEFAULT_CHECK_DAYS if check is None else max(int(check), 0),
		"rules": sorted(((int(r.within_days or 0), flt(r.share)) for r in s.get("refund_rules") or []), key=lambda r: r[0]),
	}


def share_on(day, start, rules: dict | None = None) -> float:
	"""The share (0 to 1) refunded for leaving on day, for classes that started on start"""
	rules = rules or schedule()
	days = date_diff(getdate(day), getdate(start))
	if days < 0:
		return rules["before_start"] / 100
	return next((share / 100 for within, share in rules["rules"] if days <= within), 0.0)


def refund_day(request, rules: dict | None = None):
	"""The day a withdrawal is refunded from, by the setting: the last day attending, the day asked, or the later"""
	rules = rules or schedule()
	last = getdate(request.last_day) if request.last_day else None
	asked = getdate(request.submitted_on) if request.get("submitted_on") else None
	if rules["date_basis"] == LAST_DAY or not asked:
		return last
	if rules["date_basis"] == REQUEST_DATE or not last:
		return asked
	return max(last, asked)


def year_start(academic_year: str):
	return frappe.db.get_value("Academic Year", academic_year, "year_start_date")


def term_start(academic_year: str, semester: str | None):
	"""When a course's semester starts that year; a full-year course, the year"""
	if semester and semester != "Year":
		start = frappe.db.get_value("Academic Term", {"academic_year": academic_year, "term_name": semester}, "term_start_date")
		if start:
			return start
	return year_start(academic_year)


def drop_share(registration, course: str, on=None) -> float:
	"""The share of a dropped course's tuition credited back"""
	from educore.registration import rules

	semester = next((c.get("semester") for c in rules.curriculum(registration.program, registration.student) if c["course"] == course), None)
	start = term_start(registration.academic_year, semester)
	return share_on(on or nowdate(), start) if start else 1.0


# --- withdrawing ---------------------------------------------------------------------------------------


def _refundable_lines(invoice, lines_rule: str) -> list:
	from educore.finance import fee_basis

	if lines_rule == ALL_FEES:
		return list(invoice.items)
	tuition = {fee_basis.TUITION}
	structure = invoice.get("educore_fee_structure")
	if structure:
		tuition.add(frappe.db.get_value("Fee Structure", structure, "educore_tuition_category") or fee_basis.TUITION)
	return [i for i in invoice.items if i.item_code in tuition]


def withdraw(request) -> list[str]:
	"""The credit notes for an approved cancellation or interruption: the refunded share of the year's invoices"""
	from educore.finance import student_fees

	registration = frappe.db.get_value("Program Enrollment", {"student": request.student, "academic_year": request.academic_year, "docstatus": 1})
	start = year_start(request.academic_year)
	rules = schedule()
	day = refund_day(request, rules)
	if not registration or not start or not day:
		return []
	share = share_on(day, start, rules)
	if share <= 0:
		return []
	names = frappe.get_all(
		"Sales Invoice",
		filters={"docstatus": 1, "is_return": 0, "educore_program_enrollment": registration},
		pluck="name",
	) + frappe.get_all("Sales Invoice", filters={"docstatus": 1, "is_return": 0, "educore_adjusts_enrollment": registration}, pluck="name")
	made = []
	with student_fees._as_system():
		for name in names:
			invoice = frappe.get_doc("Sales Invoice", name)
			off = student_fees.credited(name)
			lines, remaining = [], {}
			for item in _refundable_lines(invoice, rules["lines"]):
				# what credit notes took off an item, taken from its rows in turn
				used = min(flt(item.amount), flt(off.get(item.item_code)))
				off[item.item_code] = flt(off.get(item.item_code)) - used
				left = flt(flt(item.amount) - used, 2)
				if left > 0:
					lines.append(item)
					remaining[item.name] = left
			base = flt(sum(remaining.values()), 2)
			amount = flt(base * share, 2)
			if amount <= 0:
				continue
			shares = [(item, flt(remaining[item.name] * share, 2)) for item in lines]
			# the last line takes the rounding
			shares[-1] = (shares[-1][0], flt(amount - sum(part for _item, part in shares[:-1]), 2))
			what = _("{0}% refunded on {1} ({2})").format(f"{share * 100:g}", request.request_type.lower(), request.name)
			made.append(student_fees.credit_note(invoice, shares, what, educore_studies_request=request.name))
	return made


# --- paying back a credit balance ----------------------------------------------------------------------


def credit_balance(student: str) -> float:
	from educore.registration import rules

	waiting = flt(
		frappe.db.sql("select sum(amount) from `tabFee Refund` where student = %s and status in ('Requested', 'Approved')", student)[0][0]
	)
	return flt(max(0.0, rules.paid_in_advance(student) - waiting), 2)


def request(student: str, amount: float, reason: str) -> str:
	amount = flt(amount, 2)
	reason = (reason or "").strip()
	if not reason:
		frappe.throw(_("Give the reason for the refund"))
	if amount <= 0:
		frappe.throw(_("Enter the amount to refund"))
	available = credit_balance(student)
	if amount > available:
		frappe.throw(_("The student's credit balance is {0}").format(frappe.utils.fmt_money(available)))
	doc = frappe.get_doc(
		{
			"doctype": DOCTYPE,
			"student": student,
			"amount": amount,
			"reason": reason,
			"status": REQUESTED,
			"requested_by": frappe.session.user,
			"requested_on": nowdate(),
		}
	).insert(ignore_permissions=True)
	return doc.name


def _decidable(name: str):
	from educore.access import approvals

	approvals.require("fee_refund", _("You may not decide refunds"))
	doc = frappe.get_doc(DOCTYPE, name)
	if doc.status != REQUESTED:
		frappe.throw(_("This refund is {0} already").format(_(doc.status).lower()))
	if doc.requested_by == frappe.session.user:
		frappe.throw(_("Someone else decides a refund you asked for"), frappe.PermissionError)
	return doc


def approve(name: str, note: str | None = None) -> str:
	"""Approved: a draft payment to the student from the central bank account, for Finance to complete and submit"""
	doc = _decidable(name)
	from educore.registration import rules

	if flt(doc.amount) > flt(rules.paid_in_advance(doc.student), 2):
		frappe.throw(_("The student's credit balance is now less than the refund"))
	payment = _draft_payment(doc)
	doc.update({"status": APPROVED, "decided_by": frappe.session.user, "decided_on": nowdate(), "decision_note": (note or "").strip() or None, "payment_entry": payment})
	doc.save(ignore_permissions=True)
	return payment


def reject(name: str, note: str):
	doc = _decidable(name)
	if not (note or "").strip():
		frappe.throw(_("Say why the refund is rejected"))
	doc.update({"status": REJECTED, "decided_by": frappe.session.user, "decided_on": nowdate(), "decision_note": note.strip()})
	doc.save(ignore_permissions=True)


def _draft_payment(doc) -> str:
	from education.education.doctype.fee_schedule.fee_schedule import (
		get_customer_from_student,
	)

	from educore.finance import student_fees

	customer = get_customer_from_student(doc.student)
	campus = frappe.db.get_value("Student", doc.student, "campus")
	company = (frappe.db.get_value("Campus", campus, "company") if campus else None) or frappe.defaults.get_global_default("company")
	abbr = frappe.get_cached_value("Company", company, "abbr")
	bank = f"{student_fees.CENTRAL_BANK} - {abbr}"
	receivable = f"{student_fees.STUDENT_DEBTORS} - {abbr}"
	with student_fees._as_system():
		payment = frappe.get_doc(
			{
				"doctype": "Payment Entry",
				"payment_type": "Pay",
				"company": company,
				"posting_date": nowdate(),
				"party_type": "Customer",
				"party": customer,
				"paid_from": bank,
				"paid_to": receivable,
				"paid_amount": doc.amount,
				"received_amount": doc.amount,
				"campus": campus,
				"cost_center": frappe.db.get_value("Campus", campus, "cost_center") if campus else None,
				"remarks": _("Refund {0} to {1}: {2}").format(doc.name, doc.student_name, doc.reason),
			}
		)
		payment.flags.ignore_mandatory = True
		payment.insert(ignore_permissions=True)
	return payment.name


def on_payment(payment, method=None):
	"""Payment Entry on_submit and on_cancel: the refund it pays is Paid, or Approved again"""
	name = frappe.db.get_value(DOCTYPE, {"payment_entry": payment.name})
	if name:
		frappe.db.set_value(DOCTYPE, name, "status", PAID if payment.docstatus == 1 else APPROVED)
