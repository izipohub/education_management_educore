"""Staff check-in (educore.staff.attendance): the staff member's own check-in and days; their line manager's and
HR's view of the team, the flagged days to decide and the month's report; HR's working day and campus locations."""

import json

import frappe
from frappe import _
from frappe.utils import cint, flt, get_first_day, get_last_day, getdate, nowdate

from educore.staff import attendance, leave

EDIT_ROLES = ("HR Manager", "System Manager")


def _own() -> str:
	employee = leave.employee_of()
	if not employee:
		frappe.throw(_("You have no staff record"), frappe.PermissionError)
	return employee


def _hours() -> dict:
	s = attendance.settings()
	return {"starts_at": str(s.starts_at)[:5], "ends_at": str(s.ends_at)[:5], "grace_minutes": cint(s.grace_minutes)}


@frappe.whitelist(methods=["GET"])
def mine(month: str | None = None) -> dict:
	employee = _own()
	if not attendance.checks_in(employee):
		return {"checks_in": False}
	month = get_first_day(month or nowdate())
	end = min(get_last_day(month), getdate())
	rows = attendance.days([employee], month, end)[employee] if end >= month else []
	today = attendance.days([employee], nowdate(), nowdate())[employee][0]
	return {
		"checks_in": True,
		"next": attendance.next_log(employee),
		"today": today,
		"days": list(reversed(rows)),
		"month": str(month),
		"hours": _hours(),
		"located": bool(attendance.located_campuses()),
		"to_explain": sum(1 for r in attendance.flagged([employee]) if not r["explanation"]),
	}


@frappe.whitelist(methods=["POST"])
def check(latitude=None, longitude=None, accuracy=None, reason: str | None = None) -> dict:
	employee = _own()
	result = attendance.check(employee, latitude, longitude, accuracy, reason)
	if result["needs_reason"]:
		return result
	return {**result, **mine()}


@frappe.whitelist(methods=["POST"])
def explain(date: str, explanation: str, month: str | None = None) -> dict:
	attendance.explain(_own(), date, explanation)
	return mine(month)


# --- line managers and HR -----------------------------------------------------------------------------------


def _require():
	if not (leave.is_hr() or leave.manages()):
		frappe.throw(_("Staff attendance is for line managers and HR"), frappe.PermissionError)


def _names(employees: list[str]) -> dict:
	return {
		e.name: e
		for e in frappe.get_all("Employee", filters={"name": ("in", employees or [""])}, fields=["name", "employee_name", "department", "designation"], limit=0)
	}


@frappe.whitelist(methods=["GET"])
def team() -> dict:
	_require()
	staff = attendance.team()
	people = _names(staff)
	today = attendance.days(staff, nowdate(), nowdate())
	review = attendance.to_review()
	return {
		"today": sorted(
			[{"employee": e, "employee_name": people[e].employee_name, "department": people[e].department, "designation": people[e].designation, **today[e][0]} for e in staff if e in people],
			key=lambda r: r["employee_name"],
		),
		"review": [{**r, "employee_name": people[r["employee"]].employee_name if r["employee"] in people else r["employee"]} for r in review],
		"hours": _hours(),
		"is_hr": leave.is_hr(),
	}


@frappe.whitelist(methods=["POST"])
def decide(employee: str, date: str, outcome: str, note: str | None = None) -> dict:
	_require()
	attendance.decide(employee, date, outcome, note)
	return team()


@frappe.whitelist(methods=["GET"])
def report(month: str | None = None) -> dict:
	_require()
	month = get_first_day(month or nowdate())
	return {"month": str(month), "rows": attendance.month_report(attendance.team(), month)}


# --- HR: the working day and the campus locations -------------------------------------------------------


def _require_hr():
	if not leave.is_hr():
		frappe.throw(_("The working day and campus locations are HR's"), frappe.PermissionError)


@frappe.whitelist(methods=["GET"])
def setup() -> dict:
	_require_hr()
	s = attendance.settings()
	return {
		**_hours(),
		"checking_from": str(s.checking_from) if s.checking_from else None,
		"exempt": sorted(attendance.exempt_positions()),
		"positions": frappe.get_all("Role Profile", pluck="name", order_by="name asc", limit=0),
		"campuses": [
			{**c, "latitude": flt(c.latitude) or None, "longitude": flt(c.longitude) or None, "check_in_radius": cint(c.check_in_radius) or 300}
			for c in frappe.get_all(
				"Campus", filters={"disabled": 0}, fields=["name", "campus_name", "latitude", "longitude", "check_in_radius"], order_by="campus_name asc", limit=0
			)
		],
		"can_edit": bool(set(frappe.get_roles()) & set(EDIT_ROLES)),
	}


def _require_edit():
	if not set(frappe.get_roles()) & set(EDIT_ROLES):
		frappe.throw(_("Only the HR Manager changes these"), frappe.PermissionError)


@frappe.whitelist(methods=["POST"])
def save_setup(values: str | dict) -> dict:
	_require_edit()
	values = json.loads(values) if isinstance(values, str) else values
	doc = frappe.get_single(attendance.SETTINGS)
	doc.starts_at, doc.ends_at = values["starts_at"], values["ends_at"]
	doc.grace_minutes = cint(values["grace_minutes"])
	if values.get("checking_from"):
		doc.checking_from = getdate(values["checking_from"])
	doc.exempt_positions = []
	for position in values.get("exempt") or []:
		if frappe.db.exists("Role Profile", position):
			doc.append("exempt_positions", {"position": position})
	doc.flags.ignore_permissions = True
	doc.save()
	return setup()


@frappe.whitelist(methods=["POST"])
def save_campus(campus: str, latitude=None, longitude=None, radius=None) -> dict:
	_require_edit()
	if not frappe.db.exists("Campus", campus):
		frappe.throw(_("No such campus"))
	lat, lon = flt(latitude), flt(longitude)
	if (latitude in (None, "")) != (longitude in (None, "")) or not (-90 <= lat <= 90 and -180 <= lon <= 180):
		frappe.throw(_("Give both the latitude and the longitude"))
	radius = cint(radius) or 300
	if not 50 <= radius <= 5000:
		frappe.throw(_("The radius is between 50 and 5,000 metres"))
	frappe.db.set_value("Campus", campus, {"latitude": lat or None, "longitude": lon or None, "check_in_radius": radius})
	return setup()
