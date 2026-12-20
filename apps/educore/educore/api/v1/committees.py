"""The university's committees (educore.institution.committees): staff read them; the Registrar's office sets up
committees and members; each committee's secretary records its meetings and resolutions."""

import frappe
from frappe import _
from frappe.utils import cint, getdate, nowdate

from educore.institution import committees as com

KINDS = ("Council", "Senate", "Senate committee", "Faculty board", "Examination board", "Disciplinary", "Appeals", "Management", "Other")
ROLES = ("Chair", "Deputy chair", "Secretary", "Ex officio member", "Member", "Student representative", "External member")


def _require():
	if not set(frappe.get_roles()) & {"University Staff"}:
		frappe.throw(_("Committees are for staff"), frappe.PermissionError)


def _require_keep():
	if not com.can_keep():
		frappe.throw(_("Committees and their members are set up by the Registrar's office"), frappe.PermissionError)


def _require_record(committee: str):
	if not com.can_record(committee):
		frappe.throw(_("{0}'s meetings and resolutions are recorded by its secretary or the Registrar's office").format(committee), frappe.PermissionError)


def _faculty(department: str | None) -> str | None:
	return (department or "").rsplit(" - ", 1)[0] or None


def _who(members, role) -> str | None:
	return next((m.member_name for m in members if m.role == role), None)


@frappe.whitelist(methods=["GET"])
def committees() -> dict:
	_require()
	today = nowdate()
	rows = []
	for c in frappe.get_all("Committee", fields=["name", "kind", "faculty", "active"], order_by="committee_name asc"):
		current = com.members(c.name)
		upcoming = frappe.get_all(
			"Committee Meeting",
			filters={"committee": c.name, "meeting_date": (">=", today), "status": "Scheduled"},
			fields=["meeting_date"],
			order_by="meeting_date asc",
			limit=1,
		)
		rows.append(
			{
				"name": c.name,
				"kind": c.kind,
				"faculty": _faculty(c.faculty),
				"active": bool(c.active),
				"chair": _who(current, com.CHAIR),
				"secretary": _who(current, com.SECRETARY),
				"members": len(current),
				"next_meeting": str(upcoming[0].meeting_date) if upcoming else None,
				"resolutions": frappe.db.count("Committee Resolution", {"committee": c.name, "status": ("!=", com.RESCINDED)}),
			}
		)
	return {"rows": rows, "can_edit": com.can_keep(), "secretary_of": com.secretary_of()}


def _subject(r) -> dict | None:
	if not r.reference_doctype or not r.reference_name:
		return None
	subject = {"doctype": r.reference_doctype, "name": r.reference_name}
	if r.reference_doctype == "Curriculum Version":
		subject["programme"] = frappe.db.get_value("Curriculum Version", r.reference_name, "programme")
	return subject


@frappe.whitelist(methods=["GET"])
def committee(name: str) -> dict:
	_require()
	doc = frappe.get_doc("Committee", name)
	today = getdate(nowdate())
	meetings = frappe.get_all(
		"Committee Meeting",
		filters={"committee": name},
		fields=["name", "meeting_date", "status", "venue", "notes", "quorate", "minutes", "minutes_status", "minutes_confirmed_at"],
		order_by="meeting_date desc",
	)
	readable = com.can_read(name)
	for m in meetings:
		m["attendance"] = (
			frappe.get_all("Committee Attendance", filters={"parent": m.name, "parenttype": "Committee Meeting"}, fields=["member_name", "user", "member_role", "attendance"], order_by="idx")
			if readable
			else []
		)
		m["present"] = sum(1 for a in m["attendance"] if a.attendance == "Present")
		m["quorum"] = com.quorum(name, m.meeting_date)
	if not readable:
		meetings = [{**m, "notes": None, "minutes": None} for m in meetings]
	resolutions = frappe.get_all(
		"Committee Resolution",
		filters={"committee": name} if readable else {"name": ("is", "not set")},
		fields=["name", "reference", "resolved_on", "title", "decision", "meeting", "reference_doctype", "reference_name", "status", "rescinded_on", "rescinded_reason"],
		order_by="resolved_on desc, reference desc",
	)
	return {
		"name": doc.name,
		"kind": doc.kind,
		"faculty": doc.faculty,
		"faculty_name": _faculty(doc.faculty),
		"active": bool(doc.active),
		"terms_of_reference": doc.terms_of_reference,
		"members": [
			{
				"name": m.name,
				"member_name": m.member_name,
				"user": m.user,
				"role": m.role,
				"from_date": str(m.from_date) if m.from_date else None,
				"until": str(m.until) if m.until else None,
				"in_office": com.in_office(m, today),
			}
			for m in sorted(doc.members, key=lambda m: (ROLES.index(m.role) if m.role in ROLES else 99, m.member_name))
		],
		"meetings": [{**m, "meeting_date": str(m.meeting_date)} for m in meetings],
		"quorum": com.quorum(doc.name),
		"own_quorum": cint(doc.get("quorum")) or None,
		"resolutions": [
			{
				"name": r.name,
				"reference": r.reference,
				"resolved_on": str(r.resolved_on),
				"title": r.title,
				"decision": r.decision,
				"meeting": r.meeting,
				"subject": _subject(r),
				"status": r.status or com.IN_FORCE,
				"rescinded_on": str(r.rescinded_on) if r.rescinded_on else None,
				"rescinded_reason": r.rescinded_reason,
			}
			for r in resolutions
		],
		"kinds": list(KINDS),
		"roles": list(ROLES),
		"can_edit": com.can_keep(),
		"can_record": com.can_record(name),
		# a disciplinary or appeals committee: its notes and resolutions are for its members
		"confidential": not readable,
	}


