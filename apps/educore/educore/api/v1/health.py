"""How EduCore is running, for ICT (educore.access.health): read only"""

import frappe
from frappe import _

from educore.access import health


@frappe.whitelist(methods=["GET"])
def report() -> dict:
	if "System Manager" not in frappe.get_roles():
		frappe.throw(_("System health is for ICT"), frappe.PermissionError)
	return health.report()
