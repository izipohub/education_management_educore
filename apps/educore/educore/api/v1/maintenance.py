"""Maintenance requests in the app (educore.facilities.maintenance): anyone's own reports; the campus's requests
for its Facilities Manager; the jobs assigned to a technician; the response times."""

import json

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, now_datetime

from educore.facilities import bookings, maintenance

FIELDS = [
	"name", "title", "campus", "room", "asset", "status", "priority", "due_by", "description", "photo", "reported_by", "reporter_name",
	"reporter_kind", "technician", "technician_user", "contractor", "assigned_on", "done_on", "done_note", "reopened", "reopen_note", "creation",
	"hold_reason", "held_since", "escalated",
]


def _signed_in():
	if frappe.session.user == "Guest":
		frappe.throw(_("Sign in"), frappe.PermissionError)


def _row(r, user: str) -> dict:
	doc = frappe._dict(r)
	return {
		**r,
		"due_by": str(r.due_by) if r.due_by else None,
		"assigned_on": str(r.assigned_on) if r.assigned_on else None,
		"done_on": str(r.done_on) if r.done_on else None,
		"held_since": str(r.held_since) if r.get("held_since") else None,
		"creation": str(r.creation),
		"photo": bool(r.photo),
		"room_name": frappe.db.get_value("Room", r.room, "room_name") if r.room else None,
		"asset_name": frappe.db.get_value("Asset", r.asset, "asset_name") if r.asset else None,
		"technician_name": frappe.db.get_value("Employee", r.technician, "employee_name") if r.technician else None,
		"overdue": maintenance.overdue(doc),
		"can_assign": r.status in maintenance.OPEN and maintenance.is_manager(doc, user),
		"can_done": r.status == maintenance.ASSIGNED and (r.technician_user == user or maintenance.is_manager(doc, user)),
		"can_reopen": maintenance.can_reopen(doc, user),
		"can_hold": r.status == maintenance.ASSIGNED and maintenance.can_hold(doc, user),
		"can_resume": r.status == maintenance.ON_HOLD and maintenance.can_hold(doc, user),
		"can_withdraw": r.status == maintenance.REPORTED and r.reported_by == user,
	}


def _managed(user: str) -> list[str]:
	if not ({"Facilities Manager"} & set(frappe.get_roles(user))):
		return []
	return sorted(bookings.campuses_of(user))


@frappe.whitelist(methods=["GET"])
def overview() -> dict:
	_signed_in()
	user = frappe.session.user
	mine = frappe.get_all("Maintenance Request", filters={"reported_by": user}, fields=FIELDS, order_by="creation desc", limit=50)
	managed = _managed(user)
	campus = (
		frappe.get_all("Maintenance Request", filters={"campus": ("in", managed), "status": ("in", (*maintenance.OPEN, maintenance.ON_HOLD))}, fields=FIELDS, order_by="due_by asc", limit=300)
		+ frappe.get_all(
			"Maintenance Request", filters={"campus": ("in", managed), "status": maintenance.DONE, "done_on": (">=", add_days(now_datetime(), -14))}, fields=FIELDS, order_by="done_on desc", limit=100
		)
		if managed
		else []
	)
	assigned = frappe.get_all(
		"Maintenance Request", filters={"technician_user": user, "status": ("in", (maintenance.ASSIGNED, maintenance.ON_HOLD))}, fields=FIELDS, order_by="due_by asc", limit=100
	)
	settings = frappe.get_cached_doc(maintenance.SETTINGS)
	return {
		"mine": [_row(r, user) for r in mine],
		"campus": sorted((_row(r, user) for r in campus), key=lambda r: (r["status"] == maintenance.DONE, r["due_by"] or "")),
		"assigned": [_row(r, user) for r in assigned],
		"manages": managed,
		"campuses": frappe.get_all("Campus", filters={"disabled": 0}, pluck="name", order_by="campus_name asc"),
		"priorities": [{"value": p, "hours": maintenance.hours_for(p)} for p in maintenance.PRIORITIES],
		"reopen_days": cint(settings.reopen_days) or 7,
		"clock": {
			"fault_clock": maintenance._setting("fault_clock"),
			"work_day_starts": str(maintenance._setting("work_day_starts"))[:5],
			"work_day_ends": str(maintenance._setting("work_day_ends"))[:5],
			"escalate_after": flt(maintenance._setting("escalate_after")),
		},
		"technicians": frappe.get_all("Employee", filters={"status": "Active", "user_id": ("is", "set")}, fields=["name", "employee_name"], order_by="employee_name asc", limit=0) if managed else [],
		"contractors": frappe.get_all("Supplier", filters={"disabled": 0}, pluck="name", order_by="name asc") if managed else [],
		"can_edit_settings": bool({"Facilities Manager"} & set(frappe.get_roles(user))),
	}


