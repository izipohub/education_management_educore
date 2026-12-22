"""Bookings of rooms, pool vehicles and portable equipment.

- Any member of staff books a free room (educore.facilities.rooms: not in the timetable, an examination, another
  booking or a closure then). It is confirmed at once, unless the room's bookings need approval (a hall, a
  laboratory): then it waits for the campus's Facilities Manager (the "Facility bookings" approval;
  educore.access.approvals), never the booker. A room with safety rules is booked only by someone who confirms
  they have read them. Student societies book through a member of staff.
- Pool vehicles (assets the Facilities Manager marks so) are booked with the destination and driver, and always
  wait for approval. The Facilities Manager hands the vehicle out with the odometer reading and takes it back
  with the reading on return; the trip's kilometres are recorded.
- Portable equipment (assets marked as lent out: projectors, laptops, cameras) is confirmed at once when free,
  handed out, and checked on return (good, damaged or parts missing).
- Outside hire: the Facilities Manager books a hall hired out for an organisation at the room's hourly rate; a
  draft invoice goes to Finance, who submits it and collects the fee.
- The room's responsible person is told of its bookings. A booking is cancelled by its booker, or by the
  Facilities Manager, before it starts.
"""

import math

import frappe
from frappe import _
from frappe.utils import cint, flt, get_datetime, get_fullname, now_datetime

from educore.access import approvals
from educore.facilities import rooms
from educore.finance import taxes

APPROVAL = "facility_booking"
ROOM, VEHICLE, EQUIPMENT = "Room", "Vehicle", "Equipment"
WAITING, CONFIRMED, REJECTED, CANCELLED, OUT, RETURNED = "Waiting", "Confirmed", "Not approved", "Cancelled", "Out", "Returned"
MANAGER = "Facilities Manager"
HIRE_ITEM = "Facility Hire"


# --- who ------------------------------------------------------------------------------------------------


def campuses_of(user: str) -> set[str]:
	"""The campuses a member of staff works across (User Permissions on Campus; none: all)"""
	limited = set(frappe.get_all("User Permission", filters={"user": user, "allow": "Campus"}, pluck="for_value"))
	return limited or set(frappe.get_all("Campus", pluck="name"))


def managers(campus: str) -> list[str]:
	"""The Facilities Managers of a campus"""
	users = frappe.get_all("Has Role", filters={"role": MANAGER, "parenttype": "User"}, pluck="parent", distinct=True)
	return [u for u in users if frappe.db.get_value("User", u, "enabled") and campus in campuses_of(u)]


def manages(campus: str, user: str | None = None) -> bool:
	user = user or frappe.session.user
	if user == "Administrator":
		return True
	return MANAGER in frappe.get_roles(user) and campus in campuses_of(user)


def can_decide(doc, user: str | None = None) -> bool:
	user = user or frappe.session.user
	return doc.status == WAITING and doc.booked_by != user and approvals.can(APPROVAL, user) and campus_ok(doc.campus, user)


def campus_ok(campus: str, user: str) -> bool:
	return user == "Administrator" or campus in campuses_of(user)


# --- what can be booked -----------------------------------------------------------------------------------


def _times(start, end):
	start, end = get_datetime(start), get_datetime(end)
	if end <= start:
		frappe.throw(_("The booking ends before it starts"))
	if end < now_datetime():
		frappe.throw(_("The booking is in the past"))
	return start, end


def bookable_assets(kind: str, campus: str) -> list:
	field = "educore_pool_vehicle" if kind == VEHICLE else "educore_lendable"
	locations = frappe.get_all("Location", filters={"educore_campus": campus}, pluck="name") or [""]
	return frappe.get_all(
		"Asset",
		filters={field: 1, "docstatus": 1, "location": ("in", locations), "status": ("not in", ("Sold", "Scrapped", "Capitalized"))},
		fields=["name", "asset_name", "asset_category"],
		order_by="asset_name asc",
	)


def _credit_hire(doc) -> None:
	from educore.finance import student_fees

	invoice = frappe.get_doc("Sales Invoice", doc.sales_invoice)
	owing = flt(invoice.outstanding_amount)
	if owing <= 0 or not invoice.items:
		return
	# each line's share of what is owed, before tax (the credit note copies the invoice's tax)
	shares = [(item, flt(owing * flt(item.amount) / flt(invoice.grand_total), 2)) for item in invoice.items if flt(invoice.grand_total)]
	user = frappe.session.user
	frappe.set_user("Administrator")
	try:
		student_fees.credit_note(invoice, shares, _("Booking {0} cancelled").format(doc.name))
	finally:
		frappe.set_user(user)