@frappe.whitelist(methods=["GET"])
def faculties() -> list[dict]:
	_require()
	return [
		{"value": d.name, "label": _faculty(d.name)}
		for d in frappe.get_all("Department", filters={"educore_unit_type": ("in", ("Faculty", "School"))}, fields=["name"], order_by="name asc")
	]


@frappe.whitelist(methods=["GET"])
def staff(query: str | None = None) -> list[dict]:
	"""Staff accounts to pick a member from"""
	_require_keep()
	users = frappe.get_all(
		"Has Role", filters={"role": "University Staff", "parenttype": "User"}, pluck="parent", distinct=True
	)
	rows = frappe.get_all(
		"User",
		filters={"name": ("in", users or [""]), "enabled": 1},
		fields=["name", "full_name"],
		order_by="full_name asc",
	)
	q = (query or "").strip().lower()
	return [{"value": u.name, "label": u.full_name or u.name} for u in rows if not q or q in (u.full_name or "").lower() or q in u.name]


@frappe.whitelist(methods=["POST"])
def save_committee(name: str | None = None, committee_name: str | None = None, kind: str = "Other", faculty: str | None = None,
				   active: bool | int | str = True, terms_of_reference: str | None = None, members: list | str | None = None, quorum: int | str | None = None) -> dict:
	"""A committee, new or changed, with its members (the whole list)"""
	_require_keep()
	if kind not in KINDS:
		frappe.throw(_("Choose the kind of committee from the list"))
	if name:
		doc = frappe.get_doc("Committee", name)
	else:
		if not (committee_name or "").strip():
			frappe.throw(_("Name the committee"))
		doc = frappe.new_doc("Committee")
		doc.committee_name = committee_name.strip()
	doc.kind = kind
	doc.faculty = faculty or None
	doc.active = 1 if frappe.parse_json(active) else 0
	doc.terms_of_reference = (terms_of_reference or "").strip() or None
	if quorum is not None:
		if cint(quorum) < 0:
			frappe.throw(_("The quorum is a number of members"))
		doc.quorum = cint(quorum) or None
	if members is not None:
		# the whole list: a member's row changed or added; one no longer serving has their term ended, not removed,
		# so the committee's past membership stays on record
		given = frappe.parse_json(members) or []
		kept = {m.get("name") for m in given if m.get("name")}
		if any(row.name not in kept for row in doc.members):
			frappe.throw(_("End a member's term instead of removing them"))
		rows = {row.name: row for row in doc.members}
		for m in given:
			if m.get("role") not in ROLES:
				frappe.throw(_("Choose each member's role from the list"))
			values = {
				"member_name": (m.get("member_name") or "").strip(),
				"user": m.get("user") or None,
				"role": m["role"],
				"from_date": m.get("from_date") or None,
				"until": m.get("until") or None,
			}
			if m.get("name") in rows:
				rows[m["name"]].update(values)
			else:
				doc.append("members", values)
	doc.flags.ignore_permissions = True
	doc.save()
	frappe.clear_document_cache("Committee", doc.name)
	return committee(doc.name)


