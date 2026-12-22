"""Campus facilities in the app (educore.facilities): the rooms and their closures (Facilities Manager and
Timetable Officer), and bookings of rooms, pool vehicles and equipment (every member of staff; the campus's
Facilities Manager approves, hands out and takes back, and books outside hire)."""

import json

import frappe
from frappe import _
from frappe.utils import add_days, cint, get_datetime, getdate, now_datetime, nowdate

from educore.academics import timetable
from educore.access import approvals
from educore.access.scope import campuses
from educore.facilities import bookings, rooms
from educore.staff import leave

ROOM_FIELDS = [
	"name", "room_name", "room_number", "seating_capacity", "campus", "educore_room_type", "educore_disabled", "educore_responsible",
	"educore_needs_approval", "educore_safety_rules", "educore_for_hire", "educore_hire_rate", *rooms.FACILITIES,
]


def _parse(values):
	return json.loads(values) if isinstance(values, str) else values


def _staff():
	if not leave.employee_of() and frappe.session.user != "Administrator":
		frappe.throw(_("Bookings are made by staff"), frappe.PermissionError)


def _can_keep() -> bool:
	return bool(set(frappe.get_roles()) & set(rooms.KEEP_ROLES))


# --- rooms ------------------------------------------------------------------------------------------------


def _room(r) -> dict:
	return {
		"name": r.name,
		"room_name": r.room_name,
		"room_number": r.room_number,
		"seats": cint(r.seating_capacity),
		"room_type": r.educore_room_type,
		"disabled": bool(r.educore_disabled),
		"facilities": rooms.facilities_of(r),
		**{f: (cint(r.get(f)) if f == "educore_computers" else bool(r.get(f))) for f in rooms.FACILITIES},
		"responsible": r.educore_responsible,
		"responsible_name": frappe.db.get_value("Employee", r.educore_responsible, "employee_name") if r.educore_responsible else None,
		"needs_approval": bool(r.educore_needs_approval),
		"safety_rules": r.educore_safety_rules,
		"for_hire": bool(r.educore_for_hire),
		"hire_rate": r.educore_hire_rate or 0,
		"closures": [
			{**c, "from_date": str(c.from_date), "to_date": str(c.to_date)} for c in rooms.closures(r.name, nowdate(), "2999-12-31")
		],
	}


@frappe.whitelist(methods=["GET"])
def room_list(campus: str | None = None) -> dict:
	if not frappe.has_permission("Room", "read") and not _can_keep():
		frappe.throw(_("Not permitted"), frappe.PermissionError)
	mine = sorted(campuses())
	campus = campus if campus in mine else (mine[0] if mine else None)
	return {
		"campuses": mine,
		"campus": campus,
		"rooms": [_room(r) for r in frappe.get_all("Room", filters={"campus": campus}, fields=ROOM_FIELDS, order_by="room_name asc")] if campus else [],
		"room_types": list(timetable.ROOM_TYPES),
		"can_edit": _can_keep(),
		"staff": frappe.get_all("Employee", filters={"status": "Active"}, fields=["name", "employee_name"], order_by="employee_name asc", limit=0) if _can_keep() else [],
	}


def _require_keep(campus: str):
	if not _can_keep():
		frappe.throw(_("Rooms are kept by the Facilities Manager and the Timetable Officer"), frappe.PermissionError)
	if campus not in campuses():
		frappe.throw(_("Not permitted on {0}").format(campus), frappe.PermissionError)


@frappe.whitelist(methods=["POST"])
def save_room(room: str | dict) -> dict:
	data = _parse(room)
	doc = frappe.get_doc("Room", data["name"]) if data.get("name") else frappe.new_doc("Room")
	campus = data.get("campus") or doc.get("campus")
	_require_keep(campus)
	name = (data.get("room_name") or "").strip()
	if not name:
		frappe.throw(_("Give the room a name"))
	if data.get("room_type") not in timetable.ROOM_TYPES:
		frappe.throw(_("Choose the type of room"))
	if cint(data.get("seats")) < 1:
		frappe.throw(_("Enter the number of seats"))
	if frappe.db.exists("Room", {"room_name": name, "campus": campus, "name": ("!=", doc.name or "")}):
		frappe.throw(_("{0} has a room called {1} already").format(campus, name))
	if data.get("responsible") and not frappe.db.exists("Employee", data["responsible"]):
		frappe.throw(_("The responsible person is a member of staff"))
	if data.get("for_hire") and float(data.get("hire_rate") or 0) <= 0:
		frappe.throw(_("Give the hourly rate for outside hire"))
	doc.update(
		{
			"room_name": name,
			"room_number": (data.get("room_number") or "").strip() or None,
			"seating_capacity": str(cint(data.get("seats"))),
			"campus": campus,
			"educore_room_type": data["room_type"],
			"educore_disabled": 1 if data.get("disabled") else 0,
			"educore_responsible": data.get("responsible") or None,
			"educore_needs_approval": 1 if data.get("needs_approval") else 0,
			"educore_safety_rules": (data.get("safety_rules") or "").strip() or None,
			"educore_for_hire": 1 if data.get("for_hire") else 0,
			"educore_hire_rate": float(data.get("hire_rate") or 0) if data.get("for_hire") else 0,
			**{f: (cint(data.get(f)) if f == "educore_computers" else (1 if data.get(f) else 0)) for f in rooms.FACILITIES},
		}
	)
	doc.save(ignore_permissions=True)
	return room_list(campus)


