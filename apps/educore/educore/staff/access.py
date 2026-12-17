"""Staff access: who holds which position, asked for by HR and confirmed by the side of the university it belongs to,
and closed when a member of staff leaves.

- HR (or, where Institution Settings allow, the head of the staff member's unit, for academic positions) asks for a
  position and its scope (campuses, faculties or departments) for an employee, or for a position to be removed.
- The request is confirmed by the holder of the approval for that kind of position: the Registrar for academic,
  teaching and student-services positions ("access_academic"), the Bursar for finance positions ("access_finance"),
  the executive for every other staff position ("access_other"). Nobody confirms their own request or a request
  for their own login. Confirming applies it: the login is made if the employee has none, the position is given
  or removed, and the scope written as User Permissions.
- ERPNext disables a login as soon as HR marks the employee as having left. On the relieving date (plus the
  university's grace days) EduCore also removes every position, so the login cannot come back with them; a lecturer's record is marked Left (educore.academics.lecturers). Whoever keeps the approval matrix is
  told of any approval the leaver was the last to hold.
"""

import frappe
from frappe import _
from frappe.utils import add_days, cint, getdate, now_datetime, nowdate

from educore.access import approvals
from educore.access.roles import POSITIONS, all_positions

DOCTYPE = "Staff Access Request"
REQUESTED, APPLIED, REJECTED, WITHDRAWN = "Requested", "Applied", "Rejected", "Withdrawn"
GIVE, REMOVE = "Give", "Remove"
HR_ROLES = ("HR Manager", "HR User")
HEAD_ROLES = ("Head of Department", "Dean", "Campus Director")
#: positions confirmed by the Registrar: the academic side and student services
ACADEMIC_GROUPS = ("Academic administration", "Teaching", "Student services")
ACADEMIC_LEADERSHIP = ("Campus Director", "Dean", "Head of Department")
FINANCE_GROUPS = ("Finance",)
#: not staff positions: students, applicants, guardians, sponsors and external examiners have their own ways in
OUTSIDE_GROUPS = ("Students and outside users",)


def _has(roles, user: str | None = None) -> bool:
	return bool(set(frappe.get_roles(user)) & set(roles))


def _group(position: str) -> str | None:
	return next((group for group, members in POSITIONS.items() if position in members), None)


def staff_positions() -> list[str]:
	return [p for group, members in POSITIONS.items() if group not in OUTSIDE_GROUPS for p in members]


def approval_for(position: str) -> str:
	group = _group(position)
	if not group or group in OUTSIDE_GROUPS:
		frappe.throw(_("{0} is not a staff position").format(position))
	if group in FINANCE_GROUPS:
		return "access_finance"
	if group in ACADEMIC_GROUPS or position in ACADEMIC_LEADERSHIP:
		return "access_academic"
	return "access_other"


def _heads_may_request() -> bool:
	"""On unless the university turned it off (a new setting has no saved value until someone saves it)"""
	saved = frappe.db.sql("select value from tabSingles where doctype = 'Institution Settings' and field = 'heads_request_access'")
	saved = saved[0][0] if saved else None
	return saved is None or cint(saved) == 1


def can_request(position: str | None = None) -> bool:
	if _has(HR_ROLES):
		return True
	if not (_has(HEAD_ROLES) and _heads_may_request()):
		return False
	return position is None or approval_for(position) == "access_academic"


def _lines(value) -> list[str]:
	if isinstance(value, (list, tuple)):
		items = value
	else:
		items = (value or "").splitlines()
	return [str(v).strip() for v in items if str(v).strip()]


def _clean_scope(campuses, units) -> tuple[list[str], list[str]]:
	campuses, units = _lines(campuses), _lines(units)
	for c in campuses:
		if not frappe.db.exists("Campus", c):
			frappe.throw(_("{0} is not a campus").format(c))
	for u in units:
		if not frappe.db.exists("Department", u):
			frappe.throw(_("{0} is not a faculty or department").format(u))
	if not _has(HR_ROLES):
		# a head asks only within their own units and campuses
		mine = set(frappe.get_list("Department", pluck="name", limit=0))
		if not units or set(units) - mine:
			frappe.throw(_("Choose your own faculty or department"), frappe.PermissionError)
		reachable = set(frappe.get_list("Campus", pluck="name", limit=0))
		if set(campuses) - reachable:
			frappe.throw(_("Choose your own campuses"), frappe.PermissionError)
	return campuses, units


