"""Staff leave and details for those who decide: each line manager their staff's applications; HR the
applications of staff without a manager, every application in its scope, changes to staff details and the
leave entitlements (educore.staff)."""

import json

import frappe
from frappe import _
from frappe.utils import get_fullname

from educore.staff import details, leave

FIELDS = [
	"name", "employee", "employee_name", "department", "leave_type", "from_date", "to_date", "half_day", "total_leave_days",
	"description", "status", "docstatus", "leave_approver", "posting_date", "educore_decision_note",
]


def _require():
	if not (leave.is_hr() or leave.manages()):
		frappe.throw(_("Staff leave is decided by line managers and HR"), frappe.PermissionError)


def _scope() -> list[str]:
	return leave.hr_scope()


def _row(a) -> dict:
	doc = frappe._dict(a)
	return {
		**a,
		"from_date": str(a.from_date),
		"to_date": str(a.to_date),
		"posting_date": str(a.posting_date) if a.posting_date else None,
		"status": leave.CANCELLED if a.docstatus == 2 else a.status,
		"approver_name": get_fullname(a.leave_approver) if a.leave_approver else _("Human Resources"),
		"can_decide": leave.can_decide(doc),
	}


@frappe.whitelist(methods=["GET"])
def queue() -> dict:
	_require()
	user = frappe.session.user
	from educore.staff import acting

	# theirs, and those of anyone they act for (educore.staff.acting)
	approvers = [user, *acting.acted_for(user)]
	mine = frappe.get_all("Leave Application", filters={"leave_approver": ("in", approvers), "docstatus": ("<", 2)}, fields=FIELDS, order_by="from_date desc", limit=200)
	rows = {a.name: a for a in mine}
	hr = leave.is_hr()
	if hr:
		scope = _scope() or [""]
		for a in frappe.get_all("Leave Application", filters={"employee": ("in", scope)}, fields=FIELDS, order_by="from_date desc", limit=500):
			rows.setdefault(a.name, a)
	out = sorted((_row(a) for a in rows.values()), key=lambda r: (r["status"] != leave.OPEN, r["from_date"]))
	return {
		"rows": out,
		"to_decide": sum(1 for r in out if r["can_decide"]),
		"is_hr": hr,
		"changes_waiting": frappe.db.count("Staff Detail Change", {"status": details.REQUESTED, "employee": ("in", _scope() or [""])}) if hr else 0,
	}


@frappe.whitelist(methods=["POST"])
def decide(name: str, approve: int | str, note: str | None = None) -> dict:
	_require()
	leave.decide(name, bool(int(approve)), note)
	return queue()


# --- HR: changes to staff details ---------------------------------------------------------------------


def _require_hr():
	if not leave.is_hr():
		frappe.throw(_("Changes to staff details are verified by HR"), frappe.PermissionError)


@frappe.whitelist(methods=["GET"])
def changes() -> dict:
	_require_hr()
	rows = frappe.get_all(
		"Staff Detail Change",
		filters={"employee": ("in", _scope() or [""])},
		fields=["name", "employee", "employee_name", "kind", "changes", "document", "status", "requested_on", "decided_by", "decided_on", "decision_note"],
		order_by="creation desc",
		limit=300,
	)
	me = leave.employee_of()
	return {
		"rows": [
			{
				**r,
				"changes": json.loads(r.changes or "{}"),
				"requested_on": str(r.requested_on) if r.requested_on else None,
				"decided_on": str(r.decided_on) if r.decided_on else None,
				"decided_by_name": get_fullname(r.decided_by) if r.decided_by else None,
				"can_decide": r.status == details.REQUESTED and r.employee != me,
			}
			for r in rows
		]
	}


@frappe.whitelist(methods=["POST"])
def decide_change(name: str, approve: int | str, note: str | None = None) -> dict:
	_require_hr()
	if name and frappe.db.get_value("Staff Detail Change", name, "employee") not in _scope():
		frappe.throw(_("This staff member is not on your campus"), frappe.PermissionError)
	details.decide(name, bool(int(approve)), note)
	return changes()


