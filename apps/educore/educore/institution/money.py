"""The university's currency: the default company's currency (set when the university is set up), so amounts in
notices, documents, exports and the app read in Namibian dollars for one university and rand or kwacha for another."""

import frappe
from frappe.utils import flt, fmt_money


def currency() -> str:
	company = frappe.defaults.get_global_default("company")
	code = frappe.get_cached_value("Company", company, "default_currency") if company else None
	return code or frappe.defaults.get_global_default("currency") or "NAD"


#: where the Currency record gives a bare "$" that readers would take for US dollars
DOLLARS = {"NAD": "N$", "AUD": "A$", "CAD": "C$", "NZD": "NZ$", "ZWL": "Z$", "LRD": "L$", "BSD": "B$", "JMD": "J$", "TTD": "TT$"}


def symbol() -> str:
	code = currency()
	given = frappe.get_cached_value("Currency", code, "symbol") if frappe.db.exists("Currency", code) else None
	if code in DOLLARS and given in (None, "", "$"):
		return DOLLARS[code]
	return given or code


def fmt(amount) -> str:
	"""An amount as people read it: "N$ 1,200.00" """
	return f"{symbol()} {fmt_money(flt(amount, 2), precision=2)}"


def heading(text: str) -> str:
	"""A column heading with the currency: "Owing (N$)" """
	return f"{text} ({symbol()})"