def request(employee: str, position: str, action: str = GIVE, campuses=None, units=None, reason: str = ""):
	if action not in (GIVE, REMOVE):
		frappe.throw(_("Give or remove a position"))
	if position not in staff_positions():
		frappe.throw(_("{0} is not a staff position").format(position))
	if not can_request(position):
		frappe.throw(_("Staff access is asked for by HR or the head of the unit"), frappe.PermissionError)
	emp = frappe.db.get_value("Employee", employee, ["name", "employee_name", "user_id", "status"], as_dict=True)
	if not emp:
		frappe.throw(_("Choose the member of staff"))
	if emp.status == "Left":
		frappe.throw(_("{0} has left").format(emp.employee_name))
	reason = (reason or "").strip()
	if not reason:
		frappe.throw(_("Say why"))
	held = _held(emp.user_id)
	if action == GIVE and position in held:
		frappe.throw(_("{0} already holds {1}").format(emp.employee_name, position))
	if action == REMOVE and position not in held:
		frappe.throw(_("{0} does not hold {1}").format(emp.employee_name, position))
	if emp.user_id == frappe.session.user:
		frappe.throw(_("Someone else asks for your own access"), frappe.PermissionError)
	campuses, units = _clean_scope(campuses, units) if action == GIVE else ([], [])
	if frappe.db.exists(DOCTYPE, {"employee": employee, "position": position, "status": REQUESTED}):
		frappe.throw(_("{0} is already asked for {1}").format(position, emp.employee_name))
	doc = frappe.get_doc(
		{
			"doctype": DOCTYPE,
			"employee": employee,
			"employee_name": emp.employee_name,
			"user": emp.user_id,
			"action": action,
			"position": position,
			"campuses": "\n".join(campuses),
			"units": "\n".join(units),
			"reason": reason,
			"status": REQUESTED,
			"approval": approval_for(position),
			"requested_by": frappe.session.user,
			"requested_on": now_datetime(),
		}
	)
	doc.flags.educore_write = True
	doc.insert(ignore_permissions=True)
	from educore import notifications

	for user in approvals.users_holding(doc.approval):
		if user not in (frappe.session.user, emp.user_id):
			notifications.post(user, _("Staff access to confirm: {0} for {1}").format(position, emp.employee_name), reason, "/staff-access", doc)
	return doc


def _held(user: str | None) -> list[str]:
	if not user:
		return []
	return frappe.get_all("User Role Profile", filters={"parent": user, "parenttype": "User"}, pluck="role_profile")


def _decidable(name: str):
	doc = frappe.get_doc(DOCTYPE, name)
	approvals.require(doc.approval, _("You may not confirm this position"))
	if doc.status != REQUESTED:
		frappe.throw(_("This request is not waiting for a decision"))
	if frappe.session.user in (doc.requested_by, doc.user):
		frappe.throw(_("Someone else confirms this request"), frappe.PermissionError)
	return doc


def confirm(name: str):
	doc = _decidable(name)
	user = _apply(doc)
	doc.flags.educore_write = True
	doc.update({"status": APPLIED, "user": user, "decided_by": frappe.session.user, "decided_on": now_datetime()})
	doc.save(ignore_permissions=True)
	_tell(doc, _("applied"))
	return doc


def reject(name: str, note: str):
	note = (note or "").strip()
	if not note:
		frappe.throw(_("Say why"))
	doc = _decidable(name)
	doc.flags.educore_write = True
	doc.update({"status": REJECTED, "decided_by": frappe.session.user, "decided_on": now_datetime(), "note": note})
	doc.save(ignore_permissions=True)
	_tell(doc, _("not confirmed"), note)
	return doc


def withdraw(name: str):
	doc = frappe.get_doc(DOCTYPE, name)
	if doc.requested_by != frappe.session.user or doc.status != REQUESTED:
		frappe.throw(_("Only your own request, while it waits, can be withdrawn"))
	doc.flags.educore_write = True
	doc.status = WITHDRAWN
	doc.save(ignore_permissions=True)
	return doc


def _tell(doc, outcome: str, detail: str = ""):
	from educore import notifications

	notifications.post(doc.requested_by, _("{0} for {1}: {2}").format(doc.position, doc.employee_name, outcome), detail, "/staff-access", doc)


def _login_for(employee: str) -> str:
	"""The employee's login, made from their work email where they have none"""
	emp = frappe.get_doc("Employee", employee)
	if emp.user_id:
		return emp.user_id
	email = emp.company_email or emp.prefered_email or emp.personal_email
	if not email:
		frappe.throw(_("{0} has no email address for a login: HR adds their work email first").format(emp.employee_name))
	if not frappe.db.exists("User", email):
		user = frappe.new_doc("User")
		user.update({"email": email, "first_name": emp.first_name, "last_name": emp.last_name, "send_welcome_email": 1})
		user.insert(ignore_permissions=True)
	frappe.db.set_value("Employee", employee, "user_id", email)
	return email


def _permit(user: str, doctype: str, value: str | None):
	if value and not frappe.db.exists("User Permission", {"user": user, "allow": doctype, "for_value": value}):
		frappe.get_doc({"doctype": "User Permission", "user": user, "allow": doctype, "for_value": value, "apply_to_all_doctypes": 1}).insert(
			ignore_permissions=True
		)


