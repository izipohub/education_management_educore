"""The university calendar (educore.institution.calendar): everyone signed in reads it; the Registrar keeps the
academic years, their semesters and the university's own dates."""

import frappe
from frappe import _
from frappe.utils import getdate, nowdate

from educore.institution import calendar as cal

FIELDS = ("title", "category", "starts_on", "ends_on", "no_classes", "for_students", "notes", "campus", "mode_of_study")


def _require():
	if frappe.session.user == "Guest":
		frappe.throw(_("Sign in to see the university calendar"), frappe.PermissionError)


def _require_keep():
	if not cal.can_keep():
		frappe.throw(_("The university calendar is kept by the Registrar"), frappe.PermissionError)


def _default_year() -> str | None:
	today = getdate(nowdate())
	years = cal.years()
	for y in years:
		if getdate(y["starts_on"]) <= today <= getdate(y["ends_on"]):
			return y["name"]
	coming = [y for y in years if getdate(y["starts_on"]) > today]
	if coming:
		return coming[0]["name"]
	return years[-1]["name"] if years else None


@frappe.whitelist(methods=["GET"])
def year(academic_year: str | None = None) -> dict:
	_require()
	chosen = academic_year or _default_year()
	known = cal.years()
	y = next((y for y in known if y["name"] == chosen), None)
	return {
		"years": [y["name"] for y in known],
		"academic_year": chosen if y else None,
		"starts_on": y["starts_on"] if y else None,
		"ends_on": y["ends_on"] if y else None,
		"semesters": cal.terms(chosen) if y else [],
		"dates": cal.dates(chosen) if y else [],
		"categories": list(cal.CATEGORIES),
		"today": nowdate(),
		"can_edit": cal.can_keep(),
		"campuses": frappe.get_all("Campus", filters={"disabled": 0}, pluck="name", order_by="campus_name asc") if cal.can_keep() else [],
		"staff": cal.is_staff(),
	}


@frappe.whitelist(methods=["POST"])
def save_year(academic_year: str, starts_on: str, ends_on: str, semesters: list | str) -> dict:
	_require_keep()
	name = cal.save_year(academic_year, starts_on, ends_on, frappe.parse_json(semesters))
	return year(name)


@frappe.whitelist(methods=["POST"])
def save_date(academic_year: str, name: str | None = None, **values) -> dict:
	"""A date of the university's own (holiday, orientation, graduation...), new or changed"""
	_require_keep()
	doc = frappe.get_doc("Calendar Event", name) if name else frappe.new_doc("Calendar Event")
	for field in FIELDS:
		if field in values:
			value = values[field]
			if field in ("no_classes", "for_students"):
				value = 1 if frappe.parse_json(value) else 0
			elif isinstance(value, str):
				value = value.strip() or None
			doc.set(field, value)
	doc.flags.ignore_permissions = True
	doc.save()
	return year(academic_year)


@frappe.whitelist(methods=["POST"])
def import_holidays(academic_year: str, country: str, subdivision: str | None = None) -> dict:
	"""The country's public holidays for the calendar year the academic year sits in"""
	_require_keep()
	y = frappe.db.get_value("Academic Year", academic_year, ["year_start_date", "year_end_date"], as_dict=True)
	if not y:
		frappe.throw(_("No such academic year"))
	added = sum(cal.import_holidays(year, country, subdivision) for year in range(getdate(y.year_start_date).year, getdate(y.year_end_date).year + 1))
	out = year(academic_year)
	out["holidays_added"] = added
	return out


@frappe.whitelist(methods=["GET"])
def holiday_countries() -> list[dict]:
	"""The countries whose public holidays can be added, the university's own first"""
	try:
		from holidays import list_supported_countries
	except ImportError:
		return []
	own = frappe.db.get_single_value("System Settings", "country")
	rows = []
	for code, subdivisions in sorted(list_supported_countries().items()):
		rows.append({"code": code, "subdivisions": list(subdivisions or [])})
	names = {}
	for r in rows:
		name = frappe.db.get_value("Country", {"code": r["code"].lower()}, "name")
		names[r["code"]] = name or r["code"]
		r["name"] = names[r["code"]]
	rows.sort(key=lambda r: (r["name"] != own, r["name"]))
	return rows


@frappe.whitelist(methods=["POST"])
def cancel_date(academic_year: str, name: str) -> dict:
	"""A date that will not happen: kept (records are retired, not deleted), off the calendar"""
	_require_keep()
	doc = frappe.get_doc("Calendar Event", name)
	doc.update({"cancelled": 1, "cancelled_on": nowdate(), "no_classes": 0})
	doc.save(ignore_permissions=True)
	return year(academic_year)
