"""Emails and inbox notices for bookings and faults (educore.notifications)."""

import frappe
from frappe import _

from educore import notifications

SIGNED = _("Facilities")


def _when(doc) -> str:
	start, end = frappe.format(doc.starts_on, "Datetime")[:-3], frappe.format(doc.ends_on, "Datetime")[:-3]
	same_day = str(doc.starts_on)[:10] == str(doc.ends_on)[:10]
	return _("{0} to {1}").format(start, end[-5:] if same_day else end)


def _responsible(room: str | None) -> str | None:
	employee = frappe.db.get_value("Room", room, "educore_responsible") if room else None
	return frappe.db.get_value("Employee", employee, "user_id") if employee else None


def booked(doc):
	from educore.facilities import bookings

	if doc.status == bookings.WAITING:
		from educore.access import approvals

		for user in approvals.users_holding(bookings.APPROVAL):
			if user != doc.booked_by and doc.campus in bookings.campuses_of(user):
				notifications.post(user, _("Booking to approve: {0}").format(doc.resource_name), _("{0} for {1}, {2}.").format(doc.booker_name, doc.title, _when(doc)), "/bookings?tab=decide", doc)
	responsible = _responsible(doc.room)
	if responsible and responsible != doc.booked_by:
		notifications.post(
			responsible,
			_("{0} booked: {1}").format(doc.resource_name, _when(doc)),
			_("{0} for {1}{2}.").format(doc.organisation or doc.booker_name, doc.title, "" if doc.status == bookings.CONFIRMED else _(", waiting for approval")),
			"/bookings",
			doc,
		)


def decided(doc):
	from educore.facilities import bookings

	subject = {
		bookings.CONFIRMED: _("Your booking is approved: {0}"),
		bookings.REJECTED: _("Your booking is not approved: {0}"),
		bookings.CANCELLED: _("Your booking is cancelled: {0}"),
	}[doc.status].format(doc.resource_name)
	lines = [_("{0}, {1}: {2}.").format(doc.resource_name, _when(doc), doc.title)]
	if doc.decision_note:
		lines.append(doc.decision_note)
	notifications.email(doc.booked_by, subject, lines, "bookings?tab=mine", doc, SIGNED)


def _managers(campus: str) -> list[str]:
	from educore.facilities import bookings

	return bookings.managers(campus)


def fault_reported(doc):
	where = frappe.db.get_value("Room", doc.room, "room_name") if doc.room else doc.campus
	text = _("{0} reports at {1}: {2}").format(doc.reporter_name, where, doc.description)
	for user in set(_managers(doc.campus) + [u for u in [_responsible(doc.room)] if u]):
		if user != doc.reported_by:
			notifications.post(user, _("Fault reported: {0}").format(doc.title), text, "/maintenance?tab=campus", doc)


def fault_assigned(doc):
	if doc.technician_user:
		notifications.email(
			doc.technician_user,
			_("A fault for you to fix: {0}").format(doc.title),
			[
				_("{0}, {1}: {2}").format(doc.campus, frappe.db.get_value("Room", doc.room, "room_name") if doc.room else "", doc.description).replace(", :", ":"),
				_("Priority {0}: to be fixed by {1}.").format(_(doc.priority).lower(), frappe.format(doc.due_by, "Datetime")[:-3]),
			],
			"maintenance?tab=jobs",
			doc,
			SIGNED,
		)


def fault_done(doc):
	from educore.facilities import maintenance

	days = frappe.get_cached_doc(maintenance.SETTINGS).reopen_days or 7
	notifications.email(
		doc.reported_by,
		_("The fault you reported is fixed: {0}").format(doc.title),
		[doc.done_note, _("If it is not fixed, reopen it on EduCore within {0} days.").format(days)],
		"maintenance",
		doc,
		SIGNED,
	)


def fault_overdue(doc, users: list[str], further: bool = False):
	where = frappe.db.get_value("Room", doc.room, "room_name") if doc.room else doc.campus
	who = frappe.db.get_value("Employee", doc.technician, "employee_name") if doc.technician else (doc.contractor or _("no one yet"))
	lines = [
		_("{0}: {1}").format(where, doc.description),
		_("Priority {0}: it was to be fixed by {1}. Assigned to {2}.").format(_(doc.priority or "Normal").lower(), frappe.format(doc.due_by, "Datetime")[:-3], who),
	]
	if further:
		lines.append(_("The campus's Facilities Manager was told when it first became overdue."))
	for user in users:
		notifications.email(user, _("Fault overdue: {0}").format(doc.title), lines, "maintenance?tab=campus", doc, SIGNED)


def fault_reopened(doc):
	for user in set(_managers(doc.campus) + [u for u in [doc.technician_user] if u]):
		notifications.post(user, _("Fault reopened: {0}").format(doc.title), _("{0}: {1}").format(doc.reporter_name, doc.reopen_note), "/maintenance?tab=campus", doc)