def _apply(doc) -> str:
	user = _login_for(doc.employee) if doc.action == GIVE else doc.user
	login = frappe.get_doc("User", user)
	if doc.action == GIVE:
		if doc.position not in [r.role_profile for r in login.role_profiles]:
			login.append("role_profiles", {"role_profile": doc.position})
		login.enabled = 1
	else:
		login.role_profiles = [r for r in login.role_profiles if r.role_profile != doc.position]
		# the roles only that position gave go with it; those another of their positions gives stay
		kept = {role for r in login.role_profiles for role in all_positions().get(r.role_profile, ())}
		gone = set(all_positions().get(doc.position, ())) - kept
		login.roles = [r for r in login.roles if r.role not in gone]
	login.save(ignore_permissions=True)
	if doc.action == GIVE:
		for campus in _lines(doc.campuses):
			_permit(user, "Campus", campus)
			_permit(user, "Branch", frappe.db.get_value("Campus", campus, "branch"))
		for unit in _lines(doc.units):
			_permit(user, "Department", unit)
	from educore.academics import lecturers

	lecturers.sync_user(user)
	return user


def requests() -> dict:
	roles = set(frappe.get_roles())
	mine_only = not (roles & {*HR_ROLES, "Auditor"}) and not any(approvals.can(k) for k in ("access_academic", "access_finance", "access_other"))
	filters = {"requested_by": frappe.session.user} if mine_only else {}
	rows = frappe.get_all(
		DOCTYPE,
		filters=filters,
		fields=["name", "employee", "employee_name", "user", "action", "position", "campuses", "units", "reason", "status", "approval", "requested_by", "requested_on", "decided_by", "decided_on", "note"],
		order_by="requested_on desc",
		limit=500,
	)
	me = frappe.session.user
	for r in rows:
		r["requested_by_name"] = frappe.utils.get_fullname(r.requested_by)
		r["can_decide"] = r.status == REQUESTED and approvals.can(r.approval) and me not in (r.requested_by, r.user)
		r["mine"] = r.requested_by == me
	return {"rows": rows}


def waiting() -> int:
	return sum(1 for r in requests()["rows"] if r["can_decide"])


# --- leavers ----------------------------------------------------------------------------------------------


def _grace() -> int:
	return cint(frappe.db.get_single_value("Institution Settings", "leaver_login_grace_days"))


def close_leavers():
	"""Daily: the logins of staff past their relieving date (and the university's grace days) are closed"""
	cutoff = add_days(nowdate(), -_grace())
	for emp in frappe.get_all("Employee", filters={"status": "Left", "relieving_date": ("<=", cutoff), "user_id": ("is", "set")}, fields=["name", "user_id"]):
		if _still_open(emp.user_id):
			close(emp.name)


def _still_open(user: str) -> bool:
	"""ERPNext disables the login when HR marks someone as having left; the positions stay unless EduCore removes them"""
	return bool(frappe.db.get_value("User", user, "enabled") or _held(user))


def on_employee_update(doc, method=None):
	"""Employee on_update: marked Left with a relieving date already past (grace included): close the login now"""
	if doc.status == "Left" and doc.user_id and doc.relieving_date and getdate(doc.relieving_date) <= getdate(add_days(nowdate(), -_grace())):
		if _still_open(doc.user_id):
			close(doc.name)


def close(employee: str) -> list[str]:
	"""Disables the leaver's login and removes every position; returns the approvals nobody else now holds"""
	emp = frappe.db.get_value("Employee", employee, ["name", "employee_name", "user_id"], as_dict=True)
	user = emp.user_id
	held = approvals.mine(user)
	orphaned = [key for key in held if not [u for u in approvals.users_holding(key) if u != user]]
	login = frappe.get_doc("User", user)
	positions = [r.role_profile for r in login.role_profiles]
	login.role_profiles = []
	login.roles = []
	login.enabled = 0
	login.save(ignore_permissions=True)
	from educore.academics import lecturers

	lecturers.sync_user(user)
	frappe.get_doc("Employee", employee).add_comment(
		"Info", _("Login {0} closed on leaving; positions removed: {1}").format(user, ", ".join(positions) or _("none"))
	)
	if orphaned:
		from educore import notifications

		labels = ", ".join(_(approvals.APPROVALS[k][1]) for k in orphaned)
		keepers = {k: approvals.keepers(k) for k in orphaned}
		told = set()
		for key in orphaned:
			for keeper in frappe.get_all("Has Role", filters={"role": ("in", keepers[key]), "parenttype": "User"}, pluck="parent", distinct=True):
				if keeper in told or not frappe.db.get_value("User", keeper, "enabled"):
					continue
				told.add(keeper)
				notifications.post(
					keeper,
					_("No one holds an approval any more: {0}").format(labels),
					_("{0} has left and was the last to hold it. Choose who gives it on the approval matrix.").format(emp.employee_name),
					"/approval-matrix",
				)
	return orphaned
