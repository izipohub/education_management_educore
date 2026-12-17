"""The approval matrix, for the Registrar (academic approvals) and the Bursar (finance and campus facilities):
which positions may give each approval (educore.access.approvals). Integrity rules (nobody approves their own request; campus and faculty scope)
are fixed in each process and not set here."""

import frappe
from frappe import _

from educore.access import approvals


def _require(key: str | None = None):
	if key is None:
		if not any(approvals.keeps(k) for k in approvals.APPROVALS):
			frappe.throw(_("The approval matrix is kept by the Registrar and the Bursar"), frappe.PermissionError)
	elif not approvals.keeps(key):
		frappe.throw(
			_("{0} is kept by the {1}").format(_(approvals.APPROVALS[key][1]), " / ".join(_(k) for k in approvals.keepers(key))),
			frappe.PermissionError,
		)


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
				"can_change": approvals.keeps(key),
				"kept_by": list(approvals.keepers(key)),
			}
			for key, (area, label, description, defaults) in approvals.APPROVALS.items()
		],
		"positions": [{"role": p, "label": approvals.POSITION_LABELS.get(p, p)} for p in approvals.POSITIONS],
		# approvals nobody holds any more, after a leaver or a change of positions
		"unheld": approvals.unheld(),
	}


@frappe.whitelist(methods=["POST"])
def save(key: str, positions: list | str) -> dict:
	"""The positions for one approval; at least one. Reset with reset()."""
	approvals.holders(key)  # an unknown approval: a plain error
	_require(key)
	positions = frappe.parse_json(positions) if isinstance(positions, str) else (positions or [])
	if not positions:
		frappe.throw(_("Choose at least one position, or go back to the default"))
	approvals.set_holders(key, positions)
	return matrix()


@frappe.whitelist(methods=["POST"])
def reset(key: str) -> dict:
	approvals.holders(key)
	_require(key)
	approvals.set_holders(key, [])
	return matrix()