@frappe.whitelist(methods=["POST"])
def close_room(room: str, from_date: str, to_date: str, reason: str) -> dict:
	campus = frappe.db.get_value("Room", room, "campus")
	_require_keep(campus)
	if getdate(to_date) < getdate():
		frappe.throw(_("The closure has already ended"))
	if not (reason or "").strip():
		frappe.throw(_("Say why it is closed"))
	frappe.get_doc({"doctype": "Room Closure", "room": room, "from_date": from_date, "to_date": to_date, "reason": reason.strip()}).insert(ignore_permissions=True)
	out = room_list(campus)
	# bookings in the room are cancelled and their bookers told; classes and papers are listed for the timetable
	# and examinations officers to move
	out["affected"] = rooms.close_affecting(room, from_date, to_date, reason.strip())
	return out


@frappe.whitelist(methods=["POST"])
def reopen_room(closure: str) -> dict:
	"""A closure ends today (one not yet begun is taken back)"""
	doc = frappe.get_doc("Room Closure", closure)
	campus = frappe.db.get_value("Room", doc.room, "campus")
	_require_keep(campus)
	if getdate(doc.from_date) > getdate():
		frappe.delete_doc("Room Closure", doc.name, ignore_permissions=True)
	else:
		doc.to_date = add_days(nowdate(), -1) if getdate(doc.from_date) < getdate() else nowdate()
		doc.save(ignore_permissions=True)
	return room_list(campus)


# --- bookings ---------------------------------------------------------------------------------------------

BOOKING_FIELDS = [
	"name", "kind", "room", "asset", "resource_name", "campus", "title", "starts_on", "ends_on", "attendees", "status", "booked_by",
	"booker_name", "decision_note", "outside", "organisation", "contact_name", "contact_phone", "fee", "sales_invoice", "destination",
	"driver_name", "odometer_out", "odometer_in", "distance", "returned_condition", "return_note",
]


def _booking(b, user: str) -> dict:
	now = now_datetime()
	return {
		**b,
		"starts_on": str(b.starts_on),
		"ends_on": str(b.ends_on),
		"overdue": b.status == bookings.OUT and get_datetime(b.ends_on) < now,
		"can_decide": bookings.can_decide(b, user),
		"can_cancel": b.status in (bookings.WAITING, bookings.CONFIRMED)
		and get_datetime(b.ends_on) > now
		and ((b.booked_by == user and get_datetime(b.starts_on) > now) or bookings.manages(b.campus, user)),
		"can_hand_out": b.kind != bookings.ROOM and b.status == bookings.CONFIRMED and bookings.manages(b.campus, user),
		"can_take_back": b.status == bookings.OUT and bookings.manages(b.campus, user),
	}


def _managed(user: str) -> list[str]:
	if not ({"Facilities Manager"} & set(frappe.get_roles(user))):
		return []
	return sorted(bookings.campuses_of(user))


