"""Assets, on ERPNext's Asset: the register, custody, moves, the yearly verification, disposal and depreciation.

- Finance keeps the register in the back office (an asset bought through procurement is made from the purchase
  receipt of a fixed-asset item; one already owned is entered as existing). Each asset has its campus (Location,
  one per campus), its room there, and the member of staff responsible for it (custodian).
- ERPNext records an asset's first location and custodian as its first Asset Movement when it is submitted, so
  every custodian, the first included, is set through a movement.
- The custodian acknowledges each asset in their custody on My HR; a new custodian is told and acknowledges again.
- Moves between rooms, campuses or custodians are Asset Movements, submitted by Stores or Finance, who are
  recorded as approving them. A member of staff cannot be marked as having left while assets are in their custody.
- Once a year Stores checks every asset of each campus where the register says (Asset Verification); an asset
  found in another room moves there on the register, and those not found are reported to the Bursar.
- An asset is written off, sold or donated only once the holder of the "Asset disposals" approval (the Bursar
  by default) has approved it (Asset Disposal), never by the person who asked; the record stays, retired.
- Depreciation: by category (Asset Category), straight line over the years Finance sets.
"""

import frappe
from frappe import _
from frappe.utils import flt, now_datetime, nowdate

from educore.access import approvals

APPROVAL = "asset_disposal"
RETIRED = ("Sold", "Scrapped", "Capitalized", "Cancelled", "Draft")
REQUESTED, APPROVED, REJECTED, DONE, WITHDRAWN = "Requested", "Approved", "Not approved", "Done", "Withdrawn"
#: category: (fixed asset account, years, account type to create it as when missing)
CATEGORIES = {
	"Computers and ICT": ("Electronic Equipment", 3),
	"Furniture": ("Furniture and Fixtures", 10),
	"Office and Laboratory Equipment": ("Office Equipment", 5),
	"Vehicles": ("Motor Vehicles", 5),
}


# --- setup ----------------------------------------------------------------------------------------------


def ensure_defaults():
	_fiscal_years()
	for campus in frappe.get_all("Campus", fields=["name", "campus_name", "company"], limit=0):
		ensure_campus(campus)
	for company in frappe.get_all("Company", fields=["name", "abbr"], limit=0):
		_categories(company)
	_permissions()


def _fiscal_years():
	"""This financial year and the next as ERPNext Fiscal Years, from the month the university's year starts"""
	from educore.finance import financial_year

	this = financial_year.year_of()
	for year in (this, this + 1):
		financial_year.ensure(year)


def ensure_campus(campus, method=None):
	"""Each campus's asset location and stores (Campus on_update)"""
	name = campus.campus_name
	if not frappe.db.exists("Location", {"educore_campus": campus.name}):
		if frappe.db.exists("Location", name):
			frappe.db.set_value("Location", name, "educore_campus", campus.name)
		else:
			frappe.get_doc({"doctype": "Location", "location_name": name, "educore_campus": campus.name}).insert(ignore_permissions=True)
	company = campus.company
	if company:
		abbr = frappe.db.get_value("Company", company, "abbr")
		if not frappe.db.exists("Warehouse", f"{name} Stores - {abbr}"):
			parent = frappe.db.get_value("Warehouse", {"company": company, "is_group": 1, "parent_warehouse": ("in", ("", None))})
			frappe.get_doc({"doctype": "Warehouse", "warehouse_name": f"{name} Stores", "company": company, "parent_warehouse": parent}).insert(
				ignore_permissions=True
			)


def _account(company, label: str) -> str | None:
	name = f"{label} - {company.abbr}"
	if frappe.db.exists("Account", name):
		return name
	parent = frappe.db.get_value("Account", {"company": company.name, "is_group": 1, "account_name": "Fixed Assets"})
	if not parent:
		return None
	frappe.get_doc(
		{"doctype": "Account", "account_name": label, "company": company.name, "parent_account": parent, "account_type": "Fixed Asset", "root_type": "Asset"}
	).insert(ignore_permissions=True)
	return name


