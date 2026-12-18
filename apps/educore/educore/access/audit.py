"""The access audit, for the Internal Auditor: who changed who may do what.

Read from what Frappe already keeps, so nothing can be left out by the person making the change:
- roles and positions: every change to a login's roles, its position (Role Profile) and whether it may sign in
  (the Version kept on each User);
- the approval matrix: every approval given to or taken from a position (the Version kept on Approval Matrix);
- View as: every time ICT viewed EduCore as someone, with the reason they gave (Activity Log, "Impersonate");
- student records: who opened which student's record, and which parts of it their role showed them (Student Record
  Access, educore.access.record_access);
- marks: every mark changed on a mark sheet after the lecturer submitted it, by whom, from what to what (the Version
  kept on each Mark Sheet). Moderation changes marks on purpose; the auditor checks the rest.

A change someone made to their own login is flagged: ICT can give itself roles, so the auditor looks there first.
Changes by the built-in Administrator account are the system's own set-up.
"""

import json

import frappe
from frappe import _
from frappe.utils import add_days, get_datetime, getdate, nowdate

#: who reads the access audit
#: the Internal Auditor position holds ERPNext's Auditor role (educore.access.roles)
AUDIT_ROLES = ("Auditor",)

ROLES, APPROVALS, VIEW_AS, RECORDS, MARKS = "Roles", "Approvals", "View as", "Student records", "Marks"
#: the mark sheet entry fields that carry a student's mark or result
MARK_FIELDS = {"ca_mark", "exam_mark", "absent", "final_mark", "grade", "result", "supp_exam_mark", "special_granted"}
#: roles every login has or that Frappe and ERPNext add and take away by themselves: not a decision anyone made
AUTOMATIC = {"All", "Guest", "Desk User", "Employee", "Employee Self Service"}


def require():
	if not set(frappe.get_roles()) & set(AUDIT_ROLES):
		frappe.throw(_("The access audit is the Internal Auditor's"), frappe.PermissionError)


def _names() -> dict[str, str]:
	cache = getattr(frappe.local, "educore_audit_names", None)
	if cache is None:
		cache = frappe.local.educore_audit_names = {u.name: u.full_name or u.name for u in frappe.get_all("User", fields=["name", "full_name"])}
	return cache


def _who(user: str | None) -> str:
	if user == "Administrator":
		return _("System set-up")
	return _names().get(user or "", user or "")


def _event(when, kind: str, by: str, whom: str | None, what: str, detail: str | None = None) -> dict:
	return {
		"at": str(when),
		"kind": kind,
		"by": by,
		"by_name": _who(by),
		"whom": whom,
		"whom_name": _who(whom) if whom else None,
		"what": what,
		"detail": detail,
		# someone changing their own access: the first thing an auditor looks at
		"own": bool(whom and by == whom and by != "Administrator"),
		"setup": by == "Administrator",
	}


def _versions(doctype: str, since: str) -> list:
	return frappe.get_all(
		"Version",
		filters={"ref_doctype": doctype, "creation": (">=", since)},
		fields=["docname", "owner", "creation", "data"],
		order_by="creation desc",
		limit=2000,
	)


def _role_changes(since: str) -> list[dict]:
	events = []
	for v in _versions("User", since):
		try:
			data = json.loads(v.data or "{}")
		except ValueError:
			continue
		added = sorted({row[1].get("role") for row in data.get("added") or [] if row[0] == "roles"} - AUTOMATIC - {None})
		removed = sorted({row[1].get("role") for row in data.get("removed") or [] if row[0] == "roles"} - AUTOMATIC - {None})
		# a role taken away and given back in the same save (Frappe rewrites the table) is no change
		added, removed = [r for r in added if r not in removed], [r for r in removed if r not in added]
		if added:
			events.append(_event(v.creation, ROLES, v.owner, v.docname, _("Roles given"), ", ".join(added)))
		if removed:
			events.append(_event(v.creation, ROLES, v.owner, v.docname, _("Roles taken away"), ", ".join(removed)))
		for field, old, new in data.get("changed") or []:
			if field == "role_profile_name" and (old or new):
				what = _("Position changed") if old and new else (_("Position given") if new else _("Position taken away"))
				events.append(_event(v.creation, ROLES, v.owner, v.docname, what, " → ".join(p for p in (old, new) if p)))
			elif field == "enabled":
				events.append(_event(v.creation, ROLES, v.owner, v.docname, _("Sign-in allowed") if new else _("Sign-in stopped")))
	return events