def free_assets(kind: str, campus: str, start, end) -> list[dict]:
	start, end = _times(start, end)
	return [
		{"name": a.name, "asset_name": a.asset_name, "category": a.asset_category}
		for a in bookable_assets(kind, campus)
		if not rooms.booked("asset", a.name, start, end) and not _out_of_order(a.name)
	]


def _out_of_order(asset: str) -> bool:
	return bool(
		frappe.db.exists("Maintenance Request", {"asset": asset, "status": ("in", ("Reported", "Assigned")), "priority": ("in", ("Urgent", "High"))})
	)


# --- booking ----------------------------------------------------------------------------------------------


def _new(kind: str, campus: str, title: str, start, end, user: str) -> "frappe.Document":
	title = (title or "").strip()
	if not title:
		frappe.throw(_("Say what it is for"))
	doc = frappe.new_doc("Facility Booking")
	doc.update({"kind": kind, "campus": campus, "title": title, "starts_on": start, "ends_on": end, "booked_by": user, "booker_name": get_fullname(user)})
	return doc


def book(values: dict, user: str | None = None):
	"""A member of staff's booking of a room, a pool vehicle or equipment"""
	user = user or frappe.session.user
	kind = values.get("kind")
	start, end = _times(values.get("starts_on"), values.get("ends_on"))
	if kind == ROOM:
		room = frappe.get_doc("Room", values.get("room"))
		# the room's row stays locked until this booking is saved: two people booking the same hour at once cannot
		# both be confirmed
		frappe.db.sql("select name from `tabRoom` where name = %s for update", room.name)
		if room.get("educore_disabled"):
			frappe.throw(_("{0} is not in use").format(room.room_name))
		problems = rooms.clashes(room.name, start, end)
		if problems:
			frappe.throw(_("{0} is not free: {1}").format(room.room_name, "; ".join(problems[:3])))
		if room.get("educore_safety_rules") and not cint(values.get("safety_confirmed")):
			frappe.throw(_("Confirm you have read {0}'s safety rules").format(room.room_name))
		if cint(values.get("attendees")) > cint(room.seating_capacity):
			frappe.throw(_("{0} seats {1}").format(room.room_name, cint(room.seating_capacity)))
		doc = _new(ROOM, room.campus, values.get("title"), start, end, user)
		doc.update(
			{
				"room": room.name, "resource_name": room.room_name, "attendees": cint(values.get("attendees")) or None,
				"safety_confirmed": 1 if room.get("educore_safety_rules") else 0,
				"status": WAITING if room.get("educore_needs_approval") else CONFIRMED,
			}
		)
	elif kind in (VEHICLE, EQUIPMENT):
		asset = frappe.get_doc("Asset", values.get("asset"))
		frappe.db.sql("select name from `tabAsset` where name = %s for update", asset.name)
		campus = frappe.db.get_value("Location", asset.location, "educore_campus")
		if not asset.get("educore_pool_vehicle" if kind == VEHICLE else "educore_lendable"):
			frappe.throw(_("{0} is not booked by staff").format(asset.asset_name))
		# the same rules as the list of what is free: not scrapped or sold, and no urgent fault open
		if asset.docstatus != 1 or asset.status in ("Scrapped", "Sold", "Draft", "Cancelled"):
			frappe.throw(_("{0} is not in use").format(asset.asset_name))
		if _out_of_order(asset.name):
			frappe.throw(_("{0} has an urgent fault reported and cannot be booked until it is fixed").format(asset.asset_name))
		if rooms.booked("asset", asset.name, start, end):
			frappe.throw(_("{0} is booked then").format(asset.asset_name))
		doc = _new(kind, campus, values.get("title"), start, end, user)
		doc.update({"asset": asset.name, "resource_name": asset.asset_name, "status": WAITING if kind == VEHICLE else CONFIRMED})
		if kind == VEHICLE:
			destination = (values.get("destination") or "").strip()
			driver = values.get("driver")
			if not destination or not driver:
				frappe.throw(_("Give the destination and the driver"))
			if not frappe.db.exists("Employee", {"name": driver, "status": "Active"}):
				frappe.throw(_("The driver is a member of staff"))
			doc.update({"destination": destination, "driver": driver, "driver_name": frappe.db.get_value("Employee", driver, "employee_name"), "attendees": cint(values.get("attendees")) or None})
	else:
		frappe.throw(_("Book a room, a vehicle or equipment"))
	doc.flags.ignore_permissions = True
	doc.insert()
	from educore.facilities import notify

	notify.booked(doc)
	return doc


