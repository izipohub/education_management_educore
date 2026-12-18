"""Claims for part-time teaching, marking, invigilation and external examining (educore.staff.claims): the claimant's
own, and those waiting for this user to verify, approve or pay"""

import frappe
from frappe import _

from educore.institution import rules
from educore.staff import claims


@frappe.whitelist(methods=["GET"])
def overview() -> dict:
	user = frappe.session.user
	can_claim = claims.can_claim(user)
	return {
		"can_claim": can_claim,
		"is_staff": bool(claims._employee(user)),
		"mine": claims.mine() if can_claim else [],
		"classes": claims.my_classes(user) if can_claim else [],
		"appointments": claims.my_appointments(user) if can_claim else [],
		"rates": claims.rates(),
		"own_classes_only": rules.on("claim_teaching_own_classes"),
		**claims.queue(user),
	}


@frappe.whitelist(methods=["POST"])
def submit(kind: str, lines: list | str | None = None, appointment: str | None = None, name: str | None = None) -> dict:
	lines = frappe.parse_json(lines) if isinstance(lines, str) else lines
	claims.submit(kind, lines=lines or [], appointment=appointment, name=name)
	return overview()


@frappe.whitelist(methods=["POST"])
def withdraw(name: str) -> dict:
	claims.withdraw(name)
	return overview()


@frappe.whitelist(methods=["POST"])
def verify(name: str) -> dict:
	claims.verify(name)
	return overview()


@frappe.whitelist(methods=["POST"])
def approve(name: str) -> dict:
	claims.approve(name)
	return overview()


@frappe.whitelist(methods=["POST"])
def return_claim(name: str, reason: str) -> dict:
	claims.return_claim(name, reason)
	return overview()


@frappe.whitelist(methods=["POST"])
def mark_paid(name: str, reference: str) -> dict:
	claims.mark_paid(name, reference)
	return overview()
