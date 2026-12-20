"""Student fee payments matched from the bank statement, by student number (as application fees are matched by
application number, educore.admissions.fees).

Students pay by EFT into the university's bank account with their student number as the reference. Finance imports
the bank statement into ERPNext as usual (Bank Transactions); match_bank_transactions(), run hourly and on demand,
finds a student number in each deposit's description or reference and records the payment: an ERPNext Payment Entry
from the student's Customer, set against their oldest unpaid invoices first (any remainder stays as an advance, which
registration counts towards the deposit), and reconciles the bank line against it. A deposit with no student number
in it is left for Finance to assign to a student (assign()).

The booking runs as a system action: it is the consequence of the bank statement, not of anyone's accounting rights.
"""

import re

import frappe
from frappe import _
from frappe.utils import flt, getdate

#: a student number in free text, e.g. "EDU-STU-2026-00003" (Education's naming series); banks often drop the hyphens
STUDENT_NUMBER = re.compile(r"\b[A-Z][A-Z0-9]*-?STU-?\d{4}-?\d{3,}\b", re.IGNORECASE)
#: Institution Settings (fees office): the university's own student number format, as a regular expression
PATTERN_SETTING = "student_number_pattern"


def pattern(setting: str, default: re.Pattern) -> re.Pattern:
	"""The university's own number format where it set one (a regular expression), else Education's"""
	from educore.institution import rules

	text = rules.text(setting).strip()
	if not text:
		return default
	try:
		return re.compile(text, re.IGNORECASE)
	except re.error:
		frappe.log_error(title=f"Institution Settings: {setting} is not a valid pattern")
		return default


def _compact(text: str) -> str:
	return re.sub(r"[^A-Za-z0-9]", "", text or "").upper()


def numbers_in(doctype: str, number: re.Pattern, *texts) -> list[str]:
	"""Record names (students, applicants) found in free text, as written or with the bank's punctuation and spaces
	taken out; each checked to exist, and a number written without its hyphens found by its compact form"""
	found: list[str] = []
	for text in texts:
		for candidate in [*number.findall(text or ""), *number.findall(_compact(text))]:
			name = candidate if isinstance(candidate, str) else candidate[0]
			real = _resolve(doctype, name)
			if real and real not in found:
				found.append(real)
	return found


def _resolve(doctype: str, name: str) -> str | None:
	if frappe.db.exists(doctype, name.upper()):
		return name.upper()
	compact = _compact(name)
	if len(compact) < 6:
		return None
	# the bank ran the number into the words before it ("PAYMENTEDUSTU202600003"): the record whose compact
	# name ends the text
	rows = frappe.db.sql(
		f"""select name from `tab{doctype}` where %(c)s like concat('%%', replace(replace(upper(name), '-', ''), ' ', ''))
		order by length(name) desc limit 2""",
		{"c": compact},
	)
	return rows[0][0] if len(rows) == 1 else None


def student_numbers_in(*texts) -> list[str]:
	return numbers_in("Student", pattern(PATTERN_SETTING, STUDENT_NUMBER), *texts)


def _university_bank_accounts() -> list[str]:
	"""The university's bank accounts deposits are matched on: not the online payment (DPO) account, whose money is
	booked from DPO itself, so a statement line there would be booked twice"""
	dpo = frappe.db.get_single_value("Online Payment Settings", "bank_account")
	return [a for a in frappe.get_all("Bank Account", filters={"is_company_account": 1, "disabled": 0}, pluck="name") if a != dpo]


def unallocated_deposits(limit: int | None = 500, mentioning: str | None = None, bank_accounts: list[str] | None = None) -> list:
	"""Deposits on the university's bank accounts (or those given) not yet reconciled with anything. With
	mentioning, every such deposit whose description or reference contains that text (e.g. "-STU-"), however
	many there are: the matchers use it, so old lines nobody can match never crowd out new ones."""
	accounts = bank_accounts if bank_accounts is not None else _university_bank_accounts()
	if not accounts:
		return []
	or_filters = None
	if mentioning:
		or_filters = [["description", "like", f"%{mentioning}%"], ["reference_number", "like", f"%{mentioning}%"]]
		limit = None
	return frappe.get_all(
		"Bank Transaction",
		filters={"docstatus": 1, "bank_account": ("in", accounts), "deposit": (">", 0), "unallocated_amount": (">", 0)},
		or_filters=or_filters,
		fields=["name", "date", "deposit", "unallocated_amount", "description", "reference_number", "bank_account"],
		order_by="date asc, name asc",
		limit=limit,
	)


def book_each(deposits: list, book) -> int:
	"""book(deposit) for each deposit, each on its own: one that fails (a closed period, a missing account, a
	customer with no receivable account) is rolled back and logged for Finance, and the rest are still booked.
	Returns how many book() booked."""
	matched = 0
	for deposit in deposits:
		frappe.db.savepoint("educore_deposit")
		try:
			if book(deposit):
				matched += 1
		except Exception:
			frappe.db.rollback(save_point="educore_deposit")
			frappe.log_error(
				title=_("Bank deposit {0} could not be booked").format(deposit.name),
				reference_doctype="Bank Transaction",
				reference_name=deposit.name,
			)
	return matched


def note_assignment(entry: str | None, doctype: str, name: str, bank_transaction: str, reason: str):
	"""Who assigned a deposit by hand, and why: on the payment's remarks and as a comment on the student or sponsor"""
	if not entry:
		return
	from frappe.utils import get_fullname

	user = frappe.session.user
	line = _("Assigned by {0} ({1}): {2}").format(get_fullname(user), user, reason[:500])
	remarks = frappe.db.get_value("Payment Entry", entry, "remarks") or ""
	frappe.db.set_value("Payment Entry", entry, "remarks", f"{remarks}\n{line}".strip(), update_modified=False)
	frappe.get_doc(doctype, name).add_comment(
		"Info", _("Bank deposit {0} recorded as this payment ({1}). {2}").format(bank_transaction, entry, line)
	)


