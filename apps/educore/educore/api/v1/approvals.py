"""The approval matrix, for the System Manager: which positions may give each approval
(educore.access.approvals). Integrity rules (nobody approves their own request; campus and faculty scope)
are fixed in each process and not set here."""

import frappe
from frappe import _

from educore.access import approvals


def _require():
	if "System Manager" not in frappe.get_roles():
		frappe.throw(_("The approval matrix is the System Manager's"), frappe.PermissionError)


@frappe.whitelist(methods=["GET"])
def matrix() -> dict:
	_require()
	return {
		"approvals": [
			{
				"key": key,
				"area": area,
				"label": label,
				"description": description,
				"positions": [r for r in approvals.holders(key) if r != approvals.ALWAYS],
				"defaults": list(defaults),
				"is_default": approvals.is_default(key),
				"eligible": list(approvals.positions_for(key)),
			}
			for key, (area, label, description, defaults) in approvals.APPROVALS.items()
		],
		"positions": [{"role": p, "label": approvals.POSITION_LABELS.get(p, p)} for p in approvals.POSITIONS],
	}


@frappe.whitelist(methods=["POST"])
def save(key: str, positions: list | str) -> dict:
	"""The positions for one approval; at least one. Reset with reset()."""
	_require()
	positions = frappe.parse_json(positions) if isinstance(positions, str) else (positions or [])
	if not positions:
		frappe.throw(_("Choose at least one position, or go back to the default"))
	approvals.set_holders(key, positions)
	return matrix()


@frappe.whitelist(methods=["POST"])
def reset(key: str) -> dict:
	_require()
	approvals.set_holders(key, [])
	return matrix()