def _approval_changes(since: str) -> list[dict]:
	from educore.access.approvals import APPROVALS as KEYS

	def label(key):
		return KEYS[key][1] if key in KEYS else key

	events = []
	for v in _versions("Approval Matrix", since):
		try:
			data = json.loads(v.data or "{}")
		except ValueError:
			continue
		rows = lambda part: {(r[1].get("approval"), r[1].get("role")) for r in data.get(part) or [] if r[0] == "rights"}  # noqa: E731
		added, removed = rows("added"), rows("removed")
		for approval, role in sorted(added - removed):
			events.append(_event(v.creation, APPROVALS, v.owner, None, _("Approval given"), _("{0} to {1}").format(label(approval), role)))
		for approval, role in sorted(removed - added):
			events.append(_event(v.creation, APPROVALS, v.owner, None, _("Approval taken away"), _("{0} from {1}").format(label(approval), role)))
	return events


def _view_as(since: str) -> list[dict]:
	events = []
	for a in frappe.get_all(
		"Activity Log",
		filters={"operation": "Impersonate", "creation": (">=", since)},
		fields=["owner", "user", "subject", "creation"],
		order_by="creation desc",
		limit=2000,
	):
		reason = (a.subject or "").split(": ", 1)[1] if ": " in (a.subject or "") else a.subject
		events.append(_event(a.creation, VIEW_AS, a.owner, a.user, _("Viewed EduCore as them"), reason))
	return events


def _record_openings(since: str) -> list[dict]:
	events = []
	for a in frappe.get_all(
		"Student Record Access",
		filters={"viewed_at": (">=", since)},
		fields=["student", "student_name", "viewer", "viewed_at", "parts", "viewing_by"],
		order_by="viewed_at desc",
		limit=2000,
	):
		detail = f"{a.student_name} ({a.student})" + (f" · {a.parts}" if a.parts else "")
		if a.viewing_by:
			# ICT looking through someone's eyes: the auditor sees who really looked
			events.append({**_event(a.viewed_at, RECORDS, a.viewing_by, a.viewer, _("Opened a student record using View as"), detail), "own": False})
		else:
			events.append({**_event(a.viewed_at, RECORDS, a.viewer, None, _("Opened a student record"), detail)})
	return events


def _mark_changes(since: str) -> list[dict]:
	"""Marks changed on a sheet after it was submitted: the lecturer's submission is the record the rest is checked against"""
	events = []
	versions = _versions("Mark Sheet", since)
	sheets = {
		s.name: s
		for s in frappe.get_all(
			"Mark Sheet",
			filters={"name": ("in", list({v.docname for v in versions}) or [""])},
			fields=["name", "course", "student_group", "submitted_on"],
		)
	}
	codes = dict(frappe.get_all("Course", filters={"name": ("in", list({s.course for s in sheets.values()}) or [""])}, fields=["name", "educore_course_code"], as_list=True))
	students: dict[str, str] = {}
	for v in versions:
		sheet = sheets.get(v.docname)
		if not sheet or not sheet.submitted_on or get_datetime(v.creation) <= get_datetime(sheet.submitted_on):
			continue
		try:
			data = json.loads(v.data or "{}")
		except ValueError:
			continue
		for table, _idx, row_name, changes in data.get("row_changed") or []:
			if table != "entries":
				continue
			changed = [(f, old, new) for f, old, new in changes if f in MARK_FIELDS]
			if not changed:
				continue
			if row_name not in students:
				students[row_name] = frappe.db.get_value("Mark Sheet Entry", row_name, "student_name") or row_name
			what = "; ".join(f"{f.replace('_', ' ')} {'' if old is None else old} → {'' if new is None else new}" for f, old, new in changed)
			detail = f"{codes.get(sheet.course) or sheet.course} · {sheet.student_group} · {students[row_name]}: {what}"
			events.append(_event(v.creation, MARKS, v.owner, None, _("Marks changed after submission"), detail))
	return events


def events(since: str | None = None) -> dict:
	"""Every change of access since the date given (90 days back by default), newest first"""
	since = str(getdate(since)) if since else add_days(nowdate(), -90)
	rows = _role_changes(since) + _approval_changes(since) + _view_as(since) + _record_openings(since) + _mark_changes(since)
	rows.sort(key=lambda e: get_datetime(e["at"]), reverse=True)
	return {
		"since": since,
		"rows": rows,
		"kinds": [ROLES, APPROVALS, VIEW_AS, RECORDS, MARKS],
		"own": sum(1 for r in rows if r["own"]),
	}
