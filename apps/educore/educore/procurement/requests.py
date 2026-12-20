"""Purchase requests: any member of staff asks to buy for their unit; Procurement buys in the back office.

- The request names the unit (department or office) whose budget pays, what is needed, roughly what it costs, and
  why. It goes to the budget holder: the requester's line manager (Employee "reports to"); with none, straight to
  the Bursar.
- The budget holder approves, returns it to be changed, or does not approve it. Over the unit's yearly budget
  (Unit Budget, kept by Finance; a unit without one is over), the budget holder must say why it should go ahead.
- The holder of the "Purchases" approval (the Bursar by default; educore.access.approvals) then approves every
  request over the Bursar's limit or over budget. Nobody approves their own request.
- Approved, it goes to Procurement, who buy in the back office: quotations by value (one up to the first limit,
  three up to the second, above that a resolution of the bid committee on the request; Procurement Settings),
  then the purchase order. No purchase order is submitted without an approved request, enough quotations from
  different suppliers, and a total within the tolerance of the approved amount (educore.procurement.orders).
- The requester follows it: ordered once a purchase order is submitted, received once everything ordered has
  been received.
- The budget committed is the estimated total of the unit's approved, ordered and received requests that year.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt, get_fullname, getdate, now_datetime

from educore.access import approvals
from educore.staff import leave

DOCTYPE = "Purchase Request"
SETTINGS = "Procurement Settings"
APPROVAL = "purchase"
HOLDER, BURSAR, APPROVED, ORDERED, RECEIVED = "With budget holder", "With Bursar", "Approved", "Ordered", "Received"
RETURNED, REJECTED, WITHDRAWN, CLOSED = "Returned", "Not approved", "Withdrawn", "Closed"
COMMITTED = (APPROVED, ORDERED, RECEIVED)
OPEN = (HOLDER, BURSAR)
ONE, THREE, BID = "One quotation", "Three quotations", "Bid committee"
FINANCE_ROLES = ("Accounts Manager", "Accounts User")
PROCUREMENT_ROLES = ("Purchase Manager", "Purchase User")


# --- settings and budgets -------------------------------------------------------------------------------


def ensure_defaults():
	from educore.institution import committees

	doc = frappe.get_single(SETTINGS)
	if doc.bid_committee:
		return
	doc.one_quote_limit = doc.one_quote_limit or 5000
	doc.three_quote_limit = doc.three_quote_limit or 100000
	doc.bursar_over = doc.bursar_over or 50000
	doc.order_tolerance = 10 if doc.order_tolerance is None else doc.order_tolerance
	doc.bid_committee = committees.ensure(
		"Bid Committee", "Other", "Decides purchases above the three-quotation limit: the bids received and the supplier chosen."
	)
	doc.flags.ignore_permissions = True
	doc.save()


def settings():
	return frappe.get_cached_doc(SETTINGS)


def validate_settings(doc):
	if flt(doc.three_quote_limit) <= flt(doc.one_quote_limit):
		frappe.throw(_("The three-quotation limit must be above the one-quotation limit"))
	if flt(doc.order_tolerance) < 0 or flt(doc.order_tolerance) > 50:
		frappe.throw(_("The tolerance is between 0% and 50%"))


def validate_budget(doc):
	if frappe.db.get_value("Department", doc.department, "is_group"):
		frappe.throw(_("Budgets are for a department or office, not a group of them"))
	if flt(doc.amount) < 0:
		frappe.throw(_("A budget cannot be negative"))


def quotes_for(amount) -> str:
	s = settings()
	if flt(amount) <= flt(s.one_quote_limit):
		return ONE
	if flt(amount) <= flt(s.three_quote_limit):
		return THREE
	return BID


def budget(department: str, year: int | None = None, exclude: str | None = None) -> dict:
	"""The unit's budget that year, what its approved requests have committed, and what is left"""
	from educore.finance import financial_year

	year = cint(year) or financial_year.year_of()
	amount = frappe.db.get_value("Unit Budget", {"department": department, "year": year}, "amount")
	filters = {"department": department, "budget_year": year, "status": ("in", COMMITTED)}
	if exclude:
		filters["name"] = ("!=", exclude)
	committed = sum(flt(t) for t in frappe.get_all(DOCTYPE, filters=filters, pluck="total", limit=0))
	return {
		"year": year,
		"label": financial_year.label(year),
		"set": amount is not None,
		"amount": flt(amount),
		"committed": committed,
		"left": flt(amount) - committed if amount is not None else 0,
	}


