"""The university's financial year: the month it starts is the university's own (Institution Settings > Fees office,
"financial_year_start", January by default), since universities differ: some run January to December, others
April to March or July to June.

A financial year is named by the calendar year it starts in (2026 for April 2026 to March 2027), which is how unit
budgets (Unit Budget.year) and purchase requests (budget_year) count it. ERPNext's Fiscal Years are made to match:
this year's and next year's, once, where no Fiscal Year covers those months yet. Changing the start month later
does not move Fiscal Years that exist already: Finance closes the old year and sets up the change in ERPNext.
"""

from datetime import date

import frappe
from frappe.utils import add_days, add_years, getdate

MONTHS = (
	"January", "February", "March", "April", "May", "June",
	"July", "August", "September", "October", "November", "December",
)  # fmt: skip


def start_month() -> int:
	"""The month the financial year starts, 1 to 12"""
	from educore.institution import rules

	name = rules.text("financial_year_start") or MONTHS[0]
	return MONTHS.index(name) + 1 if name in MONTHS else 1


def year_of(day=None) -> int:
	"""The financial year a day falls in, named by the calendar year it starts in"""
	day = getdate(day)
	return day.year if day.month >= start_month() else day.year - 1


def bounds(year: int) -> tuple[date, date]:
	"""The first and last day of a financial year"""
	start = date(int(year), start_month(), 1)
	return start, getdate(add_days(add_years(start, 1), -1))


def label(year: int) -> str:
	"""How the year is written: 2026, or 2026-2027 when it runs across two calendar years (ERPNext's way)"""
	start, end = bounds(year)
	return str(start.year) if start.year == end.year else f"{start.year}-{end.year}"


def ensure(year: int) -> str | None:
	"""ERPNext's Fiscal Year for this financial year, made if no Fiscal Year covers any of its months yet"""
	start, end = bounds(year)
	overlapping = frappe.db.sql(
		"select name from `tabFiscal Year` where year_start_date <= %s and year_end_date >= %s limit 1", (end, start)
	)
	if overlapping:
		return overlapping[0][0]
	name = label(year)
	if frappe.db.exists("Fiscal Year", name):
		return None  # a year of that name with other dates: Finance's to sort out
	return frappe.get_doc({"doctype": "Fiscal Year", "year": name, "year_start_date": start, "year_end_date": end}).insert(ignore_permissions=True).name
