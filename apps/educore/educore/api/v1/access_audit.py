"""The access audit for the Internal Auditor (educore.access.audit): read only"""

import frappe

from educore.access import audit


@frappe.whitelist(methods=["GET"])
def events(since: str | None = None) -> dict:
	audit.require()
	return audit.events(since)
