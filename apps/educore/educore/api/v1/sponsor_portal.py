"""The sponsor's page (educore.finance.sponsor_portal). Which sponsor comes only from the session."""

import frappe

from educore.finance import sponsor_portal


@frappe.whitelist(methods=["GET"])
def overview(academic_year: str | None = None) -> dict:
	return sponsor_portal.overview(academic_year)


@frappe.whitelist(methods=["POST"])
def confirm(sponsorship: str) -> dict:
	return sponsor_portal.confirm(sponsorship)


@frappe.whitelist(methods=["POST"])
def ask_to_end(sponsorship: str, reason: str) -> dict:
	return sponsor_portal.ask_to_end(sponsorship, reason)