@frappe.whitelist(methods=["POST"])
def save_meeting(committee_name: str, name: str | None = None, meeting_date: str | None = None, status: str = com.SCHEDULED,
				 venue: str | None = None, notes: str | None = None) -> dict:
	_require()
	_require_record(committee_name)
	if status not in (com.SCHEDULED, com.HELD, com.CANCELLED):
		frappe.throw(_("Choose the meeting's status from the list"))
	if not meeting_date:
		frappe.throw(_("Give the date of the meeting"))
	if status == com.HELD and getdate(meeting_date) > getdate(nowdate()):
		frappe.throw(_("A meeting in the future has not been held yet"))
	doc = frappe.get_doc("Committee Meeting", name) if name else frappe.new_doc("Committee Meeting")
	if name and doc.committee != committee_name:
		frappe.throw(_("{0} is not a meeting of {1}").format(name, committee_name))
	before = (str(doc.meeting_date or ""), doc.venue, doc.status) if name else None
	doc.update({"committee": committee_name, "meeting_date": meeting_date, "status": status, "venue": (venue or "").strip() or None, "notes": (notes or "").strip() or None})
	if not name:
		doc.recorded_by = frappe.session.user
	doc.flags.ignore_permissions = True
	doc.save()
	if status in (com.SCHEDULED, com.CANCELLED) and getdate(meeting_date) >= getdate(nowdate()):
		now = (str(getdate(meeting_date)), doc.venue, doc.status)
		if before != now and not (before is None and status == com.CANCELLED):
			_tell_members(doc, changed=before is not None)
	return committee(committee_name)


def _tell_members(doc, changed: bool):
	"""The members in office hear of a meeting called, moved or cancelled"""
	from educore import notifications
	from educore.academics.notify import date

	when = date(doc.meeting_date) + (f", {doc.venue}" if doc.venue else "")
	if doc.status == com.CANCELLED:
		subject, line = _("Meeting cancelled: {0}").format(doc.committee), _("The meeting of {0} on {1} is cancelled.").format(doc.committee, when)
	elif changed:
		subject, line = _("Meeting changed: {0}").format(doc.committee), _("The meeting of {0} is now on {1}.").format(doc.committee, when)
	else:
		subject, line = _("Meeting: {0}").format(doc.committee), _("{0} meets on {1}.").format(doc.committee, when)
	for m in com.members(doc.committee, doc.meeting_date):
		if m.user and m.user != frappe.session.user:
			notifications.email(m.user, subject, [line], f"committees/{doc.committee}", doc, _("Secretary, {0}").format(doc.committee))


@frappe.whitelist(methods=["POST"])
def save_resolution(committee_name: str, reference: str, resolved_on: str, title: str, decision: str | None = None,
					meeting: str | None = None, name: str | None = None) -> dict:
	"""A resolution of the committee, new or corrected (one another record cites keeps what it is about)"""
	_require()
	_require_record(committee_name)
	if not (title or "").strip():
		frappe.throw(_("Give the resolution a title"))
	if meeting and frappe.db.get_value("Committee Meeting", meeting, "committee") != committee_name:
		frappe.throw(_("{0} is not a meeting of {1}").format(meeting, committee_name))
	if meeting:
		held = frappe.db.get_value("Committee Meeting", meeting, ["status", "quorate", "meeting_date"], as_dict=True)
		if held.status != com.HELD:
			frappe.throw(_("A resolution is of a meeting that was held"))
		recorded = frappe.db.count("Committee Attendance", {"parent": meeting, "parenttype": "Committee Meeting"})
		if recorded and not held.quorate:
			frappe.throw(_("The meeting of {0} had no quorum: it could not resolve").format(frappe.format(held.meeting_date, "Date")))
	if name:
		doc = frappe.get_doc("Committee Resolution", name)
		if doc.committee != committee_name:
			frappe.throw(_("{0} is not a resolution of {1}").format(name, committee_name))
		if not reference or getdate(resolved_on) > getdate(nowdate()):
			frappe.throw(_("Give the reference and a date not in the future"))
		# a resolution another record rests on keeps its words: a new resolution corrects it
		if com.cited(doc.name) and (reference.strip(), title.strip(), (decision or "").strip() or None, str(getdate(resolved_on))) != (
			doc.reference, doc.title, doc.decision, str(getdate(doc.resolved_on))
		):
			frappe.throw(_("Resolution {0} is cited by another record: record a new resolution that corrects it").format(doc.reference))
		if reference.strip() != doc.reference and frappe.db.exists("Committee Resolution", {"committee": committee_name, "reference": reference.strip(), "name": ("!=", doc.name)}):
			frappe.throw(_("Resolution {0} is recorded already").format(reference.strip()))
		doc.update({"reference": reference.strip(), "resolved_on": resolved_on, "title": title.strip(), "decision": (decision or "").strip() or None, "meeting": meeting or None})
		doc.save(ignore_permissions=True)
	else:
		if frappe.db.exists("Committee Resolution", {"committee": committee_name, "reference": (reference or "").strip()}):
			frappe.throw(_("Resolution {0} is recorded already").format(reference.strip()))
		new = com.resolution(committee_name, reference, resolved_on, title.strip(), decision=(decision or "").strip() or None)
		if meeting:
			frappe.db.set_value("Committee Resolution", new, "meeting", meeting)
	return committee(committee_name)


