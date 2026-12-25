"""The access audit for the Internal Auditor (educore.access.audit): read only"""

import frappe

from educore.access import audit


@frappe.whitelist(methods=["GET"])
def events(since: str | None = None) -> dict:
	audit.require()
	return audit.events(since)


@frappe.whitelist(methods=["GET"])
def export(since: str | None = None):
	"""The audit since the date as CSV, ending with the SHA-256 of its rows"""
	audit.require()
	name, content = audit.export_csv(since)
	frappe.local.response.filename = name
	frappe.local.response.filecontent = content
	frappe.local.response.type = "download"
