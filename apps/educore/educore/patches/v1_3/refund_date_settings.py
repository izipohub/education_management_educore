"""The day a withdrawal is refunded from, and how old a last day attending may be before the Registry checks it:
the settings' defaults, which a site made before the settings does not get by itself. A value already saved stays."""

import frappe

DOCTYPE = "Registration Settings"


def _saved(field: str) -> bool:
	return bool(frappe.db.sql("select 1 from tabSingles where doctype = %s and field = %s", (DOCTYPE, field)))


def execute():
	from educore.finance import refunds

	if not _saved("refund_date_basis"):
		frappe.db.set_single_value(DOCTYPE, "refund_date_basis", refunds.LATER)
	if not _saved("last_day_check_days"):
		frappe.db.set_single_value(DOCTYPE, "last_day_check_days", refunds.DEFAULT_CHECK_DAYS)
