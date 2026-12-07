"""Buying in the back office from an approved purchase request (educore.procurement.requests).

Every purchase order names its approved request (Purchase Request), and before it is submitted:
- the quotations the value needs are in: submitted Supplier Quotations for the request from different
  suppliers (one, or three), or above the three-quotation limit a resolution in force of the bid committee on the
  request (Committee Resolution, reference Purchase Request);
- the request's orders together stay within the approved amount plus the tolerance (Procurement Settings);
  more needs a new request.
The request then shows as ordered, and as received once everything ordered has arrived.
"""

import frappe
from frappe import _
from frappe.utils import flt

from educore.procurement import requests


def _request(name):
	if not name:
		frappe.throw(_("Name the approved purchase request this order buys for"), title=_("Purchase request"))
	doc = frappe.get_doc(requests.DOCTYPE, name)
	if doc.status not in (requests.APPROVED, requests.ORDERED):
		frappe.throw(_("Purchase request {0} is {1}: only an approved request can be ordered").format(name, _(doc.status).lower()))
	return doc


def quotations(name: str) -> int:
	"""Different suppliers who quoted for the request"""
	return len(
		set(frappe.get_all("Supplier Quotation", filters={"educore_purchase_request": name, "docstatus": 1}, pluck="supplier", limit=0))
	)


def bid_resolution(name: str) -> str | None:
	committee = requests.settings().bid_committee
	return frappe.db.get_value(
		"Committee Resolution",
		{"committee": committee, "reference_doctype": requests.DOCTYPE, "reference_name": name, "status": "In force"},
	)


def check_order(doc, method=None):
	"""Purchase Order before_submit"""
	request = _request(doc.get("educore_purchase_request"))
	others = sum(flt(p.grand_total) for p in requests.orders(request.name) if p.name != doc.name)
	ordered = others + flt(doc.base_grand_total or doc.grand_total)
	limit = flt(request.total) * (1 + flt(requests.settings().order_tolerance) / 100)
	if ordered > limit + 0.005:
		frappe.throw(
			_("Orders for {0} would come to N${1}, more than the approved N${2} and its tolerance: the requester sends a new request for the rest").format(
				request.name, frappe.format(ordered, {"fieldtype": "Float", "precision": 2}), frappe.format(request.total, {"fieldtype": "Float", "precision": 2})
			)
		)
	needed = requests.quotes_for(max(flt(request.total), ordered))
	if needed == requests.BID:
		if not bid_resolution(request.name):
			frappe.throw(
				_("Above N${0} the bid committee decides: record its resolution on purchase request {1} first").format(
					frappe.format(requests.settings().three_quote_limit, {"fieldtype": "Float", "precision": 0}), request.name
				)
			)
	else:
		have, want = quotations(request.name), 1 if needed == requests.ONE else 3
		if have < want:
			frappe.throw(_("{0} needs quotations from {1} different suppliers; {2} submitted").format(request.name, want, have))


def order_changed(doc, method=None):
	"""Purchase Order on_submit, on_cancel, on_update_after_submit (closed or reopened)"""
	if doc.get("educore_purchase_request"):
		requests.refresh_status(doc.educore_purchase_request)


def receipt_changed(doc, method=None):
	"""Purchase Receipt / Purchase Invoice with stock, submitted or cancelled: the requests of its orders"""
	pos = {row.purchase_order for row in doc.items if row.get("purchase_order")}
	for name in {frappe.db.get_value("Purchase Order", po, "educore_purchase_request") for po in pos}:
		if name:
			requests.refresh_status(name)
