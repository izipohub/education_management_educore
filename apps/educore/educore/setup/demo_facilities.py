"""Demo campus facilities (development only): the Windhoek rooms' facilities and who looks after them, the hall
hired out, a pool vehicle and lent-out equipment, bookings at each step, and faults reported.

    bench --site educore.localhost execute educore.setup.demo_facilities.create

Run after the procurement demo (educore.setup.demo_procurement); adds what is missing.
"""

import frappe
from frappe.utils import add_days, getdate, nowdate

D = "@educore.localhost"
SAFETY = (
	"Closed shoes and a laboratory coat at all times. No food or drink. Know where the eyewash station, the fire "
	"blanket and the extinguisher are. Report every spill and breakage to the laboratory technician at once."
)
#: room: facilities and booking settings
ROOMS = {
	"Main Hall": {"educore_projector": 1, "educore_air_conditioning": 1, "educore_accessible": 1, "educore_needs_approval": 1, "educore_for_hire": 1, "educore_hire_rate": 450},
	"Science Laboratory": {"educore_whiteboard": 1, "educore_needs_approval": 1, "educore_safety_rules": SAFETY, "educore_accessible": 1},
	"Computer Laboratory 1": {"educore_projector": 1, "educore_computers": 40, "educore_air_conditioning": 1, "educore_whiteboard": 1},
	"Lecture Room 1": {"educore_projector": 1, "educore_whiteboard": 1, "educore_accessible": 1},
	"Lecture Room 2": {"educore_whiteboard": 1},
}


def _employee(login: str) -> str | None:
	return frappe.db.get_value("Employee", {"user_id": login + D})


def _as(login: str):
	frappe.set_user(login + D)


def _next_weekday(offset_days: int):
	day = getdate(add_days(nowdate(), offset_days))
	while day.weekday() >= 5:
		day = add_days(day, 1)
	return day


def create() -> str:
	from educore.facilities import bookings, maintenance

	frappe.set_user("Administrator")
	manager = _employee("facilities-manager.whk")
	for name, values in ROOMS.items():
		room = frappe.db.get_value("Room", {"room_name": name, "campus": "Windhoek Campus"})
		if room and not frappe.db.get_value("Room", room, "educore_responsible"):
			frappe.db.set_value("Room", room, {**values, "educore_responsible": manager})
	hilux = frappe.db.get_value("Asset", {"asset_name": "Toyota Hilux N 4417 W"})
	if hilux:
		frappe.db.set_value("Asset", hilux, "educore_pool_vehicle", 1)
	if not frappe.db.exists("Asset", {"asset_name": "Portable projector kit"}):
		doc = frappe.get_doc(
			{
				"doctype": "Asset", "asset_name": "Portable projector kit", "item_code": "PROJECTOR", "company": "EduCore Demo University",
				"location": "Windhoek Campus", "is_existing_asset": 1, "purchase_date": "2025-08-01", "available_for_use_date": "2025-08-01",
				"gross_purchase_amount": 7_400, "purchase_amount": 7_400, "net_purchase_amount": 7_400, "custodian": manager,
				"cost_center": "Windhoek Campus - EDU",
			}
		).insert(ignore_permissions=True)
		doc.submit()
		frappe.db.set_value("Asset", doc.name, {"educore_lendable": 1, "educore_acknowledged_on": frappe.utils.now_datetime()})

	room = {r.room_name: r.name for r in frappe.get_all("Room", filters={"campus": "Windhoek Campus"}, fields=["name", "room_name"])}
	soon = _next_weekday(1)
	if not frappe.db.exists("Facility Booking", {"title": "Registry staff meeting"}):
		_as("registry-officer.whk")
		# early evening, after classes
		bookings.book({"kind": "Room", "room": room["Lecture Room 2"], "title": "Registry staff meeting", "starts_on": f"{soon} 17:30:00", "ends_on": f"{soon} 18:30:00", "attendees": 8})
	later = _next_weekday(10)
	if not frappe.db.exists("Facility Booking", {"title": "Graduation rehearsal"}):
		_as("registrar")
		bookings.book({"kind": "Room", "room": room["Main Hall"], "title": "Graduation rehearsal", "starts_on": f"{later} 18:00:00", "ends_on": f"{later} 20:00:00", "attendees": 120})
	if hilux and not frappe.db.exists("Facility Booking", {"asset": hilux}):
		_as("registrar")
		bookings.book(
			{
				"kind": "Vehicle", "asset": hilux, "title": "School visits for student recruitment", "starts_on": f"{_next_weekday(3)} 07:00:00",
				"ends_on": f"{_next_weekday(3)} 18:00:00", "destination": "Rehoboth and Mariental", "driver": _employee("admissions-officer.whk"), "attendees": 3,
			}
		)
	saturday = getdate(add_days(nowdate(), (5 - getdate().weekday()) % 7 or 7))
	if not frappe.db.exists("Facility Booking", {"organisation": "Windhoek Community Choir"}):
		_as("facilities-manager.whk")
		bookings.outside_hire(
			{
				"room": room["Main Hall"], "title": "End-of-year concert", "starts_on": f"{saturday} 14:00:00", "ends_on": f"{saturday} 18:00:00",
				"organisation": "Windhoek Community Choir", "contact_name": "Ndapewa Shikongo", "contact_phone": "+264 81 555 0142", "attendees": 300,
			}
		)
	frappe.set_user("Administrator")

	if not frappe.db.exists("Supplier", "Coastal Air Conditioning"):
		frappe.get_doc({"doctype": "Supplier", "supplier_name": "Coastal Air Conditioning", "supplier_group": "Services", "country": "Namibia"}).insert(ignore_permissions=True)
	if not frappe.db.exists("Maintenance Request", {"title": "Broken window"}):
		_as("student1.whk")
		maintenance.report({"campus": "Windhoek Campus", "room": room["Lecture Room 1"], "title": "Broken window", "description": "The second window from the door is cracked and does not close."})
	if not frappe.db.exists("Maintenance Request", {"title": "Air conditioning not cooling"}):
		_as("registry-officer.whk")
		doc = maintenance.report({"campus": "Windhoek Campus", "room": room["Computer Laboratory 1"], "title": "Air conditioning not cooling", "description": "It runs but blows warm air; the room is over 30 °C by noon."})
		_as("facilities-manager.whk")
		maintenance.assign(doc.name, "High", contractor="Coastal Air Conditioning")
	frappe.set_user("Administrator")
	frappe.db.commit()
	return "facilities demo ready"