def _categories(company):
	c = frappe.db.get_value(
		"Company", company.name, ["accumulated_depreciation_account", "depreciation_expense_account", "capital_work_in_progress_account"], as_dict=True
	)
	for category, (account, years) in CATEGORIES.items():
		if frappe.db.exists("Asset Category", category):
			continue
		fixed = _account(company, account)
		if not fixed:
			continue
		frappe.get_doc(
			{
				"doctype": "Asset Category",
				"asset_category_name": category,
				"enable_cwip_accounting": 0,
				"finance_books": [{"depreciation_method": "Straight Line", "total_number_of_depreciations": years, "frequency_of_depreciation": 12}],
				"accounts": [
					{
						"company_name": company.name,
						"fixed_asset_account": fixed,
						"accumulated_depreciation_account": c.accumulated_depreciation_account,
						"depreciation_expense_account": c.depreciation_expense_account,
						"capital_work_in_progress_account": c.capital_work_in_progress_account,
					}
				],
			}
		).insert(ignore_permissions=True)


def _permissions():
	"""Stores moves assets (ERPNext gives Asset Movement only to the Stock and Accounts Managers)"""
	from frappe.permissions import add_permission, update_permission_property

	for doctype in ("Asset Movement",):
		for role in ("Stock User", "Accounts User"):
			if not frappe.db.exists("Custom DocPerm", {"parent": doctype, "role": role, "permlevel": 0}):
				add_permission(doctype, role, 0)
			for ptype in ("write", "create", "submit"):
				update_permission_property(doctype, role, 0, ptype, 1)


# --- the register ---------------------------------------------------------------------------------------


def campus_of(location: str | None) -> str | None:
	return frappe.db.get_value("Location", location, "educore_campus") if location else None


def _check_room(room: str | None, location: str | None):
	if room and location:
		campus = campus_of(location)
		if campus and frappe.db.get_value("Room", room, "campus") != campus:
			frappe.throw(_("{0} is not on {1}").format(frappe.db.get_value("Room", room, "room_name") or room, campus))


def validate_asset(doc, method=None):
	_check_room(doc.get("educore_room"), doc.location)


def _new_custodian(asset: str, employee: str):
	frappe.db.set_value("Asset", asset, {"educore_custodian_since": nowdate(), "educore_acknowledged_on": None}, update_modified=False)
	from educore.procurement import notify

	notify.custody(asset, employee)


def active(filters: dict) -> list:
	return frappe.get_all(
		"Asset",
		filters={**filters, "docstatus": 1, "status": ("not in", RETIRED)},
		fields=["name", "asset_name", "asset_category", "location", "educore_room", "custodian", "educore_custodian_since", "educore_acknowledged_on", "educore_last_verified"],
		order_by="asset_name asc",
		limit=0,
	)


def custody(employee: str) -> list[dict]:
	rows = active({"custodian": employee})
	rooms = {r.name: r.room_name for r in frappe.get_all("Room", filters={"name": ("in", [a.educore_room for a in rows if a.educore_room] or [""])}, fields=["name", "room_name"])}
	return [
		{
			"name": a.name,
			"asset_name": a.asset_name,
			"category": a.asset_category,
			"campus": campus_of(a.location) or a.location,
			"room": rooms.get(a.educore_room),
			"since": str(a.educore_custodian_since) if a.educore_custodian_since else None,
			"acknowledged_on": str(a.educore_acknowledged_on) if a.educore_acknowledged_on else None,
		}
		for a in rows
	]


def acknowledge(employee: str, asset: str):
	if frappe.db.get_value("Asset", asset, "custodian") != employee:
		frappe.throw(_("This asset is not in your custody"), frappe.PermissionError)
	frappe.db.set_value("Asset", asset, "educore_acknowledged_on", now_datetime(), update_modified=False)


def movement_validate(doc, method=None):
	for row in doc.assets:
		_check_room(row.get("educore_target_room"), row.target_location or frappe.db.get_value("Asset", row.asset, "location"))


def movement_submitted(doc, method=None):
	doc.db_set("educore_approved_by", frappe.session.user)
	for row in doc.assets:
		if row.get("educore_target_room"):
			frappe.db.set_value("Asset", row.asset, "educore_room", row.educore_target_room, update_modified=False)
		elif row.source_location and row.target_location and campus_of(row.target_location) != campus_of(row.source_location):
			frappe.db.set_value("Asset", row.asset, "educore_room", None, update_modified=False)
		if row.to_employee and row.to_employee != row.from_employee:
			_new_custodian(row.asset, row.to_employee)