# --- the requester --------------------------------------------------------------------------------------


def units() -> list[dict]:
	"""The departments and offices a request can be charged to"""
	return frappe.get_all(
		"Department", filters={"is_group": 0, "disabled": 0, "name": ("!=", "All Departments")}, fields=["name", "department_name"], order_by="department_name asc", limit=0
	)


def _clean_items(items: list[dict]) -> list[dict]:
	out = []
	for row in items or []:
		description = (row.get("description") or "").strip()
		if not description:
			continue
		qty, rate = flt(row.get("qty")), flt(row.get("rate"))
		if qty <= 0:
			frappe.throw(_("{0}: the quantity must be more than nothing").format(description))
		if rate < 0:
			frappe.throw(_("{0}: the price cannot be negative").format(description))
		out.append({"description": description, "qty": qty, "uom": (row.get("uom") or "").strip() or _("Each"), "rate": rate, "amount": flt(qty * rate, 2)})
	if not out:
		frappe.throw(_("Add at least one item"))
	return out


def send(employee: str, values: dict, name: str | None = None):
	"""A new request, or a returned one changed and sent again, to its budget holder"""
	user = frappe.session.user
	if name:
		doc = frappe.get_doc(DOCTYPE, name)
		if doc.requester != user:
			frappe.throw(_("Not your request"), frappe.PermissionError)
		if doc.status != RETURNED:
			frappe.throw(_("Only a returned request can be changed"))
	else:
		doc = frappe.new_doc(DOCTYPE)
		doc.requester, doc.employee = user, employee
		doc.employee_name = frappe.db.get_value("Employee", employee, "employee_name")
	department = values.get("department")
	if not department or department not in {u.name for u in units()}:
		frappe.throw(_("Choose the unit whose budget pays"))
	purpose = (values.get("purpose") or "").strip()
	if not purpose:
		frappe.throw(_("Say what it is for"))
	campus = values.get("campus") or None
	if campus and not frappe.db.exists("Campus", campus):
		frappe.throw(_("No such campus"))
	needed_by = getdate(values["needed_by"]) if values.get("needed_by") else None
	if needed_by and needed_by < getdate():
		frappe.throw(_("The date it is needed by has passed"))
	items = _clean_items(values.get("items"))
	doc.department, doc.campus, doc.purpose, doc.needed_by = department, campus, purpose, needed_by
	doc.items = []
	for row in items:
		doc.append("items", row)
	doc.total = sum(r["amount"] for r in items)
	if doc.total <= 0:
		frappe.throw(_("Give an estimated price, so the request can be checked against the budget"))
	doc.quotes_needed = quotes_for(doc.total)
	from educore.finance import financial_year

	doc.budget_year = financial_year.year_of()
	b = budget(department, doc.budget_year, exclude=doc.name if not doc.is_new() else None)
	doc.budget, doc.budget_left = b["amount"], b["left"]
	doc.over_budget = 1 if (not b["set"] or doc.total > b["left"]) else 0
	doc.sent_on = now_datetime()
	doc.budget_holder = leave.approver(employee)
	for field in ("budget_holder_on", "budget_holder_note", "bursar", "bursar_on", "bursar_note"):
		doc.set(field, None)
	doc.status = HOLDER if doc.budget_holder else BURSAR
	doc.flags.ignore_permissions = True
	doc.save()
	from educore.procurement import notify

	notify.to_decide(doc)
	return doc


def withdraw(name: str):
	doc = frappe.get_doc(DOCTYPE, name)
	if doc.requester != frappe.session.user:
		frappe.throw(_("Not your request"), frappe.PermissionError)
	if doc.status not in (*OPEN, RETURNED):
		frappe.throw(_("Only a request not yet approved can be withdrawn"))
	doc.status = WITHDRAWN
	doc.flags.ignore_permissions = True
	doc.save()
	return doc


# --- deciding -------------------------------------------------------------------------------------------


def needs_bursar(doc) -> bool:
	return bool(doc.over_budget) or flt(doc.total) > flt(settings().bursar_over)


def can_decide(doc, user: str | None = None) -> bool:
	user = user or frappe.session.user
	if doc.requester == user:
		return False  # never one's own
	if doc.status == HOLDER:
		from educore.staff import acting

		# the budget holder, someone acting for them, or the Bursar once it has waited too long
		return (
			doc.budget_holder == user
			or acting.covers(user, doc.budget_holder)
			or (approvals.can(APPROVAL, user) and acting.waited_too_long(doc.modified))
		)
	if doc.status == BURSAR:
		return approvals.can(APPROVAL, user)
	return False


