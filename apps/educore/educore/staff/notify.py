"""Emails to staff about their leave and their details (queued through Frappe's Email Queue, on the record's
timeline; without an outgoing email account, a note on the timeline instead: educore.admissions.notify._deliver)."""

import frappe
from frappe import _
from frappe.utils import escape_html, formatdate, get_fullname

from educore.academics.notify import app_url
from educore.admissions.notify import _deliver, university


def _body(first_name: str, paragraphs: list[str], page: str) -> str:
	body = f"<p>{escape_html(_('Dear {0},').format(first_name))}</p>"
	body += "".join(f"<p>{escape_html(p)}</p>" for p in paragraphs)
	body += f'<p><a href="{app_url(page)}">{_("Open EduCore")}</a></p>'
	return body + f"<p>{_('Human Resources')}<br>{escape_html(university())}</p>"


def _first(user: str) -> str:
	return frappe.db.get_value("User", user, "first_name") or get_fullname(user)


def _period(doc) -> str:
	if str(doc.from_date) == str(doc.to_date):
		return formatdate(doc.from_date, "d MMMM yyyy")
	return _("{0} to {1}").format(formatdate(doc.from_date, "d MMMM yyyy"), formatdate(doc.to_date, "d MMMM yyyy"))


def leave_applied(doc):
	"""To the line manager who decides (HR decides without one, from its queue)"""
	if not doc.leave_approver:
		return
	subject = _("Leave to decide: {0}").format(doc.employee_name)
	body = _body(
		_first(doc.leave_approver),
		[_("{0} applies for {1}, {2} ({3} days).").format(doc.employee_name, _(doc.leave_type).lower(), _period(doc), doc.total_leave_days)],
		"staff-leave",
	)
	_deliver(doc.leave_approver, subject, body, doc)


def leave_decided(doc):
	user = frappe.db.get_value("Employee", doc.employee, "user_id")
	if not user:
		return
	approved = doc.status == "Approved"
	subject = _("Your leave is approved") if approved else _("Your leave is not approved")
	lines = [
		(_("Your {0}, {1}, is approved.") if approved else _("Your {0}, {1}, is not approved.")).format(_(doc.leave_type).lower(), _period(doc))
	]
	if doc.get("educore_decision_note"):
		lines.append(doc.educore_decision_note)
	_deliver(user, subject, _body(_first(user), lines, "my-hr"), doc, formal=True)


def change_decided(doc):
	user = frappe.db.get_value("Employee", doc.employee, "user_id")
	if not user:
		return
	approved = doc.status == "Approved"
	what = _(doc.kind).lower()
	subject = _("Your {0} change is made").format(what) if approved else _("Your {0} change is not made").format(what)
	lines = [_("HR has verified your new {0} details.").format(what) if approved else _("HR could not verify your new {0} details.").format(what)]
	if doc.decision_note:
		lines.append(doc.decision_note)
	_deliver(user, subject, _body(_first(user), lines, "my-hr"), doc, formal=True)


def _month(doc) -> str:
	return formatdate(doc.period, "MMMM yyyy")


def payroll_submitted(doc):
	"""To everyone who may approve payroll (not the person who prepared it)"""
	from educore.access import approvals
	from educore.staff.payroll import APPROVAL

	roles = [r for r in approvals.holders(APPROVAL) if r != approvals.ALWAYS]
	users = frappe.get_all(
		"Has Role", filters={"role": ("in", roles), "parenttype": "User"}, pluck="parent", distinct=True
	)
	subject = _("Payroll to approve: {0}").format(_month(doc))
	for user in users:
		if user == doc.prepared_by or not frappe.db.get_value("User", user, "enabled"):
			continue
		lines = [_("{0} has prepared the payroll for {1}: {2} staff, net pay N${3}.").format(get_fullname(doc.prepared_by), _month(doc), doc.staff_count, frappe.format(doc.total_net, {"fieldtype": "Float", "precision": 2}))]
		_deliver(user, subject, _body(_first(user), lines, "payroll"), doc)


def payroll_decided(doc):
	approved = doc.status == "Approved"
	subject = (_("Payroll approved: {0}") if approved else _("Payroll returned: {0}")).format(_month(doc))
	lines = [
		_("{0} has approved the payroll for {1}. The payslips are released and the bank payment list is ready.").format(get_fullname(doc.decided_by), _month(doc))
		if approved
		else _("{0} has returned the payroll for {1} for correction.").format(get_fullname(doc.decided_by), _month(doc))
	]
	if doc.decision_note:
		lines.append(doc.decision_note)
	_deliver(doc.prepared_by, subject, _body(_first(doc.prepared_by), lines, "payroll"), doc)


def carried_leave_warning(employee: str, days: float, until):
	"""The written warning before carried annual leave lapses: to the staff member and their line manager"""
	from educore.staff.leave import approver

	doc = frappe.get_doc("Employee", employee)
	when = formatdate(until, "d MMMM yyyy")
	if doc.user_id:
		lines = [
			_("You have {0} days of annual leave carried from your last leave cycle. Take them by {1}, or they lapse.").format(frappe.utils.flt(days), when),
			_("Agree a date with your line manager and apply on My HR."),
		]
		_deliver(doc.user_id, _("Your carried leave lapses on {0}").format(when), _body(_first(doc.user_id), lines, "my-hr"), doc, formal=True)  # Labour Act s23(5)
	manager = approver(employee)
	if manager:
		lines = [
			_("{0} has {1} days of annual leave carried from their last leave cycle, to be taken by {2}. Days not taken by then lapse.").format(doc.employee_name, frappe.utils.flt(days), when),
			_("Please agree with them when they take it."),
		]
		_deliver(manager, _("Carried leave to schedule: {0}").format(doc.employee_name), _body(_first(manager), lines, "staff-leave"), doc)


def _salary(doc) -> str:
	total = frappe.utils.flt(doc.basic) + sum(frappe.utils.flt(doc.get(f)) for f in ("housing_allowance", "transport_allowance", "other_allowance"))
	return "N$" + frappe.format(frappe.utils.flt(total, 2), {"fieldtype": "Float", "precision": 2})


def salary_change_asked(doc):
	"""To everyone who may approve the salary change: not the person who asked, nor the staff member it is for"""
	from educore.access import approvals
	from educore.staff.payroll import SALARY_APPROVAL

	own = frappe.db.get_value("Employee", doc.employee, "user_id")
	subject = _("Salary change to approve: {0}").format(doc.employee_name)
	when = formatdate(doc.from_date, "d MMMM yyyy")
	for user in approvals.users_holding(SALARY_APPROVAL):
		if user in (doc.requested_by, own):
			continue
		lines = [_("{0} asks to change {1}'s salary to {2} a month from {3}.").format(get_fullname(doc.requested_by), doc.employee_name, _salary(doc), when)]
		if doc.note:
			lines.append(doc.note)
		_deliver(user, subject, _body(_first(user), lines, "payroll"), doc)


def salary_change_decided(doc):
	approved = doc.status == "Approved"
	subject = (_("Salary change approved: {0}") if approved else _("Salary change declined: {0}")).format(doc.employee_name)
	when = formatdate(doc.from_date, "d MMMM yyyy")
	lines = [
		(_("{0} approved the change to {1}'s salary from {2}.") if approved else _("{0} declined the change to {1}'s salary from {2}.")).format(
			get_fullname(doc.decided_by), doc.employee_name, when
		)
	]
	if doc.decision_note:
		lines.append(doc.decision_note)
	_deliver(doc.requested_by, subject, _body(_first(doc.requested_by), lines, "payroll"), doc)