@frappe.whitelist(methods=["POST"])
def rescind_resolution(name: str, reason: str) -> dict:
	"""A resolution set aside (recorded in error, or rescinded by the committee): kept in the register, marked
	Rescinded, no longer offered to cite. One another record cites stays in force: a new resolution changes it."""
	_require()
	doc = frappe.get_doc("Committee Resolution", name)
	_require_record(doc.committee)
	if not (reason or "").strip():
		frappe.throw(_("Say why it is rescinded"))
	if doc.reference_name or frappe.db.exists("Policy Version", {"resolution": name}):
		frappe.throw(_("Resolution {0} is cited by {1}; record a new resolution that changes it").format(doc.reference, doc.reference_name or _("a policy")))
	doc.update({"status": com.RESCINDED, "rescinded_on": nowdate(), "rescinded_reason": reason.strip()})
	doc.save(ignore_permissions=True)
	return committee(doc.committee)


@frappe.whitelist(methods=["GET"])
def resolutions(committee_name: str) -> list[dict]:
	"""A committee's resolutions, to cite one"""
	_require()
	if not com.can_read(committee_name):
		return []
	return [
		{"value": r.name, "label": f"{r.reference} · {r.title}", "resolved_on": str(r.resolved_on)}
		for r in frappe.get_all(
			"Committee Resolution", filters={"committee": committee_name, "status": ("!=", com.RESCINDED)}, fields=["name", "reference", "title", "resolved_on"], order_by="resolved_on desc"
		)
	]


@frappe.whitelist(methods=["GET"])
def names() -> list[str]:
	"""The active committees, to choose an approving body"""
	if frappe.session.user == "Guest":
		frappe.throw(_("Sign in"), frappe.PermissionError)
	return frappe.get_all("Committee", filters={"active": 1}, pluck="name", order_by="committee_name asc")


@frappe.whitelist(methods=["POST"])
def save_attendance(meeting: str, rows: str | list) -> dict:
	"""Who was at a meeting that was held (present, apologies, absent), from the members in office; the quorum is
	checked against those present"""
	_require()
	doc = frappe.get_doc("Committee Meeting", meeting)
	_require_record(doc.committee)
	if doc.status != com.HELD:
		frappe.throw(_("Attendance is of a meeting that was held"))
	rows = frappe.parse_json(rows) or []
	serving = {m.member_name: m for m in com.members(doc.committee, doc.meeting_date)}
	doc.attendance = []
	for r in rows:
		member = serving.get(r.get("member_name"))
		if not member:
			frappe.throw(_("{0} was not a member on {1}").format(r.get("member_name"), frappe.format(doc.meeting_date, "Date")))
		if r.get("attendance") not in ("Present", "Apologies", "Absent"):
			frappe.throw(_("Say whether {0} was present, sent apologies or was absent").format(member.member_name))
		doc.append("attendance", {"member_name": member.member_name, "user": member.user, "member_role": member.role, "attendance": r["attendance"]})
	present = sum(1 for a in doc.attendance if a.attendance == "Present")
	doc.quorate = 1 if present >= com.quorum(doc.committee, doc.meeting_date) else 0
	doc.flags.ignore_permissions = True
	doc.save()
	return committee(doc.committee)


@frappe.whitelist(methods=["POST"])
def save_minutes(meeting: str, minutes: str) -> dict:
	"""The minutes of a meeting held, as a draft until a later meeting confirms them"""
	_require()
	doc = frappe.get_doc("Committee Meeting", meeting)
	_require_record(doc.committee)
	if doc.status != com.HELD:
		frappe.throw(_("Minutes are of a meeting that was held"))
	if doc.minutes_status == "Confirmed":
		frappe.throw(_("These minutes were confirmed; a later meeting records any correction"))
	doc.minutes = (minutes or "").strip() or None
	doc.minutes_status = "Draft" if doc.minutes else None
	doc.flags.ignore_permissions = True
	doc.save()
	return committee(doc.committee)


@frappe.whitelist(methods=["POST"])
def confirm_minutes(meeting: str, at_meeting: str) -> dict:
	"""The minutes confirmed at a later meeting of the committee that was held"""
	_require()
	doc = frappe.get_doc("Committee Meeting", meeting)
	_require_record(doc.committee)
	at = frappe.db.get_value("Committee Meeting", at_meeting, ["committee", "status", "meeting_date", "quorate"], as_dict=True)
	if not at or at.committee != doc.committee or at.status != com.HELD or getdate(at.meeting_date) <= getdate(doc.meeting_date):
		frappe.throw(_("Minutes are confirmed at a later meeting of the committee that was held"))
	if doc.minutes_status != "Draft":
		frappe.throw(_("There are no draft minutes to confirm"))
	doc.minutes_status, doc.minutes_confirmed_at = "Confirmed", at_meeting
	doc.flags.ignore_permissions = True
	doc.save()
	return committee(doc.committee)