def check_leaving(doc, method=None):
	"""Employee validate: their assets are handed over before they are marked as having left"""
	if doc.status != "Left" or doc.is_new() or frappe.db.get_value("Employee", doc.name, "status") == "Left":
		return
	held = active({"custodian": doc.name})
	if held:
		frappe.throw(
			_("{0} still has {1} asset(s) in their custody ({2}): move them to another custodian first (Asset Movement)").format(
				doc.employee_name, len(held), ", ".join(a.asset_name for a in held[:5])
			),
			title=_("Assets to hand over"),
		)


# --- disposal -------------------------------------------------------------------------------------------


def validate_disposal(doc):
	if doc.is_new():
		doc.status, doc.requested_by = REQUESTED, frappe.session.user
		if frappe.db.get_value("Asset", doc.asset, "docstatus") != 1 or frappe.db.get_value("Asset", doc.asset, "status") in RETIRED:
			frappe.throw(_("Only an asset on the register can be disposed of"))
		if frappe.db.exists("Asset Disposal", {"asset": doc.asset, "status": ("in", (REQUESTED, APPROVED))}):
			frappe.throw(_("This asset's disposal is already asked for"))
	elif doc.has_value_changed("status") and not doc.flags.educore_decision:
		frappe.throw(_("The disposal is decided by the holder of the Asset disposals approval"))
	if doc.method == "Sale" and not doc.recipient:
		frappe.throw(_("Name the buyer"))


def disposal_requested(doc):
	from educore.procurement import notify

	notify.disposal_to_decide(doc)


def can_decide_disposal(doc, user: str | None = None) -> bool:
	user = user or frappe.session.user
	return doc.status == REQUESTED and doc.requested_by != user and approvals.can(APPROVAL, user)


def decide_disposal(name: str, approve: bool, note: str | None = None):
	doc = frappe.get_doc("Asset Disposal", name)
	if not can_decide_disposal(doc):
		frappe.throw(_("This disposal is not yours to decide"), frappe.PermissionError)
	note = (note or "").strip() or None
	if not approve and not note:
		frappe.throw(_("Say why"))
	doc.status = APPROVED if approve else REJECTED
	doc.decided_by, doc.decided_on, doc.decision_note = frappe.session.user, now_datetime(), note
	doc.flags.educore_decision = True
	doc.flags.ignore_permissions = True
	doc.save()
	from educore.procurement import notify

	notify.disposal_decided(doc)
	return doc


def withdraw_disposal(name: str):
	doc = frappe.get_doc("Asset Disposal", name)
	if doc.requested_by != frappe.session.user or doc.status != REQUESTED:
		frappe.throw(_("Only the person who asked withdraws a disposal not yet decided"), frappe.PermissionError)
	doc.status = WITHDRAWN
	doc.flags.educore_decision = True
	doc.save(ignore_permissions=True)


def _approved(asset: str, methods: tuple) -> str | None:
	return frappe.db.get_value("Asset Disposal", {"asset": asset, "status": APPROVED, "method": ("in", methods)})


def _done(name: str):
	frappe.db.set_value("Asset Disposal", name, "status", DONE)


@frappe.whitelist(methods=["POST"])
def scrap_asset(asset_name: str, scrap_date=None):
	"""ERPNext's scrapping (write-off or donation), once the disposal is approved"""
	from erpnext.assets.doctype.asset.depreciation import scrap_asset as erpnext_scrap

	if not set(frappe.get_roles()) & {"Accounts Manager", "Accounts User"}:
		frappe.throw(_("Finance writes off an asset"), frappe.PermissionError)
	disposal = _approved(asset_name, ("Write-off", "Donation"))
	if not disposal:
		frappe.throw(_("Writing off or donating this asset needs an approved Asset Disposal first"), title=_("Asset disposal"))
	if frappe.db.get_value("Asset Disposal", disposal, "requested_by") == frappe.session.user:
		frappe.throw(_("Someone other than who asked for the disposal writes the asset off"), frappe.PermissionError)
	result = erpnext_scrap(asset_name, scrap_date)
	_done(disposal)
	return result