@frappe.whitelist(methods=["GET"])
def booking_overview() -> dict:
	_staff()
	user = frappe.session.user
	recent = add_days(now_datetime(), -30)
	mine = frappe.get_all("Facility Booking", filters={"booked_by": user, "ends_on": (">=", recent)}, fields=BOOKING_FIELDS, order_by="starts_on desc", limit=100)
	decides = approvals.can(bookings.APPROVAL, user)
	# only the approver's own campuses are read (not the first 200 of every campus, then filtered)
	own = None if user == "Administrator" else bookings.campuses_of(user)
	waiting = (
		frappe.get_all(
			"Facility Booking",
			filters={"status": bookings.WAITING, "booked_by": ("!=", user), **({"campus": ("in", sorted(own))} if own else {})},
			fields=BOOKING_FIELDS,
			order_by="starts_on asc",
			limit=200,
		)
		if decides
		else []
	)
	managed = _managed(user)
	campus_rows = (
		frappe.get_all(
			"Facility Booking",
			filters={"campus": ("in", managed), "status": ("in", (bookings.WAITING, bookings.CONFIRMED, bookings.OUT)), "starts_on": ("<=", add_days(now_datetime(), 14)), "ends_on": (">=", add_days(now_datetime(), -1))},
			fields=BOOKING_FIELDS,
			order_by="starts_on asc",
			limit=300,
		)
		+ frappe.get_all("Facility Booking", filters={"campus": ("in", managed), "status": bookings.OUT, "ends_on": ("<", add_days(now_datetime(), -1))}, fields=BOOKING_FIELDS, limit=100)
		if managed
		else []
	)
	employee = leave.employee_of()
	branch = frappe.db.get_value("Employee", employee, "branch") if employee else None
	return {
		"mine": [_booking(b, user) for b in mine],
		"to_decide": [_booking(b, user) for b in waiting if bookings.can_decide(b, user)],
		"decides": decides,
		"campus": [_booking(b, user) for b in campus_rows],
		"manages": managed,
		"campuses": frappe.get_all("Campus", filters={"disabled": 0}, pluck="name", order_by="campus_name asc"),
		"my_campus": frappe.db.get_value("Campus", {"branch": branch}) if branch else None,
		"facilities": [{"value": f, "label": label} for f, label in rooms.FACILITIES.items()],
		"staff": frappe.get_all("Employee", filters={"status": "Active"}, fields=["name", "employee_name"], order_by="employee_name asc", limit=0),
		"hire_rooms": [
			{"name": r.name, "room_name": r.room_name, "campus": r.campus, "rate": r.educore_hire_rate}
			for r in frappe.get_all("Room", filters={"educore_for_hire": 1, "educore_disabled": 0, "campus": ("in", managed or [""])}, fields=["name", "room_name", "campus", "educore_hire_rate"])
		],
	}


@frappe.whitelist(methods=["GET"])
def free(kind: str, campus: str, starts_on: str, ends_on: str, seats: int | str = 0, needs: str | list | None = None) -> list[dict]:
	_staff()
	if get_datetime(ends_on) <= get_datetime(starts_on):
		frappe.throw(_("The booking ends before it starts"))
	if kind == bookings.ROOM:
		return rooms.free_rooms(campus, starts_on, ends_on, cint(seats), _parse(needs) if needs else [])
	return bookings.free_assets(kind, campus, starts_on, ends_on)


@frappe.whitelist(methods=["POST"])
def book(values: str | dict) -> dict:
	_staff()
	bookings.book(_parse(values))
	return booking_overview()


@frappe.whitelist(methods=["POST"])
def decide_booking(name: str, approve: int | str, note: str | None = None) -> dict:
	bookings.decide(name, bool(int(approve)), note)
	return booking_overview()


@frappe.whitelist(methods=["POST"])
def cancel_booking(name: str, note: str | None = None) -> dict:
	bookings.cancel(name, note)
	return booking_overview()


@frappe.whitelist(methods=["POST"])
def hand_out(name: str, odometer: int | str | None = None) -> dict:
	bookings.hand_out(name, cint(odometer) if odometer else None)
	return booking_overview()


@frappe.whitelist(methods=["POST"])
def take_back(name: str, condition: str, odometer: int | str | None = None, note: str | None = None) -> dict:
	bookings.take_back(name, cint(odometer) if odometer else None, condition, note)
	return booking_overview()


@frappe.whitelist(methods=["POST"])
def outside_hire(values: str | dict) -> dict:
	bookings.outside_hire(_parse(values))
	return booking_overview()


@frappe.whitelist(methods=["GET"])
def pool(campus: str) -> dict:
	"""The campus's assets, and which staff may book (Facilities Manager)"""
	if not bookings.manages(campus):
		frappe.throw(_("The campus's Facilities Manager chooses what staff book"), frappe.PermissionError)
	locations = frappe.get_all("Location", filters={"educore_campus": campus}, pluck="name") or [""]
	return {
		"assets": frappe.get_all(
			"Asset",
			filters={"docstatus": 1, "location": ("in", locations), "status": ("not in", ("Sold", "Scrapped", "Capitalized"))},
			fields=["name", "asset_name", "asset_category", "educore_pool_vehicle as vehicle", "educore_lendable as lendable"],
			order_by="asset_name asc",
		)
	}


@frappe.whitelist(methods=["POST"])
def set_bookable(asset: str, vehicle: int | str | None = None, lendable: int | str | None = None) -> dict:
	bookings.set_bookable(asset, None if vehicle is None else bool(int(vehicle)), None if lendable is None else bool(int(lendable)))
	campus = frappe.db.get_value("Location", frappe.db.get_value("Asset", asset, "location"), "educore_campus")
	return pool(campus)

