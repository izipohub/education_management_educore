"""Residences, for the Accommodation Officer, and a student's own application (educore.facilities.residences)"""

import frappe
from frappe import _

from educore.facilities import residences as res
from educore.institution import rules


def _reader():
	if not set(frappe.get_roles()) & set(res.READER_ROLES):
		frappe.throw(_("Residences are run by the Accommodation Officer"), frappe.PermissionError)


def _parse(data):
	return frappe.parse_json(data) if isinstance(data, str) else (data or {})


@frappe.whitelist(methods=["GET"])
def overview(academic_year: str | None = None) -> dict:
	_reader()
	academic_year = academic_year or res._current_year()
	return {
		"academic_year": academic_year,
		"academic_years": frappe.get_all("Academic Year", pluck="name", order_by="year_start_date desc"),
		"residences": res.residences(academic_year),
		"waiting": res.queue(academic_year),
		"residents": res.residents(academic_year),
		"campuses": frappe.get_list("Campus", pluck="name", order_by="name asc", limit=0),
		"can_run": bool(set(frappe.get_roles()) & set(res.OFFICER_ROLES)),
		"fee_when": rules.text("residence_fee_when"),
	}


@frappe.whitelist(methods=["POST"])
def save_residence(data: dict | str, name: str | None = None) -> dict:
	res.save_residence(_parse(data), name)
	return overview()


@frappe.whitelist(methods=["POST"])
def save_room(data: dict | str, name: str | None = None) -> dict:
	res.save_room(_parse(data), name)
	return overview()


@frappe.whitelist(methods=["POST"])
def allocate(application: str, room: str) -> dict:
	res.allocate(application, room)
	return overview(frappe.db.get_value("Residence Application", application, "academic_year"))


@frappe.whitelist(methods=["POST"])
def allocate_all(academic_year: str | None = None) -> dict:
	result = res.allocate_all(academic_year)
	return {**overview(academic_year), "result": result}


@frappe.whitelist(methods=["POST"])
def not_placed(application: str, note: str) -> dict:
	res.not_placed(application, note)
	return overview(frappe.db.get_value("Residence Application", application, "academic_year"))


@frappe.whitelist(methods=["POST"])
def check_in(application: str) -> dict:
	res.check_in(application)
	return overview(frappe.db.get_value("Residence Application", application, "academic_year"))


@frappe.whitelist(methods=["POST"])
def check_out(application: str, damage: float = 0, note: str | None = None) -> dict:
	res.check_out(application, float(damage or 0), note)
	return overview(frappe.db.get_value("Residence Application", application, "academic_year"))


@frappe.whitelist(methods=["POST"])
def withdraw(application: str) -> dict:
	res.withdraw(application)
	return overview(frappe.db.get_value("Residence Application", application, "academic_year"))


# --- the student's own ------------------------------------------------------------------------------------------


def _me() -> str:
	from educore.api.v1.student import _current_student

	return _current_student().name


@frappe.whitelist(methods=["GET"])
def mine() -> dict:
	student = _me()
	campus = frappe.db.get_value("Student", student, "campus")
	return {
		"academic_year": res._current_year(),
		"applications": res.of_student(student),
		"residences": frappe.get_all("Residence", filters={"disabled": 0, "campus": campus}, fields=["name", "residence_name", "gender"], order_by="residence_name asc"),
	}


@frappe.whitelist(methods=["POST"])
def apply(distance_km: int = 0, preferred_residence: str | None = None, note: str | None = None) -> dict:
	res.apply(_me(), None, int(distance_km or 0), preferred_residence or None, note)
	return mine()


@frappe.whitelist(methods=["POST"])
def withdraw_mine(application: str) -> dict:
	res.withdraw(application, student=_me())
	return mine()
