"""The catalogue screen: new courses and programmes proposed by the faculty and approved by the Dean, programme
offerings, and the university's faculties, departments and campuses (educore.academics.catalogue_setup)."""

import json

import frappe
from frappe import _

from educore.access import approvals
from educore.academics import catalogue_setup as catalogue

#: who opens the screen; each part checks its own rights
SCREEN_ROLES = (*catalogue.PROPOSE_ROLES, *catalogue.OFFERING_ROLES, *catalogue.STRUCTURE_ROLES, "Auditor")


def _parse(value) -> dict:
	return json.loads(value) if isinstance(value, str) else (value or {})


def _require_screen():
	if not set(frappe.get_roles()) & set((*SCREEN_ROLES, *approvals.holders(catalogue.APPROVAL))):
		frappe.throw(_("The catalogue is kept by the faculty and the Registrar"), frappe.PermissionError)


@frappe.whitelist(methods=["GET"])
def overview() -> dict:
	"""Everything the screen shows this user, with what they may do"""
	from educore.setup.custom_fields import QUALIFICATION_TYPES, UNIT_TYPES

	_require_screen()
	roles = set(frappe.get_roles())
	may_structure = bool(roles & set(catalogue.STRUCTURE_ROLES))
	return {
		"proposals": catalogue.proposals(),
		"offerings": catalogue.offerings(),
		"units": catalogue.units(),
		"campuses": catalogue.campuses(),
		"my_units": catalogue.my_units(),
		"programmes": frappe.get_list("Program", pluck="name", order_by="program_name asc", limit=0),
		"can": {
			"propose": bool(roles & set(catalogue.PROPOSE_ROLES)),
			"decide": approvals.can(catalogue.APPROVAL),
			"offerings": bool(roles & set(catalogue.OFFERING_ROLES)),
			"structure": may_structure,
		},
		"options": {
			"modes": catalogue.MODES,
			"qualification_types": QUALIFICATION_TYPES,
			"unit_types": UNIT_TYPES,
			"study_levels": ("Undergraduate", "Postgraduate"),
		},
	}


@frappe.whitelist(methods=["POST"])
def propose(kind: str, data: str | dict, name: str | None = None) -> dict:
	return {"name": catalogue.propose(kind, _parse(data), name).name}


@frappe.whitelist(methods=["POST"])
def approve(name: str) -> dict:
	doc = catalogue.approve(name)
	return {"name": doc.name, "created": doc.created_name}


@frappe.whitelist(methods=["POST"])
def return_proposal(name: str, note: str) -> dict:
	return {"name": catalogue.return_proposal(name, note).name}


@frappe.whitelist(methods=["POST"])
def withdraw(name: str) -> dict:
	return {"name": catalogue.withdraw(name).name}


@frappe.whitelist(methods=["POST"])
def save_offering(data: str | dict, name: str | None = None) -> dict:
	return {"name": catalogue.save_offering(_parse(data), name).name}


@frappe.whitelist(methods=["POST"])
def save_unit(data: str | dict, name: str | None = None) -> dict:
	return {"name": catalogue.save_unit(_parse(data), name).name}


@frappe.whitelist(methods=["POST"])
def save_campus(data: str | dict, name: str | None = None) -> dict:
	return {"name": catalogue.save_campus(_parse(data), name).name}
