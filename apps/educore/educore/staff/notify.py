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
	_deliver(user, subject, _body(_first(user), lines, "my-hr"), doc)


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
	_deliver(user, subject, _body(_first(user), lines, "my-hr"), doc)
