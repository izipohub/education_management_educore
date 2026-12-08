"""Student cards for the Registry (educore.academics.cards): who is waiting for a card this year"""

import frappe

from educore.academics import cards


@frappe.whitelist(methods=["GET"])
def waiting(campus: str | None = None) -> dict:
	cards.require()
	from educore.access.scope import campuses

	return {**cards.waiting(campus), "campuses": sorted(campuses())}