def check_sale(doc, method=None):
	"""Sales Invoice before_submit: a sold asset needs an approved sale"""
	for row in doc.items:
		if not (row.get("is_fixed_asset") and row.get("asset")) or doc.is_return:
			continue
		disposal = _approved(row.asset, ("Sale",))
		if not disposal:
			frappe.throw(_("Selling {0} needs an approved Asset Disposal (sale) first").format(row.asset), title=_("Asset disposal"))
		# sold as approved: to the approved buyer, for at least the approved price
		proceeds, buyer = frappe.db.get_value("Asset Disposal", disposal, ["proceeds", "recipient"])
		if flt(row.amount) + 0.009 < flt(proceeds):
			frappe.throw(_("{0} was approved for sale at {1}, not {2}").format(row.asset, frappe.format(proceeds, "Currency"), frappe.format(row.amount, "Currency")), title=_("Asset disposal"))
		named = {(doc.customer or "").strip().lower(), (doc.customer_name or "").strip().lower()}
		if buyer and buyer.strip().lower() not in named:
			frappe.throw(_("{0} was approved for sale to {1}, not {2}").format(row.asset, buyer, doc.customer_name or doc.customer), title=_("Asset disposal"))


def sale_submitted(doc, method=None):
	for row in doc.items:
		if row.get("is_fixed_asset") and row.get("asset") and not doc.is_return:
			disposal = _approved(row.asset, ("Sale",))
			if disposal:
				_done(disposal)


def disposals_waiting(user: str | None = None) -> list:
	user = user or frappe.session.user
	rows = frappe.get_all("Asset Disposal", filters={"status": REQUESTED}, fields=["*"], order_by="creation asc", limit=0)
	return [r for r in rows if can_decide_disposal(frappe._dict(r), user)]


# --- the yearly verification ----------------------------------------------------------------------------


def lines_for(campus: str) -> list[dict]:
	locations = frappe.get_all("Location", filters={"educore_campus": campus}, pluck="name") or [""]
	return [
		{"asset": a.name, "asset_name": a.asset_name, "expected_room": a.educore_room, "custodian": a.custodian}
		for a in active({"location": ("in", locations)})
	]


@frappe.whitelist()
def verification_lines(campus: str) -> list[dict]:
	frappe.has_permission("Asset Verification", "create", throw=True)
	return lines_for(campus)


def validate_verification(doc):
	if not doc.lines and doc.campus:
		for line in lines_for(doc.campus):
			doc.append("lines", line)
	doc.not_found = sum(1 for line in doc.lines if line.found == "Not found")
	for line in doc.lines:
		if line.found == "In another room":
			if not line.actual_room:
				frappe.throw(_("{0}: say which room it was found in").format(line.asset_name))
			if frappe.db.get_value("Room", line.actual_room, "campus") != doc.campus:
				frappe.throw(_("{0}: the room is not on {1}").format(line.asset_name, doc.campus))


def check_answered(doc):
	missing = [line for line in doc.lines if not line.found]
	if missing:
		frappe.throw(_("Say whether each asset was found: {0}").format(", ".join(line.asset_name for line in missing[:5])))


def verification_submitted(doc):
	doc.db_set("verified_by", frappe.session.user)
	for line in doc.lines:
		values = {"educore_last_verified": doc.verified_on or nowdate()} if line.found != "Not found" else {}
		if line.found == "In another room":
			values["educore_room"] = line.actual_room
		if values:
			frappe.db.set_value("Asset", line.asset, values, update_modified=False)
	if doc.not_found:
		from educore.procurement import notify

		notify.not_found(doc)


def unverified(campus: str, year: int | None = None) -> bool:
	from educore.finance import financial_year

	year = year or financial_year.year_of()
	return not frappe.db.exists("Asset Verification", {"campus": campus, "year": year, "docstatus": 1})


def unacknowledged(employee: str) -> int:
	return sum(1 for a in active({"custodian": employee}) if not a.educore_acknowledged_on)

