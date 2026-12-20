"""Maintenance requests: a fault in a room or with an asset, reported by anyone, fixed by a technician or contractor.

- Staff and students report a fault on a campus, in a room or with an asset, with a photo if they have one. The
  campus's Facilities Managers and the room's responsible person are told.
- The Facilities Manager sets the priority (urgent, high, normal, low) and assigns it to a member of staff (the
  technician, told by email) or an outside contractor. It is to be fixed within the priority's hours from when it
  was reported (Facilities Settings); one past that is overdue.
- The technician (or for a contractor's job, the Facilities Manager) marks it done with what was done; the
  reporter is told and may reopen it within the settings' days, saying why.
- A reporter withdraws a fault not yet assigned.
- Hours count as working hours (the working days and hours in Facilities Settings, on the staff holiday list's
  working days) or round the clock, as the university sets; default working hours, 08:00 to 17:00.
- A fault past its target is escalated by the hourly check: the campus's Facilities Managers are emailed, and
  after the second interval (Facilities Settings, escalate_after times the target, default 2) their line managers.
- An assigned fault may be put on hold (waiting for parts or a contractor), with the reason: the clock stops, and
  the target moves on by the time it was held.
- A reopened fault has a new target, counted from when it was reopened.
"""

import frappe
from frappe import _
from frappe.utils import add_to_date, cint, flt, get_datetime, get_fullname, now_datetime

from educore.facilities import bookings

SETTINGS = "Facilities Settings"
REPORTED, ASSIGNED, DONE, WITHDRAWN, ON_HOLD = "Reported", "Assigned", "Done", "Withdrawn", "On hold"
WORKING_HOURS, ALL_HOURS = "Working hours", "All hours"
#: Facilities Settings: a default written once where the site has none
CLOCK_DEFAULTS = {"fault_clock": WORKING_HOURS, "work_day_starts": "08:00:00", "work_day_ends": "17:00:00", "escalate_after": 2}
PRIORITIES = ("Urgent", "High", "Normal", "Low")
OPEN = (REPORTED, ASSIGNED)


def hire_item() -> str | None:
	"""The service item outside hire is invoiced with, made once ERPNext is set up (its item groups and units exist)"""
	if frappe.db.exists("Item", bookings.HIRE_ITEM):
		return bookings.HIRE_ITEM
	group = "Services" if frappe.db.exists("Item Group", "Services") else frappe.db.get_value("Item Group", {"is_group": 0})
	uom = next((u for u in ("Hour", "Nos", "Unit") if frappe.db.exists("UOM", u)), None)
	if not group or not uom:
		return None  # a fresh site before ERPNext's setup: made when the first hire is invoiced
	frappe.get_doc(
		{"doctype": "Item", "item_code": bookings.HIRE_ITEM, "item_name": "Hire of university facilities", "item_group": group, "stock_uom": uom, "is_stock_item": 0}
	).insert(ignore_permissions=True)
	return bookings.HIRE_ITEM


def ensure_defaults():
	doc = frappe.get_single(SETTINGS)
	changed = False
	if not doc.hire_item and (item := hire_item()):
		doc.hire_item, changed = item, True
	for field, value in (("urgent_hours", 4), ("high_hours", 24), ("normal_hours", 72), ("low_hours", 336), ("reopen_days", 7)):
		if not cint(doc.get(field)):
			doc.set(field, value)
			changed = True
	for field, value in CLOCK_DEFAULTS.items():
		if not doc.get(field):
			doc.set(field, value)
			changed = True
	if changed:
		doc.flags.ignore_permissions = True
		doc.save()


def validate_settings(doc):
	hours = [cint(doc.get(f"{p.lower()}_hours")) for p in PRIORITIES]
	if any(h <= 0 for h in hours) or hours != sorted(hours):
		frappe.throw(_("Each priority is fixed within more hours than the one above it"))
	if cint(doc.reopen_days) < 1:
		frappe.throw(_("Allow at least a day to reopen"))
	if doc.get("fault_clock") == WORKING_HOURS and doc.get("work_day_starts") and doc.get("work_day_ends"):
		from frappe.utils import get_time

		if get_time(doc.work_day_ends) <= get_time(doc.work_day_starts):
			frappe.throw(_("The working day ends after it starts"))
	if doc.get("escalate_after") is not None and flt(doc.escalate_after) and flt(doc.escalate_after) <= 1:
		frappe.throw(_("Escalate further after more than once the target"))


def hours_for(priority: str) -> int:
	return cint(frappe.get_cached_doc(SETTINGS).get(f"{priority.lower()}_hours")) or 72


def _setting(field: str):
	return frappe.get_cached_doc(SETTINGS).get(field) or CLOCK_DEFAULTS[field]