def decide(name: str, action: str, note: str | None = None):
	"""approve, return (to be changed and sent again) or reject"""
	doc = frappe.get_doc(DOCTYPE, name)
	if not can_decide(doc):
		frappe.throw(_("This request is not yours to decide"), frappe.PermissionError)
	note = (note or "").strip() or None
	if action not in ("approve", "return", "reject"):
		frappe.throw(_("Approve, return or do not approve"))
	at_holder = doc.status == HOLDER
	if action != "approve" and not note:
		frappe.throw(_("Say why: the requester reads it"))
	if action == "approve" and at_holder:
		# the budget may have moved since it was sent
		b = budget(doc.department, doc.budget_year, exclude=doc.name)
		doc.budget, doc.budget_left = b["amount"], b["left"]
		doc.over_budget = 1 if (not b["set"] or flt(doc.total) > b["left"]) else 0
		if doc.over_budget and not note:
			frappe.throw(_("This is over the unit's budget: say why it should go ahead"))
	stamp = now_datetime()
	if at_holder:
		doc.budget_holder, doc.budget_holder_on, doc.budget_holder_note = frappe.session.user, stamp, note
	else:
		doc.bursar, doc.bursar_on, doc.bursar_note = frappe.session.user, stamp, note
	if action == "return":
		doc.status = RETURNED
	elif action == "reject":
		doc.status = REJECTED
	elif at_holder and needs_bursar(doc):
		doc.status = BURSAR
	else:
		doc.status = APPROVED
		doc.quotes_needed = quotes_for(doc.total)
	doc.flags.ignore_permissions = True
	doc.save()
	from educore.procurement import notify

	if doc.status == BURSAR:
		notify.to_decide(doc)
	else:
		notify.decided(doc, note)
	return doc


def close(name: str, note: str):
	"""Procurement closes an approved request it will not buy for (the requester is told why)"""
	if not set(frappe.get_roles()) & {*PROCUREMENT_ROLES}:
		frappe.throw(_("Only Procurement closes a request"), frappe.PermissionError)
	note = (note or "").strip()
	if not note:
		frappe.throw(_("Say why: the requester reads it"))
	doc = frappe.get_doc(DOCTYPE, name)
	if doc.status != APPROVED:
		frappe.throw(_("Only an approved request not yet ordered can be closed"))
	doc.status, doc.closed_note = CLOSED, note
	doc.flags.ignore_permissions = True
	doc.save()
	from educore.procurement import notify

	notify.decided(doc)
	return doc


def queue(user: str | None = None) -> list:
	"""The requests waiting for this person's decision"""
	user = user or frappe.session.user
	from educore.staff import acting

	holders = [user, *acting.acted_for(user)]
	names = set(frappe.get_all(DOCTYPE, filters={"status": HOLDER, "budget_holder": ("in", holders)}, pluck="name", limit=0))
	if approvals.can(APPROVAL, user):
		names |= set(frappe.get_all(DOCTYPE, filters={"status": ("in", (BURSAR, HOLDER))}, pluck="name", limit=0))  # theirs, or stuck
	docs = [frappe.get_doc(DOCTYPE, n) for n in names]
	return sorted((d for d in docs if can_decide(d, user)), key=lambda d: d.sent_on or d.creation)


# --- orders (back office) -------------------------------------------------------------------------------


def orders(name: str) -> list:
	return frappe.get_all(
		"Purchase Order",
		filters={"educore_purchase_request": name, "docstatus": 1},
		fields=["name", "supplier_name", "grand_total", "status", "per_received", "transaction_date", "schedule_date"],
		order_by="transaction_date asc",
		limit=0,
	)


def refresh_status(name: str):
	"""After a purchase order or receipt: ordered, received, or back to approved"""
	doc = frappe.get_doc(DOCTYPE, name)
	if doc.status not in (APPROVED, ORDERED, RECEIVED):
		return
	pos = [p for p in orders(name) if p.status != "Closed" or flt(p.per_received) > 0]
	if not pos:
		status = APPROVED
	elif all(flt(p.per_received) >= 100 for p in pos):
		status = RECEIVED
	else:
		status = ORDERED
	if status != doc.status:
		doc.db_set("status", status)
		from educore.procurement import notify

		notify.progress(doc)


def describe(doc) -> str:
	return _("{0}: {1} (N${2})").format(get_fullname(doc.requester), doc.purpose, frappe.format(doc.total, {"fieldtype": "Float", "precision": 2}))

