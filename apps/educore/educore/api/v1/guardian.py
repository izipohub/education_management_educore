"""The guardian's page: their wards and each ward's records (educore.academics.guardian_portal). Who the guardian is
comes only from the session; a student is accepted only if the guardian may see their records."""

import frappe

from educore.academics import guardian_portal


@frappe.whitelist(methods=["GET"])
def wards() -> dict:
	return {"wards": guardian_portal.wards()}


@frappe.whitelist(methods=["GET"])
def ward(student: str) -> dict:
	return guardian_portal.ward(student)
