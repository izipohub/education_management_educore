"""Demo purchasing and assets (development only): this year's unit budgets, a few items and suppliers, purchase
requests at each step, and assets on the Windhoek campus with their custodians and one disposal to approve.

    bench --site educore.localhost execute educore.setup.demo_procurement.create

Run after the demo staff (educore.setup.demo_staff); adds what is missing.
"""

import frappe
from frappe.utils import add_days, getdate, nowdate

D = "@educore.localhost"
COMPANY = "EduCore Demo University"
#: unit: yearly budget (N$); every other department and office gets the default
BUDGETS = {"Facilities - EDU": 400_000, "Registry - EDU": 120_000, "Examinations - EDU": 60_000}
DEFAULT_BUDGET = 150_000
#: item code: (name, group, stock item, asset category)
ITEMS = {
	"PAPER-A4": ("A4 paper (ream)", "Consumable", 1, None),
	"TONER": ("Printer toner cartridge", "Consumable", 0, None),
	"LAPTOP": ("Laptop computer", "Products", 0, "Computers and ICT"),
	"CHAIR": ("Office chair", "Products", 0, "Furniture"),
	"PROJECTOR": ("Data projector", "Products", 0, "Office and Laboratory Equipment"),
	"PICKUP": ("Pickup truck", "Products", 0, "Vehicles"),
}
SUPPLIERS = ("Namib Office Supplies", "Kalahari Furniture Works", "Windhoek Computer Centre", "Swakop Seating")


def create() -> str:
	from educore.procurement import assets

	frappe.set_user("Administrator")
	# campus stores, asset categories and their accounts: install skipped them on a site without a company yet
	assets.ensure_defaults()
	_budgets()
	_items()
	_requests()
	_assets()
	frappe.db.commit()
	return "procurement demo ready"


def _budgets():
	year = getdate().year
	for unit in frappe.get_all("Department", filters={"is_group": 0, "name": ("!=", "All Departments")}, pluck="name"):
		if not frappe.db.exists("Unit Budget", {"department": unit, "year": year}):
			frappe.get_doc({"doctype": "Unit Budget", "department": unit, "year": year, "amount": BUDGETS.get(unit, DEFAULT_BUDGET)}).insert(ignore_permissions=True)


def _items():
	for code, (name, group, stock, category) in ITEMS.items():
		if not frappe.db.exists("Item", code):
			frappe.get_doc(
				{
					"doctype": "Item", "item_code": code, "item_name": name, "item_group": group, "stock_uom": "Nos",
					"is_stock_item": stock, "is_fixed_asset": 1 if category else 0, "asset_category": category,
					"auto_create_assets": 1 if category else 0, "asset_naming_series": "ACC-ASS-.YYYY.-" if category else None,
				}
			).insert(ignore_permissions=True)
	for supplier in SUPPLIERS:
		if not frappe.db.exists("Supplier", supplier):
			frappe.get_doc({"doctype": "Supplier", "supplier_name": supplier, "supplier_group": "Local", "country": "Namibia"}).insert(ignore_permissions=True)


def _as(login: str):
	frappe.set_user(login + D)


def _employee(login: str) -> str:
	return frappe.db.get_value("Employee", {"user_id": login + D})


def _requests():
	from educore.procurement import requests

	def exists(purpose):
		return frappe.db.exists("Purchase Request", {"purpose": purpose})

	# waiting for the Windhoek campus director
	purpose = "Paper and toner for the Registry counter"
	if not exists(purpose):
		_as("registry-officer.whk")
		requests.send(
			_employee("registry-officer.whk"),
			{
				"department": "Registry - EDU", "campus": "Windhoek Campus", "purpose": purpose, "needed_by": add_days(nowdate(), 14),
				"items": [{"description": "A4 paper, 80 g/m², ream", "qty": 20, "uom": "Ream", "rate": 95}, {"description": "Toner for the counter printer", "qty": 2, "rate": 1100}],
			},
		)
	# over the Bursar's limit: approved by the Pro-Vice-Chancellor, now with the Bursar
	purpose = "Laptops for the Examinations office"
	if not exists(purpose):
		# the Examinations office's budget holder: the Registrar's own manager, who approves it
		from educore.staff import leave

		manager = leave.approver(_employee("registrar"))
		if manager and not frappe.db.get_value("Department", "Examinations - EDU", "educore_budget_holder"):
			frappe.db.set_value("Department", "Examinations - EDU", "educore_budget_holder", manager)
		_as("registrar")
		doc = requests.send(
			_employee("registrar"),
			{"department": "Examinations - EDU", "campus": "Windhoek Campus", "purpose": purpose, "items": [{"description": "Laptop, 16 GB, 14-inch", "qty": 5, "rate": 15000}]},
		)
		if doc.budget_holder:
			frappe.set_user(doc.budget_holder)
			requests.decide(doc.name, "approve", "The examination office's laptops are seven years old.")
	# approved, quoted by three suppliers and ordered
	purpose = "Replacement chairs for Lecture Room 1"
	if not exists(purpose):
		_as("facilities-manager.whk")
		doc = requests.send(
			_employee("facilities-manager.whk"),
			{"department": "Facilities - EDU", "campus": "Windhoek Campus", "purpose": purpose, "items": [{"description": "Stackable lecture chair", "qty": 12, "rate": 1450}]},
		)
		if doc.budget_holder:
			frappe.set_user(doc.budget_holder)
			requests.decide(doc.name, "approve")
		frappe.set_user("Administrator")
		_order(doc.name, "CHAIR", 12, {"Kalahari Furniture Works": 1390, "Swakop Seating": 1480, "Namib Office Supplies": 1525})
	frappe.set_user("Administrator")


