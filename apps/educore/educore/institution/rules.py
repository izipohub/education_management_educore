"""The university's own rules (Institution Settings), read with their defaults and changed section by section by the
office that owns each section.

EduCore is sold to more than one university, so a duty that differs between universities is a setting here with
a default that fits most. A setting added after a university last saved Institution Settings has no saved value
yet: on() and number() read the saved row and fall back to the field's default, where Frappe's single reader would
return 0 for an unset tick box.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt

DOCTYPE = "Institution Settings"

#: each section of the settings (by its Section Break) and the offices that may change it; the Registrar keeps them all
SECTIONS = {
	"staff_access_section": ("HR Manager",),
	"portals_section": ("Bursar", "Financial Aid Officer"),
	"bursaries_section": ("Financial Aid Officer",),
	"claims_section": ("HR Manager", "Bursar"),
	"payroll_section": ("HR Manager", "Bursar"),
	"residences_section": ("Accommodation Officer",),
	"fees_office_section": ("Bursar", "Finance Officer"),
	"academic_integrity_section": ("Examinations Officer",),
	"recruitment_section": ("HR Manager",),
	"library_section": ("Librarian",),
	"announcements_section": ("Student Affairs Officer",),
	"timetable_section": ("Timetable Officer",),
	"returns_section": ("Quality Assurance Officer",),
	"positions_section": ("System Manager",),
}
KEEPERS = ("Registrar",)


def _saved(field: str):
	row = frappe.db.sql("select value from tabSingles where doctype = %s and field = %s", (DOCTYPE, field))
	return row[0][0] if row else None


def _default(field: str):
	df = frappe.get_meta(DOCTYPE).get_field(field)
	return df.default if df else None


def on(field: str) -> bool:
	"""A tick-box rule: the saved value, else the field's default"""
	saved = _saved(field)
	return cint(_default(field) if saved is None else saved) == 1


def number(field: str) -> float:
	saved = _saved(field)
	return flt(_default(field) if saved is None else saved)


def text(field: str) -> str:
	saved = _saved(field)
	return (_default(field) if saved is None else saved) or ""


DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def weekend() -> set[int]:
	"""The weekend's days as Python weekdays (Monday 0): the university's own, else Saturday and Sunday"""
	out = set()
	for part in text("weekend_days").replace(";", ",").split(","):
		part = part.strip().lower()
		for i, day in enumerate(DAYS):
			if part and day.lower().startswith(part[:3]):
				out.add(i)
	return out if out and len(out) < 7 else {5, 6}


def _value(df):
	if df.fieldtype == "Check":
		return on(df.fieldname)
	if df.fieldtype in ("Int", "Float", "Currency", "Percent"):
		value = number(df.fieldname)
		return int(value) if df.fieldtype == "Int" else value
	return text(df.fieldname)


def _sections() -> list[dict]:
	out, current = [], None
	for df in frappe.get_meta(DOCTYPE).fields:
		if df.fieldtype in ("Section Break", "Tab Break"):
			current = None
			if df.fieldname in SECTIONS:
				current = {"section": df.fieldname, "label": df.label, "owners": [*KEEPERS, *SECTIONS[df.fieldname]], "fields": []}
				out.append(current)
			continue
		if current is None or df.fieldtype in ("Column Break", "HTML", "Button"):
			continue
		current["fields"].append(
			{
				"fieldname": df.fieldname,
				"label": df.label,
				"fieldtype": df.fieldtype,
				"description": df.description,
				"options": [o for o in (df.options or "").split("\n") if o] if df.fieldtype == "Select" else None,
				"value": _value(df),
			}
		)
	return out


def may_change(section: dict, user: str | None = None) -> bool:
	return bool(set(frappe.get_roles(user)) & set(section["owners"]))


def overview() -> dict:
	sections = _sections()
	for s in sections:
		s["can_change"] = may_change(s)
	return {"sections": [s for s in sections if s["can_change"] or set(frappe.get_roles()) & {"University Staff"}]}


def save(values: dict) -> dict:
	"""Changes the rules given ({fieldname: value}); each must be in a section this person's office owns"""
	where = {f["fieldname"]: s for s in _sections() for f in s["fields"]}
	changed = []
	for field, value in (values or {}).items():
		section = where.get(field)
		if not section:
			frappe.throw(_("{0} is not one of the university's rules").format(field))
		if not may_change(section):
			frappe.throw(_("{0} is changed by {1}").format(section["label"], ", ".join(section["owners"])), frappe.PermissionError)
		df = frappe.get_meta(DOCTYPE).get_field(field)
		if df.fieldtype == "Check":
			value = 1 if str(value).strip().lower() in ("1", "true", "yes") else 0
		elif df.fieldtype == "Int":
			value = cint(value)
			if df.non_negative and value < 0:
				frappe.throw(_("{0} cannot be negative").format(df.label))
		elif df.fieldtype in ("Float", "Currency", "Percent"):
			value = flt(value)
			if df.non_negative and value < 0:
				frappe.throw(_("{0} cannot be negative").format(df.label))
		elif df.fieldtype == "Select" and value not in (df.options or "").split("\n"):
			frappe.throw(_("{0} must be one of the choices").format(df.label))
		frappe.db.set_single_value(DOCTYPE, field, value)
		changed.append(field)
	if "weekend_days" in changed:
		from educore.staff import leave

		leave.sync_holidays()  # the staff holiday list holds the weekend
	if changed:
		frappe.get_doc(
			{
				"doctype": "Comment",
				"comment_type": "Info",
				"reference_doctype": DOCTYPE,
				"reference_name": DOCTYPE,
				"comment_email": frappe.session.user,
				"content": _("Rules changed: {0}").format(", ".join(frappe.get_meta(DOCTYPE).get_label(f) for f in changed)),
			}
		).insert(ignore_permissions=True)
	return overview()
