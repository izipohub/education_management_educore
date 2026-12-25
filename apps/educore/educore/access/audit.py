"""The access audit, for the Internal Auditor: who changed who may do what.

Read from what Frappe already keeps, so nothing can be left out by the person making the change:
- roles and positions: every change to a login's roles, its positions (Role Profile) and whether it may sign in
  (the Version kept on each User);
- scope: every campus or faculty a login was given or had taken away (User Permission created, and deleted as kept
  in Deleted Document); a login left with no campus sees every campus, and the line says so;
- the approval matrix: every approval given to or taken from a position (the Version kept on Approval Matrix);
- View as: every time ICT viewed EduCore as someone, with the reason they gave (Activity Log, "Impersonate");
- student records: who opened which student's record, and which parts of it their role showed them (Student Record
  Access, educore.access.record_access);
- marks: every mark changed on a mark sheet after the lecturer submitted it, by whom, from what to what (the Version
  kept on each Mark Sheet). Moderation changes marks on purpose; the auditor checks the rest.
- connections and sign-in: every connected system added or changed, every API key and signing secret issued, and
  every change to the university's sign-in (the Version on Integration Endpoint, and the notes written when keys,
  secrets and sign-in are changed: educore.api.v1.integrations, educore.access.sign_in).

The whole audit can be downloaded as CSV (export_csv), ending with the SHA-256 of its rows so a copy handed on can be
checked against a fresh download.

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

ROLES, SCOPE, APPROVALS, VIEW_AS, RECORDS, MARKS = "Roles", "Scope", "Approvals", "View as", "Student records", "Marks"
CONNECTIONS = "Connections and sign-in"
#: the notes written when access to EduCore from outside changes (keys, secrets, sign-in)
CONNECTION_DOCTYPES = ("Integration Endpoint", "Social Login Key", "Institution Settings")
#: each source is read up to this many rows; past it the auditor narrows the dates
LIMIT = 2000
#: the scope a User Permission gives (educore.access.scope)
SCOPED = ("Campus", "Department")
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


def _cut(rows: list) -> list:
	"""A source read to its limit: noted, so the auditor is told to narrow the dates"""
	if len(rows) >= LIMIT:
		frappe.local.educore_audit_cut = True
	return rows


def _versions(doctype: str, since: str) -> list:
	return _cut(
		frappe.get_all(
			"Version",
			filters={"ref_doctype": doctype, "creation": (">=", since)},
			fields=["docname", "owner", "creation", "data"],
			order_by="creation desc",
			limit=LIMIT,
		)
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
		# positions: the User's role_profiles table (several at once), and the older single field below
		given = {row[1].get("role_profile") for row in data.get("added") or [] if row[0] == "role_profiles"} - {None}
		taken = {row[1].get("role_profile") for row in data.get("removed") or [] if row[0] == "role_profiles"} - {None}
		for position in sorted(given - taken):
			events.append(_event(v.creation, ROLES, v.owner, v.docname, _("Position given"), position))
		for position in sorted(taken - given):
			events.append(_event(v.creation, ROLES, v.owner, v.docname, _("Position taken away"), position))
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


def _scope_changes(since: str) -> list[dict]:
	"""Campuses and faculties given or taken away; with none left, a login sees the whole university"""
	events = []
	for p in _cut(
		frappe.get_all(
			"User Permission",
			filters={"allow": ("in", SCOPED), "creation": (">=", since)},
			fields=["user", "allow", "for_value", "owner", "creation"],
			order_by="creation desc",
			limit=LIMIT,
		)
	):
		events.append(_event(p.creation, SCOPE, p.owner, p.user, _("Scope narrowed to {0}").format(_(p.allow).lower()), p.for_value))
	for d in _cut(
		frappe.get_all(
			"Deleted Document",
			filters={"deleted_doctype": "User Permission", "creation": (">=", since)},
			fields=["owner", "creation", "data"],
			order_by="creation desc",
			limit=LIMIT,
		)
	):
		try:
			data = json.loads(d.data or "{}")
		except ValueError:
			continue
		if data.get("allow") not in SCOPED:
			continue
		left = frappe.db.count("User Permission", {"user": data.get("user"), "allow": data["allow"]})
		what = _("Scope taken away: now every {0}").format(_(data["allow"]).lower()) if not left else _("Scope taken away")
		events.append(_event(d.creation, SCOPE, d.owner, data.get("user"), what, data.get("for_value")))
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
	for a in _cut(
		frappe.get_all(
			"Activity Log",
			filters={"operation": "Impersonate", "creation": (">=", since)},
			fields=["owner", "user", "subject", "creation"],
			order_by="creation desc",
			limit=LIMIT,
		)
	):
		reason = (a.subject or "").split(": ", 1)[1] if ": " in (a.subject or "") else a.subject
		events.append(_event(a.creation, VIEW_AS, a.owner, a.user, _("Viewed EduCore as them"), reason))
	return events


def _record_openings(since: str) -> list[dict]:
	events = []
	for a in _cut(
		frappe.get_all(
			"Student Record Access",
			filters={"viewed_at": (">=", since)},
			fields=["student", "student_name", "viewer", "viewed_at", "parts", "viewing_by"],
			order_by="viewed_at desc",
			limit=LIMIT,
		)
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


def _connection_changes(since: str) -> list[dict]:
	events = []
	for v in _versions("Integration Endpoint", since):
		try:
			data = json.loads(v.data or "{}")
		except ValueError:
			continue
		changed = [c[0] for c in data.get("changed") or []]
		if changed:
			events.append(_event(v.creation, CONNECTIONS, v.owner, None, _("Connected system changed"), _("{0}: {1}").format(v.docname, ", ".join(changed))))
	for c in _cut(
		frappe.get_all(
			"Comment",
			filters={"reference_doctype": ("in", CONNECTION_DOCTYPES), "comment_type": "Info", "creation": (">=", since)},
			fields=["reference_doctype", "reference_name", "owner", "creation", "content"],
			order_by="creation desc",
			limit=LIMIT,
		)
	):
		events.append(_event(c.creation, CONNECTIONS, c.owner, None, frappe.utils.strip_html(c.content or "")[:140], c.reference_name))
	return events


def note(doctype: str, name: str, what: str):
	"""A change to access from outside (a key, a secret, sign-in), written where the audit reads it"""
	frappe.get_doc(
		{"doctype": "Comment", "comment_type": "Info", "reference_doctype": doctype, "reference_name": name, "content": what}
	).insert(ignore_permissions=True)


def export_csv(since: str | None = None) -> tuple[str, bytes]:
	"""The audit since the date as CSV, its last row the SHA-256 of the rows above it"""
	import csv
	import hashlib
	import io

	from educore.api.v1.export import safe_text

	got = events(since)
	out = io.StringIO()
	w = csv.writer(out, lineterminator="\r\n")
	w.writerow([_("When"), _("Kind"), _("By"), _("By (name)"), _("Whom"), _("Whom (name)"), _("What"), _("Detail"), _("Own access")])
	for r in got["rows"]:
		w.writerow([safe_text(str(x)) if x is not None else "" for x in (r["at"], r["kind"], r["by"], r["by_name"], r["whom"], r["whom_name"], r["what"], r["detail"], _("Yes") if r["own"] else "")])
	body = out.getvalue()
	digest = hashlib.sha256(body.encode()).hexdigest()
	tail = io.StringIO()
	csv.writer(tail, lineterminator="\r\n").writerow([_("SHA-256 of the rows above"), digest, _("From {0}").format(got["since"]), _("Made {0} by {1}").format(frappe.utils.now(), frappe.session.user)])
	return f"Access audit from {got['since']}.csv", ("\ufeff" + body + tail.getvalue()).encode()


def events(since: str | None = None) -> dict:
	"""Every change of access since the date given (90 days back by default), newest first"""
	since = str(getdate(since)) if since else add_days(nowdate(), -90)
	frappe.local.educore_audit_cut = False
	rows = (
		_role_changes(since)
		+ _scope_changes(since)
		+ _approval_changes(since)
		+ _view_as(since)
		+ _record_openings(since)
		+ _mark_changes(since)
		+ _connection_changes(since)
	)
	rows.sort(key=lambda e: get_datetime(e["at"]), reverse=True)
	return {
		"since": since,
		"rows": rows,
		"kinds": [ROLES, SCOPE, APPROVALS, VIEW_AS, RECORDS, MARKS, CONNECTIONS],
		"own": sum(1 for r in rows if r["own"]),
		# a source read to its limit: some changes are not shown; a later date shows them all
		"cut": bool(getattr(frappe.local, "educore_audit_cut", False)),
	}
