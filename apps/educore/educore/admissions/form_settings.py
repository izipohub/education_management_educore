"""What the application form asks, per university (Admission Settings, Application form).

EduCore is sold beyond Namibia: the school-leaving levels (NSSCO, KCSE, WAEC, A-level), the name of the results
statement, the regions or provinces of origin and the equity groups are the university's own lists. The defaults
are Namibia's, the first market; another university sets its own on the admission setup screen. An empty list of
regions or equity groups means the form does not ask.
"""

import frappe

DOCTYPE = "Admission Settings"


def _value(field: str) -> str:
	"""The saved value, else the field's default: a field added after the settings were last saved has no row, or a
	null one once another screen saved them. A list the university emptied on purpose is saved as an empty text."""
	row = frappe.db.sql("select value from tabSingles where doctype = %s and field = %s", (DOCTYPE, field))
	if row and row[0][0] is not None:
		return row[0][0]
	df = frappe.get_meta(DOCTYPE).get_field(field)
	return (df.default if df else "") or ""


def lines(field: str) -> list[str]:
	out = []
	for line in _value(field).splitlines():
		line = line.strip()
		if line and line not in out:
			out.append(line)
	return out


def school_levels() -> list[str]:
	return lines("school_levels")


def regions() -> list[str]:
	return lines("regions")


def equity_groups() -> list[str]:
	return lines("equity_groups")


def results_statement() -> str:
	return _value("results_statement").strip()


def form() -> dict:
	"""For the application form (educore.api.v1.apply.options)"""
	return {"school_levels": school_levels(), "regions": regions(), "equity_groups": equity_groups(), "results_statement": results_statement()}