def add_hours(start, hours: float):
	"""start plus the hours, as the university counts them (working hours or round the clock)"""
	if _setting("fault_clock") == ALL_HOURS:
		return add_to_date(get_datetime(start), hours=hours)
	from educore.institution import working_time

	return working_time.add_working_hours(start, hours, _setting("work_day_starts"), _setting("work_day_ends"))


def hours_between(start, end) -> float:
	if _setting("fault_clock") == ALL_HOURS:
		return max((get_datetime(end) - get_datetime(start)).total_seconds() / 3600, 0)
	from educore.institution import working_time

	return working_time.working_hours_between(start, end, _setting("work_day_starts"), _setting("work_day_ends"))


def _due(doc, since=None):
	return add_hours(since or doc.creation or now_datetime(), hours_for(doc.priority or "Normal"))


def report(values: dict, photo: tuple[bytes, str] | None = None, priority: str | None = None):
	user = frappe.session.user
	campus = values.get("campus")
	if not campus or not frappe.db.exists("Campus", campus):
		frappe.throw(_("Choose the campus"))
	room = values.get("room") or None
	if room and frappe.db.get_value("Room", room, "campus") != campus:
		frappe.throw(_("The room is not on {0}").format(campus))
	asset = values.get("asset") or None
	title = (values.get("title") or "").strip()
	description = (values.get("description") or "").strip()
	if not title or not description:
		frappe.throw(_("Say what the fault is and where"))
	doc = frappe.get_doc(
		{
			"doctype": "Maintenance Request", "campus": campus, "room": room, "asset": asset, "title": title, "description": description,
			"reported_by": user, "reporter_name": get_fullname(user),
			"reporter_kind": "Student" if frappe.db.exists("Student", {"user": user}) else "Staff",
			"status": REPORTED, "priority": priority if priority in PRIORITIES else "Normal",
		}
	)
	doc.flags.ignore_permissions = True
	doc.insert()
	doc.db_set("due_by", _due(doc))
	if photo:
		content, filename = photo
		if not filename.lower().endswith((".jpg", ".jpeg", ".png")):
			frappe.throw(_("The photo is a JPG or PNG"))
		if len(content) > 5 * 1024 * 1024:
			frappe.throw(_("The photo is larger than 5 MB"))
		f = frappe.get_doc(
			{"doctype": "File", "file_name": filename, "content": content, "is_private": 1, "attached_to_doctype": doc.doctype, "attached_to_name": doc.name, "attached_to_field": "photo"}
		).insert(ignore_permissions=True)
		doc.db_set("photo", f.file_url)
	from educore.facilities import notify

	notify.fault_reported(doc)
	return doc


def is_manager(doc, user: str | None = None) -> bool:
	return bookings.manages(doc.campus, user)


def can_see(doc, user: str | None = None) -> bool:
	user = user or frappe.session.user
	return user in (doc.reported_by, doc.technician_user) or is_manager(doc, user) or _responsible_user(doc.room) == user


def _responsible_user(room: str | None) -> str | None:
	employee = frappe.db.get_value("Room", room, "educore_responsible") if room else None
	return frappe.db.get_value("Employee", employee, "user_id") if employee else None


def assign(name: str, priority: str, technician: str | None = None, contractor: str | None = None):
	doc = frappe.get_doc("Maintenance Request", name)
	if not is_manager(doc):
		frappe.throw(_("Faults are assigned by the campus's Facilities Manager"), frappe.PermissionError)
	if doc.status not in OPEN:
		frappe.throw(_("This fault is {0}").format(_(doc.status).lower()))
	if priority not in PRIORITIES:
		frappe.throw(_("Choose the priority"))
	if bool(technician) == bool(contractor):
		frappe.throw(_("Assign it to a member of staff or to a contractor"))
	if technician:
		user = frappe.db.get_value("Employee", {"name": technician, "status": "Active"}, "user_id")
		if not user:
			frappe.throw(_("The technician needs a login to see the job"))
		doc.technician, doc.technician_user, doc.contractor = technician, user, None
	else:
		if not frappe.db.exists("Supplier", contractor):
			frappe.throw(_("No such contractor"))
		doc.technician = doc.technician_user = None
		doc.contractor = contractor
	doc.priority = priority
	doc.due_by = _due(doc)
	doc.status, doc.assigned_by, doc.assigned_on = ASSIGNED, frappe.session.user, now_datetime()
	doc.flags.ignore_permissions = True
	doc.save()
	from educore.facilities import notify

	notify.fault_assigned(doc)
	return doc


def done(name: str, note: str):
	doc = frappe.get_doc("Maintenance Request", name)
	user = frappe.session.user
	if user != doc.technician_user and not is_manager(doc, user):
		frappe.throw(_("Marked done by the technician or the Facilities Manager"), frappe.PermissionError)
	if doc.status != ASSIGNED:
		frappe.throw(_("Only an assigned fault is marked done"))
	note = (note or "").strip()
	if not note:
		frappe.throw(_("Say what was done"))
	doc.status, doc.done_on, doc.done_note = DONE, now_datetime(), note
	doc.flags.ignore_permissions = True
	doc.save()
	from educore.facilities import notify

	notify.fault_done(doc)
	return doc


