"""The library's holds (educore.finance.library): the Librarian's screen, and the report a library system sends with
the Librarian's API key"""

import frappe

from educore.finance import library


@frappe.whitelist(methods=["GET"])
def holds() -> dict:
	return {"holds": library.holds(), "on": True}


@frappe.whitelist(methods=["POST"])
def place(student_id: str, reason: str) -> dict:
	library.place(student_id, reason)
	return holds()


@frappe.whitelist(methods=["POST"])
def lift(hold: str, note: str) -> dict:
	library.lift(hold, note)
	return holds()


@frappe.whitelist(methods=["POST"])
def report(student_id: str, books_out: int | str = 0, fines: float | str = 0) -> dict:
	return library.report(student_id, books_out, fines)
