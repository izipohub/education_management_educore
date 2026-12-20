"""ID card replacements went to Student Affairs, which cannot issue a card: the starting category moves to the Registry
and replaces the card when resolved, unless the university has moved it already"""

import frappe


def execute():
	if not frappe.db.exists("Service Request Category", "ID card replacement"):
		return
	if frappe.db.get_value("Service Request Category", "ID card replacement", "office") == "Student Affairs":
		frappe.db.set_value("Service Request Category", "ID card replacement", {"office": "Registry", "replaces_card": 1}, update_modified=False)
