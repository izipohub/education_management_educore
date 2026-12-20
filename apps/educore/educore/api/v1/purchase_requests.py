"""Purchase requests in the app (educore.procurement.requests): each member of staff's own requests, the budget
holder's and the Bursar's decisions, and the asset disposals the Bursar approves (educore.procurement.assets).
Buying itself is Procurement's, in the back office."""

import json

import frappe
from frappe import _
from frappe.utils import get_fullname

from educore.access import approvals
from educore.procurement import assets, orders, requests
from educore.staff import leave


def _employee() -> str:
	employee = leave.employee_of()
	if not employee:
		frappe.throw(_("Purchase requests are made by staff with a staff record"), frappe.PermissionError)
	return employee


def _row(doc, user: str) -> dict:
	return {
		"name": doc.name,
		"status": doc.status,
		"employee_name": doc.employee_name,
		"requester": doc.requester,
		"department": doc.department,
		"campus": doc.campus,
		"purpose": doc.purpose,
		"needed_by": str(doc.needed_by) if doc.needed_by else None,
		"total": doc.total,
		"quotes_needed": doc.quotes_needed,
		"budget_year": doc.budget_year,
		"budget": doc.budget,
		"budget_left": doc.budget_left,
		"over_budget": bool(doc.over_budget),
		"sent_on": str(doc.sent_on) if doc.sent_on else None,
		"items": [{"description": i.description, "qty": i.qty, "uom": i.uom, "rate": i.rate, "amount": i.amount} for i in doc.items],
		"budget_holder_name": get_fullname(doc.budget_holder) if doc.budget_holder else None,
		"budget_holder_on": str(doc.budget_holder_on) if doc.budget_holder_on else None,
		"budget_holder_note": doc.budget_holder_note,
		"bursar_name": get_fullname(doc.bursar) if doc.bursar else None,
		"bursar_on": str(doc.bursar_on) if doc.bursar_on else None,
		"bursar_note": doc.bursar_note,
		"closed_note": doc.closed_note,
		"orders": [
			{"supplier": o.supplier_name, "total": o.grand_total, "received": o.per_received, "date": str(o.transaction_date)}
			for o in requests.orders(doc.name)
		]
		if doc.status in (requests.ORDERED, requests.RECEIVED)
		else [],
		"can_decide": requests.can_decide(doc, user),
		"needs_bursar": requests.needs_bursar(doc),
		"can_withdraw": doc.requester == user and doc.status in (*requests.OPEN, requests.RETURNED),
		"can_change": doc.requester == user and doc.status == requests.RETURNED,
	}


@frappe.whitelist(methods=["GET"])
def overview() -> dict:
	user = frappe.session.user
	employee = leave.employee_of()
	mine = [frappe.get_doc(requests.DOCTYPE, n) for n in frappe.get_all(requests.DOCTYPE, filters={"requester": user}, pluck="name", order_by="creation desc", limit=50)]
	waiting = requests.queue(user)
	disposals = assets.disposals_waiting(user) if approvals.can(assets.APPROVAL, user) else []
	e = frappe.db.get_value("Employee", employee, ["department", "branch"], as_dict=True) if employee else None
	s = requests.settings()
	return {
		"can_request": bool(employee),
		"mine": [_row(d, user) for d in mine],
		"to_decide": [_row(d, user) for d in waiting],
		"decides": bool(waiting) or leave.manages(user) or approvals.can(requests.APPROVAL, user),
		"disposals": [
			{
				"name": d.name, "asset": d.asset, "asset_name": d.asset_name, "method": d.method, "reason": d.reason, "proceeds": d.proceeds,
				"recipient": d.recipient, "requested_by_name": get_fullname(d.requested_by), "requested_on": str(d.creation),
			}
			for d in disposals
		],
		"decides_disposals": approvals.can(assets.APPROVAL, user),
		"units": requests.units(),
		"campuses": frappe.get_all("Campus", filters={"disabled": 0}, pluck="name", order_by="campus_name asc"),
		"my_unit": e.department if e else None,
		"my_campus": frappe.db.get_value("Campus", {"branch": e.branch}) if e and e.branch else None,
		"limits": {"one_quote": s.one_quote_limit, "three_quotes": s.three_quote_limit, "bursar_over": s.bursar_over},
	}


@frappe.whitelist(methods=["GET"])
def budget(department: str) -> dict:
	"""A unit's budget and what is left, for the request form: staff (who may charge a request to a unit) and
	Finance or Procurement only, never students, applicants or sponsors"""
	if not leave.employee_of() and not set(frappe.get_roles()) & {*requests.FINANCE_ROLES, *requests.PROCUREMENT_ROLES, "Bursar"}:
		frappe.throw(_("Unit budgets are for staff"), frappe.PermissionError)
	if not frappe.db.exists("Department", department):
		frappe.throw(_("Choose a unit"))
	return requests.budget(department)


@frappe.whitelist(methods=["POST"])
def send(values: str | dict, name: str | None = None) -> dict:
	values = json.loads(values) if isinstance(values, str) else values
	requests.send(_employee(), values, name or None)
	return overview()


@frappe.whitelist(methods=["POST"])
def withdraw(name: str) -> dict:
	requests.withdraw(name)
	return overview()


@frappe.whitelist(methods=["POST"])
def decide(name: str, action: str, note: str | None = None) -> dict:
	requests.decide(name, action, note)
	return overview()


@frappe.whitelist(methods=["POST"])
def close(name: str, note: str) -> dict:
	"""Procurement, in the back office"""
	requests.close(name, note)
	return {"status": requests.CLOSED}


@frappe.whitelist(methods=["POST"])
def decide_disposal(name: str, approve: int | str, note: str | None = None) -> dict:
	assets.decide_disposal(name, bool(int(approve)), note)
	return overview()


@frappe.whitelist(methods=["GET"])
def quotations(name: str) -> dict:
	"""For Procurement in the back office: what the request still needs before it is ordered"""
	frappe.has_permission(requests.DOCTYPE, "read", name, throw=True)
	return {"quotations": orders.quotations(name), "bid_resolution": orders.bid_resolution(name)}


@frappe.whitelist(methods=["POST"])
def bid_resolution(name: str, reference: str, resolved_on: str, title: str | None = None) -> dict:
	"""Procurement ties the bid committee's resolution to the request (recording it if its secretary has not)"""
	from educore.institution import committees

	if not set(frappe.get_roles()) & {*requests.PROCUREMENT_ROLES}:
		frappe.throw(_("Only Procurement records the bid committee's resolution here"), frappe.PermissionError)
	doc = frappe.get_doc(requests.DOCTYPE, name)
	if doc.status not in (requests.APPROVED, requests.ORDERED):
		frappe.throw(_("Only an approved request is put to the bid committee"))
	resolution = committees.resolution(
		requests.settings().bid_committee, reference, resolved_on, title or _("Award: {0}").format(doc.purpose), requests.DOCTYPE, name
	)
	return {"resolution": resolution}
