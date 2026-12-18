"""The fees counter (educore.finance.counter): a cashier's payments and receipts, the day's cash-up, and the
cash-ups Finance signs off"""

import frappe
from frappe import _

from educore.access import approvals
from educore.finance import counter


def _require():
	if not (counter.can_receipt() or approvals.can(counter.SIGN)):
		frappe.throw(_("The counter is a cashier's"), frappe.PermissionError)


@frappe.whitelist(methods=["GET"])
def overview() -> dict:
	_require()
	cashier = counter.can_receipt()
	signs = approvals.can(counter.SIGN)
	return {
		"is_cashier": cashier,
		"can_sign": signs,
		"methods": counter.methods(),
		"today": counter.today() if cashier else None,
		"cash_ups": counter.cash_ups() if signs else [],
	}


@frappe.whitelist(methods=["GET"])
def find_students(search: str) -> list[dict]:
	"""Students on the cashier's campuses by name, number or ID number, with what they owe"""
	from educore.access.scope import campuses
	from educore.finance.clearance import owing

	_require()
	like = f"%{(search or '').strip()}%"
	rows = frappe.get_all(
		"Student",
		or_filters=[["student_name", "like", like], ["name", "like", like], ["educore_national_id", "like", like]],
		fields=["name", "student_name", "campus"],
		order_by="student_name asc",
		limit=20,
	)
	allowed = campuses()
	return [{**r, "owing": owing(r.name)} for r in rows if not r.campus or r.campus in allowed]


@frappe.whitelist(methods=["POST"])
def take(student: str, method: str, amount: float, reference: str | None = None, remarks: str | None = None) -> dict:
	name = counter.take(student, method, amount, reference, remarks)
	return {"receipt": name, **overview()}


@frappe.whitelist(methods=["POST"])
def cash_up(counted_cash: float = 0, counted_card: float = 0, counted_cheque: float = 0, note: str | None = None) -> dict:
	counter.cash_up(counted_cash, counted_card, counted_cheque, note)
	return overview()


@frappe.whitelist(methods=["POST"])
def sign_off(name: str, note: str | None = None) -> dict:
	counter.sign_off(name, note)
	return overview()


@frappe.whitelist(methods=["POST"])
def return_cash_up(name: str, reason: str) -> dict:
	counter.return_cash_up(name, reason)
	return overview()


@frappe.whitelist(methods=["GET"])
def receipt(name: str):
	"""The printed receipt"""
	from educore.api.v1.documents import _send

	if not counter.can_see(name):
		frappe.throw(_("Not your receipt"), frappe.PermissionError)
	_send(f"{name}.pdf", counter.receipt_html(name))