def outside_hire(values: dict):
	"""The Facilities Manager's booking of a hall for an outside organisation, invoiced by Finance"""
	room = frappe.get_doc("Room", values.get("room"))
	if not manages(room.campus):
		frappe.throw(_("Outside hire is booked by the campus's Facilities Manager"), frappe.PermissionError)
	if not room.get("educore_for_hire"):
		frappe.throw(_("{0} is not hired out").format(room.room_name))
	start, end = _times(values.get("starts_on"), values.get("ends_on"))
	problems = rooms.clashes(room.name, start, end)
	if problems:
		frappe.throw(_("{0} is not free: {1}").format(room.room_name, "; ".join(problems[:3])))
	organisation = (values.get("organisation") or "").strip()
	if not organisation or not (values.get("contact_name") or "").strip():
		frappe.throw(_("Give the organisation and its contact"))
	hours = math.ceil((end - start).total_seconds() / 1800) / 2  # to the half hour
	doc = _new(ROOM, room.campus, values.get("title"), start, end, frappe.session.user)
	doc.update(
		{
			"room": room.name, "resource_name": room.room_name, "attendees": cint(values.get("attendees")) or None, "status": CONFIRMED,
			"outside": 1, "organisation": organisation, "contact_name": values.get("contact_name").strip(),
			"contact_email": (values.get("contact_email") or "").strip() or None, "contact_phone": (values.get("contact_phone") or "").strip() or None,
			"fee": flt(room.get("educore_hire_rate")) * hours, "decided_by": frappe.session.user, "decided_on": now_datetime(),
		}
	)
	doc.flags.ignore_permissions = True
	doc.insert()
	if doc.fee:
		doc.db_set("sales_invoice", _invoice(doc, hours))
	from educore.facilities import notify

	notify.booked(doc)
	return doc


def _invoice(doc, hours: float) -> str:
	"""A draft invoice for Finance"""
	company, cost_center = frappe.db.get_value("Campus", doc.campus, ["company", "cost_center"])
	customer = frappe.db.get_value("Customer", {"customer_name": doc.organisation})
	if not customer:
		customer = (
			frappe.get_doc({"doctype": "Customer", "customer_name": doc.organisation, "customer_type": "Company", "email_id": doc.contact_email, "mobile_no": doc.contact_phone})
			.insert(ignore_permissions=True)
			.name
		)
	from educore.facilities.maintenance import hire_item

	item = frappe.db.get_single_value("Facilities Settings", "hire_item") or hire_item()
	if not item:
		frappe.throw(_("Finance has not set up the accounts yet: outside hire cannot be invoiced"))
	invoice = frappe.get_doc(
		{
			"doctype": "Sales Invoice",
			"customer": customer,
			"company": company,
			"cost_center": cost_center,
			"posting_date": frappe.utils.nowdate(),
			"due_date": max(get_datetime(doc.starts_on).date(), frappe.utils.getdate()),
			"remarks": _("Hire of {0}, {1} ({2}): {3}").format(doc.resource_name, frappe.format(doc.starts_on, "Datetime")[:-3], doc.name, doc.title),
			"items": [
				{
					"item_code": item, "qty": hours, "rate": flt(doc.fee) / hours if hours else doc.fee, "cost_center": cost_center,
					"description": _("Hire of {0}: {1}").format(doc.resource_name, doc.title),
				}
			],
		}
	)
	# ERPNext looks the item up with the user's own read permission, which Facilities Managers don't have
	user = frappe.session.user
	frappe.set_user("Administrator")
	try:
		taxes.apply(invoice)
		invoice.insert(ignore_permissions=True)
	finally:
		frappe.set_user(user)
	return invoice.name


# --- deciding, cancelling, handing out --------------------------------------------------------------------


def decide(name: str, approve: bool, note: str | None = None):
	doc = frappe.get_doc("Facility Booking", name)
	if not can_decide(doc):
		frappe.throw(_("This booking is not yours to decide"), frappe.PermissionError)
	note = (note or "").strip() or None
	if not approve and not note:
		frappe.throw(_("Say why: the booker reads it"))
	if approve:
		taken = (CONFIRMED, OUT)
		others = (
			rooms.clashes(doc.room, doc.starts_on, doc.ends_on, exclude=doc.name, statuses=taken)
			if doc.kind == ROOM
			else rooms.booked("asset", doc.asset, doc.starts_on, doc.ends_on, exclude=doc.name, statuses=taken)
		)
		if others:
			frappe.throw(_("It is no longer free: {0}").format("; ".join(others[:3])))
	doc.status = CONFIRMED if approve else REJECTED
	doc.decided_by, doc.decided_on, doc.decision_note = frappe.session.user, now_datetime(), note
	doc.flags.ignore_permissions = True
	doc.save()
	from educore.facilities import notify

	notify.decided(doc)
	return doc