def _order(request: str, item: str, qty: int, quotes: dict):
	"""Three quotations, and the order to the cheapest"""
	for supplier, rate in quotes.items():
		frappe.get_doc(
			{
				"doctype": "Supplier Quotation", "supplier": supplier, "company": COMPANY, "educore_purchase_request": request,
				"items": [{"item_code": item, "qty": qty, "rate": rate, "uom": "Nos", "conversion_factor": 1}],
			}
		).insert(ignore_permissions=True).submit()
	supplier, rate = min(quotes.items(), key=lambda q: q[1])
	po = frappe.get_doc(
		{
			"doctype": "Purchase Order", "supplier": supplier, "company": COMPANY, "educore_purchase_request": request,
			"transaction_date": nowdate(), "schedule_date": add_days(nowdate(), 21),
			"items": [{"item_code": item, "qty": qty, "rate": rate, "uom": "Nos", "conversion_factor": 1, "schedule_date": add_days(nowdate(), 21), "warehouse": "Windhoek Campus Stores - EDU"}],
		}
	)
	po.insert(ignore_permissions=True)
	po.submit()


def _assets():
	from educore.procurement import assets

	room = {r.room_name: r.name for r in frappe.get_all("Room", filters={"campus": "Windhoek Campus"}, fields=["name", "room_name"])}
	wanted = [
		("Laptop, Registry counter", "LAPTOP", 15_500, "2025-02-10", "registry-officer.whk", None, False),
		("Data projector, Lecture Room 1", "PROJECTOR", 9_800, "2024-06-03", "facilities-manager.whk", "Lecture Room 1", True),
		("Toyota Hilux N 4417 W", "PICKUP", 520_000, "2023-03-15", "facilities-manager.whk", None, True),
		("Data projector, Main Hall", "PROJECTOR", 8_900, "2021-01-20", "facilities-manager.whk", "Main Hall", True),
	]
	for name, item, amount, bought, custodian, in_room, acknowledged in wanted:
		if frappe.db.exists("Asset", {"asset_name": name}):
			continue
		doc = frappe.get_doc(
			{
				"doctype": "Asset", "asset_name": name, "item_code": item, "company": COMPANY, "location": "Windhoek Campus",
				"educore_room": room.get(in_room) if in_room else None, "is_existing_asset": 1, "purchase_date": bought,
				"available_for_use_date": bought, "gross_purchase_amount": amount, "purchase_amount": amount, "net_purchase_amount": amount,
				"calculate_depreciation": 0, "custodian": _employee(custodian), "cost_center": "Windhoek Campus - EDU",
			}
		)
		doc.insert(ignore_permissions=True)
		doc.submit()
		if acknowledged:
			frappe.db.set_value("Asset", doc.name, "educore_acknowledged_on", add_days(nowdate(), -30))
	old = frappe.db.get_value("Asset", {"asset_name": "Data projector, Main Hall"})
	if old and not frappe.db.exists("Asset Disposal", {"asset": old}):
		_as("stores-officer.whk")
		frappe.get_doc(
			{"doctype": "Asset Disposal", "asset": old, "method": "Write-off", "reason": "The lamp housing is cracked; repairing it costs more than a new projector."}
		).insert(ignore_permissions=True)
		frappe.set_user("Administrator")
	assets.ensure_defaults()
