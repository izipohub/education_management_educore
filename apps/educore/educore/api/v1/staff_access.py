"""The staff access screen: positions asked for staff by HR or their head, confirmed by the Registrar, the Bursar or
the executive, and applied (educore.staff.access)."""

import frappe
from frappe import _

from educore.access import approvals
from educore.access.roles import POSITIONS
from educore.staff import access

KEYS = ("access_academic", "access_finance", "access_other")


def _require():
	if not (access.can_request() or "Auditor" in frappe.get_roles() or any(approvals.can(k) for k in KEYS)):
		frappe.throw(_("Staff access is HR's to ask for and the heads' to confirm"), frappe.PermissionError)


@frappe.whitelist(methods=["GET"])
def overview() -> dict:
	_require()
	may_request = access.can_request()
	return {
		**access.requests(),
		"can_request": may_request,
		"hr": bool(set(frappe.get_roles()) & set(access.HR_ROLES)),
		"positions": [
			{"position": p, "group": group, "approval": access.approval_for(p), "label": _(approvals.APPROVALS[access.approval_for(p)][1])}
			for group, members in POSITIONS.items()
			if group not in access.OUTSIDE_GROUPS
			for p in members
			if access.can_request(p)
		]
		if may_request
		else [],
		"employees": frappe.get_list("Employee", filters={"status": "Active"}, fields=["name", "employee_name", "user_id", "department"], order_by="employee_name asc", limit=0)
		if may_request
		else [],
		"campuses": frappe.get_list("Campus", filters={"disabled": 0}, pluck="name", order_by="campus_name asc", limit=0),
		"units": frappe.get_list("Department", filters={"educore_unit_type": ("is", "set"), "disabled": 0}, pluck="name", order_by="lft asc", limit=0),
	}


@frappe.whitelist(methods=["GET"])
def held(employee: str) -> list[str]:
	"""The positions the employee's login holds now"""
	_require()
	return access._held(frappe.db.get_value("Employee", employee, "user_id"))


@frappe.whitelist(methods=["POST"])
def request(employee: str, position: str, action: str = access.GIVE, campuses=None, units=None, reason: str = "") -> dict:
	campuses = frappe.parse_json(campuses) if isinstance(campuses, str) and campuses.startswith("[") else campuses
	units = frappe.parse_json(units) if isinstance(units, str) and units.startswith("[") else units
	return {"name": access.request(employee, position, action, campuses, units, reason).name}


@frappe.whitelist(methods=["POST"])
def confirm(name: str) -> dict:
	return {"name": access.confirm(name).name}


@frappe.whitelist(methods=["POST"])
def reject(name: str, note: str) -> dict:
	return {"name": access.reject(name, note).name}


@frappe.whitelist(methods=["POST"])
def withdraw(name: str) -> dict:
	return {"name": access.withdraw(name).name}
