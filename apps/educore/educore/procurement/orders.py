"""Buying in the back office from an approved purchase request (educore.procurement.requests).

Every purchase order names its approved request (Purchase Request), and before it is submitted:
- the quotations the value needs are in: submitted Supplier Quotations for the request from different
  suppliers (one, or three), or above the three-quotation limit a resolution in force of the bid committee on the
  request (Committee Resolution, reference Purchase Request);
- the request's orders together stay within the approved amount plus the tolerance (Procurement Settings);
  more needs a new request;
- (Institution Settings > Purchasing) the supplier is one who quoted, no dearer than they quoted beyond the
  tolerance; a supplier other than the lowest needs a reason on the order; requests of the same unit for the same
  things close together count together for the quotations needed; and nobody orders what they asked for or approved.
A goods received note is not submitted by whoever placed the order, and a supplier invoice needs an order and goods
received (ERPNext's Buying Settings, kept in step with Institution Settings) unless its supplier's group is exempt.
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


def _money(v) -> str:
	return frappe.format(flt(v, 2), {"fieldtype": "Float", "precision": 2})


def _rules():
	from educore.institution import rules

	return rules


def check_order(doc, method=None):
	"""Purchase Order before_submit"""
	rules = _rules()
	request = _request(doc.get("educore_purchase_request"))
	user = frappe.session.user
	if rules.on("purchase_keep_roles_apart") and user != "Administrator" and user in {request.requester, request.budget_holder, request.bursar}:
		frappe.throw(_("You asked for or approved {0}: someone else in Procurement orders it").format(request.name), frappe.PermissionError)
	others = sum(flt(p.base_grand_total) for p in requests.orders(request.name) if p.name != doc.name)
	ordered = others + flt(doc.base_grand_total or doc.grand_total)
	limit = flt(request.total) * (1 + flt(requests.settings().order_tolerance) / 100)
	if ordered > limit + 0.005:
		frappe.throw(
			_("Orders for {0} would come to N${1}, more than the approved N${2} and its tolerance: the requester sends a new request for the rest").format(
				request.name, _money(ordered), _money(request.total)
			)
		)
	together = requests.split_total(request)
	needed = requests.quotes_for(max(flt(request.total), ordered, together))
	split = together > flt(request.total) and requests.quotes_for(together) != requests.quotes_for(max(flt(request.total), ordered))
	if needed == requests.BID:
		if not bid_resolution(request.name):
			frappe.throw(
				_("Above N${0} the bid committee decides: record its resolution on purchase request {1} first").format(
					frappe.format(requests.settings().three_quote_limit, {"fieldtype": "Float", "precision": 0}), request.name
				)
				+ (" " + _("(with the unit's other requests for the same things, N${0})").format(_money(together)) if split else "")
			)
	else:
		have, want = quotations(request.name), 1 if needed == requests.ONE else 3
		if have < want:
			frappe.throw(
				_("{0} needs quotations from {1} different suppliers; {2} submitted").format(request.name, want, have)
				+ (" " + _("(with the unit's other requests for the same things, N${0})").format(_money(together)) if split else "")
			)
		check_quotes(doc, request)
	doc.educore_ordered_by = user


def check_quotes(doc, request):
	"""The supplier quoted; their quotation is the lowest or the order says why; nothing dearer than they quoted"""
	rules = _rules()
	quotes = frappe.get_all(
		"Supplier Quotation", filters={"educore_purchase_request": request.name, "docstatus": 1}, fields=["name", "supplier", "supplier_name", "base_grand_total"], limit=0
	)
	best: dict[str, float] = {}
	for q in quotes:
		best[q.supplier] = min(best.get(q.supplier, flt(q.base_grand_total)), flt(q.base_grand_total))
	if doc.supplier not in best:
		if rules.on("purchase_supplier_must_quote"):
			frappe.throw(_("{0} did not quote for {1}: order from a supplier who quoted").format(doc.supplier_name or doc.supplier, request.name))
		return
	lowest = min(best, key=best.get)
	if rules.on("purchase_lowest_or_reason") and best[doc.supplier] > best[lowest] + 0.005 and not (doc.get("educore_quote_reason") or "").strip():
		name = next((q.supplier_name for q in quotes if q.supplier == lowest), lowest)
		frappe.throw(
			_("{0}'s quotation is not the lowest ({1} quoted N${2}): say on the order why it goes to {0}").format(doc.supplier_name or doc.supplier, name, _money(best[lowest]))
		)
	if not rules.on("purchase_supplier_must_quote"):
		return
	quoted: dict[str, float] = {}
	theirs = [q.name for q in quotes if q.supplier == doc.supplier]
	for row in frappe.get_all("Supplier Quotation Item", filters={"parent": ("in", theirs), "parenttype": "Supplier Quotation"}, fields=["item_code", "base_rate"], limit=0):
		quoted[row.item_code] = min(quoted.get(row.item_code, flt(row.base_rate)), flt(row.base_rate))
	tolerance = flt(requests.settings().order_tolerance)
	for row in doc.items:
		was = quoted.get(row.item_code)
		if was is not None and flt(row.base_rate or row.rate) > was * (1 + tolerance / 100) + 0.005:
			frappe.throw(
				_("{0} is ordered at N${1}, more than the N${2} {3} quoted and its tolerance").format(
					row.item_name or row.item_code, _money(row.base_rate or row.rate), _money(was), doc.supplier_name or doc.supplier
				)
			)


def check_receipt(doc, method=None):
	"""Purchase Receipt before_submit: nobody receives goods on an order they placed"""
	user = frappe.session.user
	if user == "Administrator" or not _rules().on("purchase_keep_roles_apart"):
		return
	for po in {row.purchase_order for row in doc.items if row.get("purchase_order")}:
		if frappe.db.get_value("Purchase Order", po, "educore_ordered_by") == user:
			frappe.throw(_("You placed order {0}: someone else receives the goods").format(po), frappe.PermissionError)


def _exempt_groups() -> set[str]:
	return {g.strip() for g in _rules().text("purchase_exempt_supplier_groups").splitlines() if g.strip()}


def apply_buying_rules():
	"""Keep ERPNext's Buying Settings, and the exemption of each supplier, in step with Institution Settings"""
	required = _rules().on("purchase_order_receipt_required")
	frappe.db.set_single_value("Buying Settings", {"po_required": "Yes" if required else "No", "pr_required": "Yes" if required else "No"})
	if required:
		frappe.db.set_single_value("Buying Settings", "maintain_same_rate", 1)
	meta = frappe.get_meta("Supplier")
	fields = [f for f in ("allow_purchase_invoice_creation_without_purchase_order", "allow_purchase_invoice_creation_without_purchase_receipt") if meta.has_field(f)]
	exempt = _exempt_groups() if required else set()
	for field in fields:
		frappe.db.sql(f"update `tabSupplier` set `{field}` = 0")
		if exempt:
			frappe.db.sql(f"update `tabSupplier` set `{field}` = 1 where supplier_group in %(groups)s", {"groups": tuple(exempt)})


def supplier_exemption(doc, method=None):
	"""Supplier validate: a supplier of an exempt group is paid without an order; any other is not"""
	if not _rules().on("purchase_order_receipt_required"):
		return
	exempt = 1 if doc.supplier_group in _exempt_groups() else 0
	for field in ("allow_purchase_invoice_creation_without_purchase_order", "allow_purchase_invoice_creation_without_purchase_receipt"):
		if doc.meta.has_field(field):
			doc.set(field, exempt)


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
