"""Emails and inbox notices for purchase requests and assets (educore.notifications)."""

import frappe
from frappe import _
from frappe.utils import get_fullname

from educore import notifications
from educore.access import approvals

SIGNED = _("Procurement")


def _money(amount) -> str:
	return "N$" + frappe.format(amount, {"fieldtype": "Float", "precision": 2})


def to_decide(doc):
	"""To the budget holder, or to those who hold the Purchases approval"""
	from educore.procurement import requests

	lines = [
		_("{0} asks to buy for {1}: {2}.").format(doc.employee_name, doc.department, doc.purpose),
		_("Estimated total {0}.").format(_money(doc.total)),
	]
	if doc.over_budget:
		lines.append(_("This is over the unit's budget for {0} ({1} left).").format(doc.budget_year, _money(doc.budget_left)))
	if doc.status == requests.HOLDER:
		notifications.email(doc.budget_holder, _("Purchase request to approve: {0}").format(doc.employee_name), lines, "purchase-requests?tab=decide", doc, SIGNED)
		return
	if doc.budget_holder_note:
		lines.append(_("The budget holder's note: {0}").format(doc.budget_holder_note))
	for user in approvals.users_holding(requests.APPROVAL):
		if user != doc.requester:
			notifications.email(user, _("Purchase request to approve: {0}").format(doc.employee_name), lines, "purchase-requests?tab=decide", doc, SIGNED)


def decided(doc, note: str | None = None):
	from educore.procurement import requests

	if doc.status == requests.APPROVED:
		subject = _("Your purchase request is approved")
		lines = [_("Your request \"{0}\" ({1}) is approved and is with Procurement to buy.").format(doc.purpose, _money(doc.total))]
		for user in frappe.get_all("Has Role", filters={"role": ("in", requests.PROCUREMENT_ROLES), "parenttype": "User"}, pluck="parent", distinct=True):
			notifications.post(user, _("Approved to buy: {0}").format(doc.purpose), _("{0} for {1}, {2}; {3}.").format(doc.employee_name, doc.department, _money(doc.total), _(doc.quotes_needed).lower()), f"/app/purchase-request/{doc.name}", doc)
	elif doc.status == requests.RETURNED:
		subject = _("Your purchase request is returned to you")
		lines = [_("Your request \"{0}\" is returned for you to change and send again.").format(doc.purpose)]
	elif doc.status == requests.CLOSED:
		subject = _("Your purchase request is closed")
		lines = [_("Procurement has closed your request \"{0}\" without buying.").format(doc.purpose)]
		note = doc.closed_note
	else:
		subject = _("Your purchase request is not approved")
		lines = [_("Your request \"{0}\" is not approved.").format(doc.purpose)]
	if note:
		lines.append(note)
	notifications.email(doc.requester, subject, lines, "purchase-requests", doc, SIGNED)


def progress(doc):
	from educore.procurement import requests

	text = {
		requests.ORDERED: _("Ordered: {0}"),
		requests.RECEIVED: _("Delivered: {0}"),
		requests.APPROVED: _("Order cancelled, back with Procurement: {0}"),
	}.get(doc.status)
	if text:
		notifications.post(doc.requester, text.format(doc.purpose), "", "/purchase-requests", doc)


def custody(asset: str, employee: str):
	user = frappe.db.get_value("Employee", employee, "user_id")
	if not user:
		return
	name = frappe.db.get_value("Asset", asset, "asset_name")
	notifications.email(
		user,
		_("An asset is in your custody: {0}").format(name),
		[_("{0} ({1}) is now in your custody. Check that you have it, then acknowledge it on My HR.").format(name, asset)],
		"my-hr?tab=assets",
		frappe.get_doc("Asset", asset),
		_("Finance"),
	)


def disposal_to_decide(doc):
	from educore.procurement import assets

	text = _("{0}: {1}, asked by {2}. {3}").format(doc.asset_name, _(doc.method).lower(), get_fullname(doc.requested_by), doc.reason)
	for user in approvals.users_holding(assets.APPROVAL):
		if user != doc.requested_by:
			notifications.post(user, _("Asset disposal to approve: {0}").format(doc.asset_name), text, "/purchase-requests?tab=disposals", doc)


def disposal_decided(doc):
	approved = doc.status == "Approved"
	subject = (_("Disposal approved: {0}") if approved else _("Disposal not approved: {0}")).format(doc.asset_name)
	notifications.post(doc.requested_by, subject, doc.decision_note or "", f"/app/asset-disposal/{doc.name}", doc)


def not_found(doc):
	from educore.procurement import assets

	missing = ", ".join(line.asset_name for line in doc.lines if line.found == "Not found")
	for user in approvals.users_holding(assets.APPROVAL):
		notifications.post(
			user,
			_("Assets not found at {0}: {1}").format(doc.campus, doc.not_found),
			_("The {0} verification did not find: {1}.").format(doc.year, missing),
			f"/app/asset-verification/{doc.name}",
			doc,
		)