@frappe.whitelist(methods=["GET"])
def places(campus: str) -> dict:
	"""The campus's rooms, and the assets in each, to say where the fault is"""
	_signed_in()
	locations = frappe.get_all("Location", filters={"educore_campus": campus}, pluck="name") or [""]
	is_staff = not frappe.db.exists("Student", {"user": frappe.session.user})
	return {
		"rooms": frappe.get_all("Room", filters={"campus": campus, "educore_disabled": 0}, fields=["name", "room_name"], order_by="room_name asc"),
		# students say where; staff may also name the asset
		"assets": frappe.get_all(
			"Asset",
			filters={"docstatus": 1, "location": ("in", locations), "status": ("not in", ("Sold", "Scrapped", "Capitalized"))},
			fields=["name", "asset_name", "educore_room as room"],
			order_by="asset_name asc",
		)
		if is_staff
		else [],
	}


@frappe.whitelist(methods=["POST"])
def report(values: str | dict) -> dict:
	_signed_in()
	values = json.loads(values) if isinstance(values, str) else values
	upload = frappe.request.files.get("photo") if frappe.request and frappe.request.files else None
	photo = (upload.stream.read(), upload.filename) if upload and upload.filename else None
	maintenance.report(values, photo)
	return overview()


@frappe.whitelist(methods=["POST"])
def assign(name: str, priority: str, technician: str | None = None, contractor: str | None = None) -> dict:
	maintenance.assign(name, priority, technician or None, contractor or None)
	return overview()


@frappe.whitelist(methods=["POST"])
def done(name: str, note: str) -> dict:
	maintenance.done(name, note)
	return overview()


@frappe.whitelist(methods=["POST"])
def reopen(name: str, note: str) -> dict:
	maintenance.reopen(name, note)
	return overview()


@frappe.whitelist(methods=["POST"])
def hold(name: str, reason: str) -> dict:
	maintenance.hold(name, reason)
	return overview()


@frappe.whitelist(methods=["POST"])
def resume(name: str) -> dict:
	maintenance.resume(name)
	return overview()


@frappe.whitelist(methods=["POST"])
def withdraw(name: str) -> dict:
	maintenance.withdraw(name)
	return overview()


@frappe.whitelist(methods=["GET"])
def photo(name: str):
	doc = frappe.get_doc("Maintenance Request", name)
	if not maintenance.can_see(doc):
		frappe.throw(_("Not permitted"), frappe.PermissionError)
	if not doc.photo:
		frappe.throw(_("No photo"))
	f = frappe.get_doc("File", {"file_url": doc.photo, "attached_to_name": doc.name})
	frappe.local.response.filename = f.file_name
	frappe.local.response.filecontent = f.get_content()
	frappe.local.response.type = "download"
	frappe.local.response.display_content_as = "inline"


@frappe.whitelist(methods=["POST"])
def save_settings(values: str | dict) -> dict:
	if not {"Facilities Manager"} & set(frappe.get_roles()):
		frappe.throw(_("Response times are the Facilities Manager's"), frappe.PermissionError)
	values = json.loads(values) if isinstance(values, str) else values
	doc = frappe.get_single(maintenance.SETTINGS)
	for p in maintenance.PRIORITIES:
		doc.set(f"{p.lower()}_hours", cint(values.get(p)))
	doc.reopen_days = cint(values.get("reopen_days")) or doc.reopen_days
	if values.get("fault_clock") in (maintenance.WORKING_HOURS, maintenance.ALL_HOURS):
		doc.fault_clock = values["fault_clock"]
	for field in ("work_day_starts", "work_day_ends"):
		if values.get(field):
			doc.set(field, values[field] if len(values[field]) > 5 else f"{values[field]}:00")
	if values.get("escalate_after"):
		doc.escalate_after = flt(values["escalate_after"])
	for field, value in maintenance.CLOCK_DEFAULTS.items():  # a setting never saved keeps its default
		if not doc.get(field):
			doc.set(field, value)
	doc.flags.ignore_permissions = True
	doc.save()
	return overview()