def cancel(name: str, note: str | None = None):
	doc = frappe.get_doc("Facility Booking", name)
	user = frappe.session.user
	if doc.booked_by != user and not manages(doc.campus, user):
		frappe.throw(_("Only the booker or the Facilities Manager cancels a booking"), frappe.PermissionError)
	if doc.status not in (WAITING, CONFIRMED):
		frappe.throw(_("This booking is {0}").format(_(doc.status).lower()))
	started = get_datetime(doc.starts_on) <= now_datetime()
	if get_datetime(doc.ends_on) <= now_datetime() or (started and not manages(doc.campus, user)):
		frappe.throw(_("The booking has begun"))
	doc.status = CANCELLED
	if doc.booked_by != user:
		doc.decision_note = (note or "").strip() or None
	doc.flags.ignore_permissions = True
	doc.save()
	if doc.sales_invoice and frappe.db.get_value("Sales Invoice", doc.sales_invoice, "docstatus") == 0:
		invoice = doc.sales_invoice
		doc.db_set("sales_invoice", None)
		frappe.delete_doc("Sales Invoice", invoice, ignore_permissions=True)
	elif doc.sales_invoice and frappe.db.get_value("Sales Invoice", doc.sales_invoice, "docstatus") == 1:
		# outside hire already invoiced: a credit note for what is still owed, so nothing stays owing for a cancelled hire
		_credit_hire(doc)
	if doc.booked_by != user:
		from educore.facilities import notify

		notify.decided(doc)
	return doc


def hand_out(name: str, odometer: int | None = None):
	doc = frappe.get_doc("Facility Booking", name)
	if not manages(doc.campus):
		frappe.throw(_("Vehicles and equipment are handed out by the Facilities Manager"), frappe.PermissionError)
	if doc.kind == ROOM or doc.status != CONFIRMED:
		frappe.throw(_("Only a confirmed vehicle or equipment booking is handed out"))
	if doc.kind == VEHICLE and cint(odometer) <= 0:
		frappe.throw(_("Record the odometer reading"))
	doc.status, doc.handed_out_by, doc.handed_out_on = OUT, frappe.session.user, now_datetime()
	if doc.kind == VEHICLE:
		doc.odometer_out = cint(odometer)
	doc.flags.ignore_permissions = True
	doc.save()
	return doc


def take_back(name: str, odometer: int | None = None, condition: str | None = None, note: str | None = None):
	doc = frappe.get_doc("Facility Booking", name)
	if not manages(doc.campus):
		frappe.throw(_("Vehicles and equipment are taken back by the Facilities Manager"), frappe.PermissionError)
	if doc.status != OUT:
		frappe.throw(_("It was not handed out"))
	if condition not in ("Good", "Damaged", "Parts missing"):
		frappe.throw(_("Record its condition"))
	note = (note or "").strip() or None
	if condition != "Good" and not note:
		frappe.throw(_("Say what is wrong"))
	if doc.kind == VEHICLE:
		if cint(odometer) < cint(doc.odometer_out):
			frappe.throw(_("The reading is below the {0} km it went out with").format(doc.odometer_out))
		doc.odometer_in, doc.distance = cint(odometer), cint(odometer) - cint(doc.odometer_out)
	doc.status, doc.returned_on, doc.returned_condition, doc.return_note = RETURNED, now_datetime(), condition, note
	doc.flags.ignore_permissions = True
	doc.save()
	if condition != "Good" and doc.asset:
		from educore.facilities import maintenance

		maintenance.report(
			{"campus": doc.campus, "asset": doc.asset, "title": _("{0} returned {1}").format(doc.resource_name, _(condition).lower()), "description": note},
			priority="High",
		)
	return doc


def overdue(campus_list) -> list:
	return frappe.get_all(
		"Facility Booking",
		filters={"status": OUT, "ends_on": ("<", now_datetime()), "campus": ("in", list(campus_list) or [""])},
		fields=["name", "resource_name", "booker_name", "ends_on"],
	)


def set_bookable(asset: str, vehicle: bool | None = None, lendable: bool | None = None):
	location = frappe.db.get_value("Asset", asset, "location")
	campus = frappe.db.get_value("Location", location, "educore_campus")
	if not manages(campus):
		frappe.throw(_("The campus's Facilities Manager chooses what staff book"), frappe.PermissionError)
	values = {}
	if vehicle is not None:
		values["educore_pool_vehicle"] = 1 if vehicle else 0
	if lendable is not None:
		values["educore_lendable"] = 1 if lendable else 0
	frappe.db.set_value("Asset", asset, values, update_modified=False)