def match_bank_transactions() -> int:
	"""Scheduled hourly: record the payments of students whose number appears on an unallocated deposit"""
	from educore.finance.sponsors import sponsor_numbers_in

	def book(deposit):
		if sponsor_numbers_in(deposit.description, deposit.reference_number):
			return None  # a sponsor's payment, though it may list its students (educore.finance.sponsors)
		numbers = [n for n in student_numbers_in(deposit.description, deposit.reference_number) if frappe.db.exists("Student", n)]
		# one student per deposit: a line naming two students is left for Finance to split
		return len(numbers) == 1 and record_payment(numbers[0], deposit.name)

	# Education's numbers: only lines mentioning STU are read; the university's own format: every open line
	own = bool(pattern(PATTERN_SETTING, STUDENT_NUMBER) is not STUDENT_NUMBER)
	return book_each(unallocated_deposits(limit=2000) if own else unallocated_deposits(mentioning="STU"), book)


def record_payment(student: str, bank_transaction: str) -> str | None:
	from educore.finance.student_fees import _as_system

	with _as_system():
		return _record_payment(student, bank_transaction)


def _record_payment(student: str, bank_transaction: str) -> str | None:
	customer = frappe.db.get_value("Student", student, "customer")
	if not customer:
		return None
	return book_receipt(customer, bank_transaction, _("Student fees, {0}").format(student))


def book_receipt(customer: str, bank_transaction: str, what: str, allocate: bool = True) -> str | None:
	"""A deposit on the bank statement as a Payment Entry from this customer (a student or a sponsor), set against
	their oldest unpaid invoices first, the bank line reconciled against it. Runs as the caller's user: callers
	switch to the system first (student_fees._as_system)."""
	from erpnext.accounts.doctype.bank_reconciliation_tool.bank_reconciliation_tool import _reconcile_vouchers

	txn = frappe.get_doc("Bank Transaction", bank_transaction)
	amount = flt(txn.unallocated_amount)
	if amount <= 0:
		return None
	bank_gl, company = frappe.db.get_value("Bank Account", txn.bank_account, ["account", "company"])
	entry = receive(
		customer,
		amount,
		txn.date,
		bank_gl,
		company,
		txn.reference_number or txn.name,
		_("{0}: from the bank statement ({1})").format(what, txn.name),
		allocate=allocate,
	)
	_reconcile_vouchers(txn.name, [{"payment_doctype": "Payment Entry", "payment_name": entry.name, "amount": amount}])
	return entry.name


def receive(customer: str, amount: float, on, bank_gl: str, company: str, reference: str, remarks: str, allocate: bool = True):
	"""A submitted Payment Entry from this customer into bank_gl, set against their oldest unpaid invoices first;
	what is left stays as an advance (the deposit towards a new year). From the bank statement or from DPO.
	allocate=False keeps it all as an advance (a sponsor's payment waiting for its remittance)."""
	from erpnext.accounts.party import get_party_account

	from educore.finance.student_fees import ensure_fiscal_year

	ensure_fiscal_year(on, company)
	# one currency: money into an account in another currency would be booked one-for-one against fees; it is left
	# for Finance to book in Desk with the day's rate
	account_currency = frappe.db.get_value("Account", bank_gl, "account_currency")
	company_currency = frappe.get_cached_value("Company", company, "default_currency")
	if account_currency and company_currency and account_currency != company_currency:
		frappe.throw(_("{0} is in {1}, not {2}: book this payment in Desk with the exchange rate").format(bank_gl, account_currency, company_currency))
	entry = frappe.new_doc("Payment Entry")
	entry.update(
		{
			"payment_type": "Receive",
			"company": company,
			"posting_date": getdate(on),
			"party_type": "Customer",
			"party": customer,
			"paid_from": get_party_account("Customer", customer, company),
			"paid_to": bank_gl,
			"paid_amount": amount,
			"received_amount": amount,
			# one currency (N$): the student's account, the bank and the company
			"source_exchange_rate": 1,
			"target_exchange_rate": 1,
			"reference_no": reference[:140],
			"reference_date": getdate(on),
			"remarks": remarks,
		}
	)
	left = amount if allocate else 0
	for invoice in frappe.get_all(
		"Sales Invoice",
		filters={"customer": customer, "docstatus": 1, "outstanding_amount": (">", 0), "company": company},
		fields=["name", "outstanding_amount", "grand_total", "due_date"],
		order_by="posting_date asc, name asc",
	):
		if left <= 0:
			break
		allocated = min(left, flt(invoice.outstanding_amount))
		entry.append(
			"references",
			{
				"reference_doctype": "Sales Invoice",
				"reference_name": invoice.name,
				"total_amount": invoice.grand_total,
				"outstanding_amount": invoice.outstanding_amount,
				"allocated_amount": allocated,
				"due_date": invoice.due_date,
			},
		)
		left -= allocated
	entry.insert(ignore_permissions=True)
	entry.submit()
	return entry


@frappe.whitelist(methods=["POST"])
def match_now() -> int:
	"""For Finance: match the bank statement without waiting for the hour"""
	frappe.only_for(("Bursar", "Finance Officer", "Student Fees Officer", "Accounts Manager"))
	return match_bank_transactions()