def can_reopen(doc, user: str | None = None) -> bool:
	user = user or frappe.session.user
	if doc.status != DONE or doc.reported_by != user or not doc.done_on:
		return False
	return now_datetime() <= add_to_date(get_datetime(doc.done_on), days=cint(frappe.get_cached_doc(SETTINGS).reopen_days) or 7)


def reopen(name: str, note: str):
	doc = frappe.get_doc("Maintenance Request", name)
	if not can_reopen(doc):
		frappe.throw(_("Only the reporter reopens a fixed fault, within {0} days").format(cint(frappe.get_cached_doc(SETTINGS).reopen_days) or 7), frappe.PermissionError)
	note = (note or "").strip()
	if not note:
		frappe.throw(_("Say what is still wrong"))
	doc.status = ASSIGNED
	doc.reopened = cint(doc.reopened) + 1
	doc.reopen_note, doc.done_on = note, None
	# a new target from now, and escalated afresh
	doc.due_by, doc.escalated = _due(doc, now_datetime()), 0
	doc.flags.ignore_permissions = True
	doc.save()
	from educore.facilities import notify

	notify.fault_reopened(doc)
	return doc


def withdraw(name: str):
	doc = frappe.get_doc("Maintenance Request", name)
	if doc.reported_by != frappe.session.user or doc.status != REPORTED:
		frappe.throw(_("Only the reporter withdraws a fault not yet assigned"), frappe.PermissionError)
	doc.status = WITHDRAWN
	doc.flags.ignore_permissions = True
	doc.save()
	return doc


def overdue(doc) -> bool:
	return doc.status in OPEN and bool(doc.due_by) and get_datetime(doc.due_by) < now_datetime()


def can_hold(doc, user: str | None = None) -> bool:
	user = user or frappe.session.user
	return user == doc.technician_user or is_manager(doc, user)


def hold(name: str, reason: str):
	"""Waiting for parts or a contractor: the clock stops"""
	doc = frappe.get_doc("Maintenance Request", name)
	if not can_hold(doc):
		frappe.throw(_("Put on hold by the technician or the Facilities Manager"), frappe.PermissionError)
	if doc.status != ASSIGNED:
		frappe.throw(_("Only an assigned fault is put on hold"))
	reason = (reason or "").strip()
	if not reason:
		frappe.throw(_("Say what it waits for"))
	doc.status, doc.hold_reason, doc.held_since = ON_HOLD, reason, now_datetime()
	doc.flags.ignore_permissions = True
	doc.save()
	return doc


def resume(name: str):
	"""Back to work: the target moves on by the time it was held"""
	doc = frappe.get_doc("Maintenance Request", name)
	if not can_hold(doc):
		frappe.throw(_("Taken off hold by the technician or the Facilities Manager"), frappe.PermissionError)
	if doc.status != ON_HOLD:
		frappe.throw(_("This fault is not on hold"))
	if doc.due_by and doc.held_since:
		left = hours_between(doc.held_since, doc.due_by)
		doc.due_by = add_hours(now_datetime(), left) if left > 0 else now_datetime()
	doc.status, doc.held_since = ASSIGNED, None
	doc.flags.ignore_permissions = True
	doc.save()
	return doc


def _line_managers(users: list[str]) -> list[str]:
	out = []
	for user in users:
		boss = frappe.db.get_value("Employee", {"user_id": user, "status": "Active"}, "reports_to")
		boss_user = frappe.db.get_value("Employee", boss, "user_id") if boss else None
		if boss_user and boss_user not in out and boss_user not in users:
			out.append(boss_user)
	return out


def escalate():
	"""Hourly: a fault past its target is sent to the campus's Facilities Managers; past the second interval
	(escalate_after times the target) to their line managers"""
	from educore.facilities import notify

	factor = flt(_setting("escalate_after")) or 2
	for row in frappe.get_all(
		"Maintenance Request",
		filters={"status": ("in", OPEN), "due_by": ("<", now_datetime()), "escalated": ("<", 2)},
		fields=["name", "campus", "priority", "due_by", "escalated"],
		limit=500,
	):
		managers = bookings.managers(row.campus)
		level = cint(row.escalated)
		if level < 1:
			notify.fault_overdue(frappe.get_doc("Maintenance Request", row.name), managers)
			level = 1
		second = add_hours(row.due_by, hours_for(row.priority or "Normal") * (factor - 1))
		if level < 2 and get_datetime(second) < now_datetime():
			notify.fault_overdue(frappe.get_doc("Maintenance Request", row.name), _line_managers(managers), further=True)
			level = 2
		frappe.db.set_value("Maintenance Request", row.name, "escalated", level, update_modified=False)
