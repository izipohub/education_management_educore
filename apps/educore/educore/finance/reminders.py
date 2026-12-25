"""Fee reminders: students are emailed before an instalment falls due and while fees stay overdue.

Each university sets its own rules (Institution Settings > Fee reminders): how many days ahead the reminder that an
instalment is coming goes (0 sends none), how many days apart overdue reminders go, and how many overdue reminders an
instalment gets at most; or no reminders at all. What is due comes from the instalments still to pay
(educore.finance.instalments.due), so a payment or a sponsor's credit note stops the reminders at once.

Every reminder sent is kept (Fee Reminder), so each goes once and the fees office sees who was reminded when. The
email goes like any other notice to the student (educore.admissions.notify._deliver): by email, in the student's
EduCore inbox, and noted on the invoice's timeline.
"""

import frappe
from frappe import _
from frappe.utils import (
	add_days,
	escape_html,
	flt,
	fmt_money,
	getdate,
	now_datetime,
	nowdate,
)

from educore.finance import instalments
from educore.institution import rules

DUE_SOON = "Due soon"
OVERDUE = "Overdue"


def settings() -> dict:
	return {
		"off": rules.on("fee_reminders_off"),
		"days_before": int(rules.number("fee_reminder_days_before")),
		"every_days": max(int(rules.number("fee_reminder_every_days")), 1),
		"most": int(rules.number("fee_reminder_most")),
	}


def _students() -> list[str]:
	return frappe.get_all(
		"Sales Invoice",
		filters={
			"docstatus": 1,
			"is_return": 0,
			"outstanding_amount": (">", 0),
			"student": ("is", "set"),
		},
		pluck="student",
		distinct=True,
	)


def _sent(student: str) -> dict[tuple, list]:
	"""(invoice, due date, kind): when each reminder already went"""
	out: dict[tuple, list] = {}
	for r in frappe.get_all(
		"Fee Reminder",
		filters={"student": student},
		fields=["invoice", "due_date", "kind", "sent_on"],
		order_by="sent_on asc",
	):
		out.setdefault((r.invoice, str(r.due_date), r.kind), []).append(getdate(r.sent_on))
	return out


def to_send(student: str, rule: dict, today=None) -> list[dict]:
	"""The reminders this student is owed today, by the university's rules"""
	today = getdate(today or nowdate())
	sent = _sent(student)
	out = []
	for row in instalments.due(student)["instalments"]:
		due = getdate(row["due_date"])
		key = (row["invoice"], str(due))
		if due >= today:
			if (
				rule["days_before"] > 0
				and due <= getdate(add_days(today, rule["days_before"]))
				and not sent.get((*key, DUE_SOON))
			):
				out.append({**row, "kind": DUE_SOON})
			continue
		before = sent.get((*key, OVERDUE), [])
		if len(before) >= rule["most"]:
			continue
		if before and (today - before[-1]).days < rule["every_days"]:
			continue
		out.append({**row, "kind": OVERDUE})
	return out


def _body(first_name: str, rows: list[dict], currency: str) -> tuple[str, str]:
	from educore.academics.notify import app_url
	from educore.admissions.notify import university

	overdue = [r for r in rows if r["kind"] == OVERDUE]
	lines = "".join(
		f"<li>{escape_html(fmt_money(r['left'], currency=currency))}, "
		f"{_('due {0}').format(frappe.utils.formatdate(r['due_date'], 'dd MMMM yyyy'))}</li>"
		for r in rows
	)
	if overdue:
		subject = _("Your fees are overdue")
		lead = _("These fees are past their due date:")
		ask = _(
			"Please pay them, or speak to the fees office about a payment arrangement, so that holds on your record do not start."
		)
	else:
		subject = _("Your next fees instalment is due soon")
		lead = _("Your next fees instalment is coming up:")
		ask = _(
			"You can pay at the fees office, by bank transfer with your student number as the reference, or online in EduCore."
		)
	body = (
		f"<p>{_('Dear {0},').format(escape_html(first_name))}</p><p>{lead}</p><ul>{lines}</ul><p>{ask}</p>"
		f'<p><a href="{app_url("my-studies/fees")}">{_("See your fee statement")}</a></p>'
		f"<p>{_('Fees office')}<br>{escape_html(university())}</p>"
	)
	return subject, body


def remind(student: str, rule: dict | None = None, today=None) -> int:
	"""Send the student one email with every reminder owed today; returns how many instalments it covered"""
	from educore.academics.notify import _recipient
	from educore.admissions.notify import _deliver

	rule = rule or settings()
	rows = to_send(student, rule, today)
	if not rows:
		return 0
	recipient, first_name = _recipient(student)
	if not recipient:
		return 0
	invoice = frappe.get_doc("Sales Invoice", rows[0]["invoice"])
	subject, body = _body(first_name, rows, invoice.currency)
	_deliver(
		recipient,
		subject,
		body,
		invoice,
		formal=any(r["kind"] == OVERDUE for r in rows),
	)
	now = now_datetime()
	for r in rows:
		frappe.get_doc(
			{
				"doctype": "Fee Reminder",
				"student": student,
				"invoice": r["invoice"],
				"due_date": r["due_date"],
				"kind": r["kind"],
				"amount": flt(r["left"], 2),
				"sent_on": now,
			}
		).insert(ignore_permissions=True)
	return len(rows)


def daily():
	"""Each morning: the reminders owed by the university's rules"""
	rule = settings()
	if rule["off"]:
		return
	for student in _students():
		try:
			remind(student, rule)
			frappe.db.commit()
		except Exception:
			frappe.db.rollback()
			frappe.log_error(title=f"Fee reminder for {student}")
