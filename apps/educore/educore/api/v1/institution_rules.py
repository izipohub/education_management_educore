"""The university's own rules, each section changed by the office that owns it (educore.institution.rules)"""

import frappe

from educore.institution import rules


@frappe.whitelist(methods=["GET"])
def overview() -> dict:
	if not set(frappe.get_roles()) & {"University Staff", "Registrar"}:
		frappe.throw("Not permitted", frappe.PermissionError)
	return rules.overview()


@frappe.whitelist(methods=["POST"])
def save(values: dict | str) -> dict:
	if isinstance(values, str):
		values = frappe.parse_json(values)
	return rules.save(values)