@frappe.whitelist(methods=["GET"])
def change_document(name: str):
	_require_hr()
	doc = frappe.get_doc("Staff Detail Change", name)
	if doc.employee not in _scope() or not doc.document:
		frappe.throw(_("No document"), frappe.DoesNotExistError)
	file = frappe.get_doc("File", {"file_url": doc.document})
	frappe.local.response.filename = file.file_name
	frappe.local.response.filecontent = file.get_content()
	frappe.local.response.type = "download"


# --- HR: the leave entitlements -----------------------------------------------------------------------


@frappe.whitelist(methods=["GET"])
def settings() -> dict:
	_require_hr()
	s = frappe.get_cached_doc("Staff Leave Settings")
	return {
		"types": [
			{"leave_type": t, "setting": setting, "days": leave.entitlement(t), "minimum": minimum, "cycle_years": years, "calendar_days": bool(every_day)}
			for t, (minimum, setting, years, every_day, _unpaid, _only) in leave.TYPES.items()
			if setting
		],
		"can_edit": "HR Manager" in frappe.get_roles(),
		"modified": str(s.modified) if s.modified else None,
		# leave given per event rather than per year (educore.staff.leave.PER_EVENT)
		"per_event": {t: leave.per_event(t) for t in leave.PER_EVENT},
	}


@frappe.whitelist(methods=["POST"])
def save_settings(values: dict | str) -> dict:
	if not {"HR Manager"} & set(frappe.get_roles()):
		frappe.throw(_("The HR Manager sets the leave entitlements"), frappe.PermissionError)
	values = frappe.parse_json(values) if isinstance(values, str) else values
	doc = frappe.get_doc("Staff Leave Settings")
	for _t, (_m, setting, *_r) in leave.TYPES.items():
		if setting and setting in (values or {}):
			doc.set(setting, values[setting])
	# per_event: {leave type: given per event}; stored as its opposite (by calendar year)
	for leave_type, on in ((values or {}).get("per_event") or {}).items():
		if leave_type in leave.PER_EVENT:
			doc.set(leave.PER_EVENT[leave_type], 0 if on in (1, "1", True, "true") else 1)
	doc.save(ignore_permissions=True)
	return settings()


# --- HR: annual leave carried over (Labour Act s23(5)) --------------------------------------------------


def _carried_row(a) -> dict:
	return {
		"name": a.name,
		"employee": a.employee,
		"employee_name": a.employee_name,
		"carried": a.unused_leaves,
		"left": leave.carried_left(a),
		"until": str(a.educore_carry_until),
		"extended": bool(a.educore_carry_extended),
		"agreement": bool(a.educore_carry_agreement),
		"warned_on": str(a.educore_carry_warned_on) if a.educore_carry_warned_on else None,
		"can_extend": not a.educore_carry_extended
		and frappe.db.get_value("Employee", a.employee, "user_id") != frappe.session.user,
	}


@frappe.whitelist(methods=["GET"])
def carried() -> dict:
	"""Staff with annual leave carried from their last cycle, still to be taken"""
	_require_hr()
	scope = set(_scope())
	return {"rows": [_carried_row(a) for a in leave.carried() if a.employee in scope]}


@frappe.whitelist(methods=["POST"])
def extend_carry(name: str) -> dict:
	"""Six months instead of four, on the staff member's signed agreement (multipart, as "file")"""
	_require_hr()
	if frappe.db.get_value("Leave Allocation", name, "employee") not in _scope():
		frappe.throw(_("Not in your scope"), frappe.PermissionError)
	upload = frappe.request.files.get("file") if frappe.request and frappe.request.files else None
	leave.extend_carry(name, (upload.stream.read(), upload.filename) if upload and upload.filename else None)
	return carried()


@frappe.whitelist(methods=["GET"])
def carry_agreement(name: str):
	_require_hr()
	doc = frappe.get_doc("Leave Allocation", name)
	if doc.employee not in _scope() or not doc.educore_carry_agreement:
		frappe.throw(_("No document"), frappe.DoesNotExistError)
	file = frappe.get_doc("File", {"file_url": doc.educore_carry_agreement})
	frappe.local.response.filename = file.file_name
	frappe.local.response.filecontent = file.get_content()
	frappe.local.response.type = "download"
