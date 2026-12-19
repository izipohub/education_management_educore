"""The university's committees: Council, Senate and its committees, faculty boards, examination and appeals
committees, each with its members for a term, its meetings and its resolutions.

The Registrar's office sets up the committees and their members; each committee's secretary (a member with the
Secretary role, now in office) records its meetings and resolutions. Other records cite a resolution instead of a
typed reference: a curriculum version the Senate approved (educore.academics.curriculum_versions), an appeal the
appeals committee decided (educore.academics.discipline), a policy version approved (educore.institution.policies).
"""

import frappe
from frappe import _
from frappe.utils import cint, getdate, nowdate

KEEP_ROLES = ("Registrar",)
CHAIR, SECRETARY = "Chair", "Secretary"
SCHEDULED, HELD, CANCELLED = "Scheduled", "Held", "Cancelled"
IN_FORCE, RESCINDED = "In force", "Rescinded"

#: the committees every university has; the Senate approves curricula, the appeals committee decides appeals
DEFAULT_COMMITTEES = (
	("Council", "Council", "The governing body of the university"),
	("Senate", "Senate", "The highest academic body: approves programmes, curricula, academic policies and graduations"),
	(
		"Senate Disciplinary Appeals Committee",
		"Appeals",
		"Hears students' appeals against disciplinary decisions and upholds, changes or overturns them",
	),
)


def ensure_defaults():
	for name, kind, terms in DEFAULT_COMMITTEES:
		ensure(name, kind, terms)
	_retire_old_appeals_default()


def _retire_old_appeals_default():
	"""Before committees were kept, the appeals body defaulted to "Appeals Committee": where it is still that, and
	that committee was never used, the rule moves to the Senate Disciplinary Appeals Committee and the empty one is
	retired (kept, inactive)"""
	old, new = "Appeals Committee", DEFAULT_COMMITTEES[2][0]
	if frappe.db.get_single_value("Discipline Settings", "appeal_body") != old:
		return
	used = frappe.db.exists("Committee Resolution", {"committee": old}) or frappe.db.exists("Committee Member", {"parent": old, "parenttype": "Committee"})
	if used:
		return
	frappe.db.set_single_value("Discipline Settings", "appeal_body", new)
	if frappe.db.exists("Committee", old):
		frappe.db.set_value("Committee", old, "active", 0)


def ensure(name: str, kind: str = "Other", terms: str | None = None) -> str:
	"""The committee, set up if missing"""
	if not frappe.db.exists("Committee", name):
		frappe.get_doc({"doctype": "Committee", "committee_name": name, "kind": kind, "terms_of_reference": terms}).insert(
			ignore_permissions=True
		)
	return name


def validate_committee(doc):
	doc.committee_name = (doc.committee_name or "").strip()
	if doc.faculty and frappe.db.get_value("Department", doc.faculty, "educore_unit_type") not in ("Faculty", "School"):
		frappe.throw(_("{0} is not a faculty").format(doc.faculty))
	users = set()
	for m in doc.members:
		m.member_name = (m.member_name or "").strip()
		if not m.member_name and m.user:
			m.member_name = frappe.db.get_value("User", m.user, "full_name") or m.user
		if not m.member_name:
			frappe.throw(_("Give each member's name"))
		if m.from_date and m.until and getdate(m.until) < getdate(m.from_date):
			frappe.throw(_("{0}: the term ends before it starts").format(m.member_name))
		if m.user:
			if m.user in users:
				frappe.throw(_("{0} is listed twice").format(m.member_name))
			users.add(m.user)
	for role in (CHAIR, SECRETARY):
		if len([m for m in doc.members if m.role == role and in_office(m)]) > 1:
			frappe.throw(_("A committee has one {0} at a time").format(_(role).lower()))


def in_office(member, on=None) -> bool:
	on = getdate(on or nowdate())
	return (not member.from_date or getdate(member.from_date) <= on) and (not member.until or getdate(member.until) >= on)


def members(committee: str, on=None) -> list:
	return [m for m in frappe.get_cached_doc("Committee", committee).members if in_office(m, on)]


def quorum(committee: str, on=None) -> int:
	"""The members present for the committee to decide: its own number, else more than half of those in office"""
	own = cint(frappe.get_cached_value("Committee", committee, "quorum"))
	return own or len(members(committee, on)) // 2 + 1


def cited(resolution: str) -> bool:
	"""A resolution another record rests on: a decision it is about, or a policy version it approved"""
	return bool(frappe.db.get_value("Committee Resolution", resolution, "reference_name") or frappe.db.exists("Policy Version", {"resolution": resolution}))


def is_secretary(committee: str, user: str | None = None) -> bool:
	user = user or frappe.session.user
	return any(m.user == user and m.role == SECRETARY for m in members(committee))


def can_keep() -> bool:
	return bool(set(frappe.get_roles()) & set(KEEP_ROLES))


def can_record(committee: str) -> bool:
	"""The Registrar's office, or the committee's own secretary"""
	return can_keep() or is_secretary(committee)


#: committees whose work is about one student or staff member: their meetings and resolutions are for their members,
#: the Registrar's office and the Internal Auditor, not every member of staff
CONFIDENTIAL_KINDS = ("Disciplinary", "Appeals")
#: who reads a confidential committee's meetings and resolutions besides its members
CONFIDENTIAL_READERS = (*KEEP_ROLES, "Auditor")


def is_confidential(committee: str) -> bool:
	return frappe.get_cached_value("Committee", committee, "kind") in CONFIDENTIAL_KINDS


def can_read(committee: str, user: str | None = None) -> bool:
	"""Every member of staff reads a committee's register, except a disciplinary or appeals committee's"""
	user = user or frappe.session.user
	if user == "Administrator" or not is_confidential(committee):
		return True
	if set(frappe.get_roles(user)) & set(CONFIDENTIAL_READERS):
		return True
	return any(m.user == user for m in members(committee))


def _readable_confidential(user: str) -> list[str]:
	"""The confidential committees this person sits on"""
	rows = frappe.get_all("Committee Member", filters={"user": user, "parenttype": "Committee"}, fields=["parent", "from_date", "until"])
	return sorted({r.parent for r in rows if in_office(r)})


def register_query_conditions(user=None, doctype=None):
	"""Committee Meeting and Committee Resolution, through Frappe's lists and REST API"""
	user = user or frappe.session.user
	if user == "Administrator" or set(frappe.get_roles(user)) & set(CONFIDENTIAL_READERS):
		return ""
	kinds = ", ".join(frappe.db.escape(k) for k in CONFIDENTIAL_KINDS)
	mine = _readable_confidential(user)
	own = " or `tab{0}`.`committee` in ({1})".format(doctype, ", ".join(frappe.db.escape(c) for c in mine)) if mine else ""
	return f"(`tab{doctype}`.`committee` not in (select name from `tabCommittee` where kind in ({kinds})){own})"


def register_has_permission(doc, ptype=None, user=None, debug=False):
	return not doc.get("committee") or can_read(doc.committee, user)


def secretary_of() -> list[str]:
	"""The committees the signed-in person is secretary of"""
	user = frappe.session.user
	rows = frappe.get_all("Committee Member", filters={"user": user, "role": SECRETARY, "parenttype": "Committee"}, fields=["parent", "from_date", "until"])
	return sorted({r.parent for r in rows if in_office(r)})


def resolution(
	committee: str, reference: str, on, title: str, doctype: str | None = None, name: str | None = None, decision: str | None = None
) -> str:
	"""The committee's resolution with this reference: recorded now, or the one its secretary recorded already
	(then it is tied to the record it decided, if it was not yet)"""
	reference = (reference or "").strip()
	if not reference:
		frappe.throw(_("Give the reference of the resolution"))
	if not committee or not frappe.db.exists("Committee", committee):
		frappe.throw(_("{0} is not one of the university's committees; the Registrar adds it under Committees").format(committee or "?"))
	if not on or getdate(on) > getdate(nowdate()):
		frappe.throw(_("Give the date of the resolution (not in the future)"))
	# references are the committee's own: a faculty board's 1/2027 is not Senate's
	existing = frappe.db.get_value("Committee Resolution", {"committee": committee, "reference": reference}, ["name", "committee", "reference_name", "status"], as_dict=True)
	if existing:
		if existing.status == RESCINDED:
			frappe.throw(_("Resolution {0} was rescinded").format(reference))
		if doctype and name and existing.reference_name and existing.reference_name != name:
			frappe.throw(_("Resolution {0} is about {1} already").format(reference, existing.reference_name))
		if doctype and name and not existing.reference_name:
			frappe.db.set_value("Committee Resolution", existing.name, {"reference_doctype": doctype, "reference_name": name})
		return existing.name
	doc = frappe.get_doc(
		{
			"doctype": "Committee Resolution",
			"committee": committee,
			"reference": reference,
			"resolved_on": on,
			"title": title,
			"decision": decision,
			"reference_doctype": doctype,
			"reference_name": name,
			"meeting": frappe.db.get_value("Committee Meeting", {"committee": committee, "meeting_date": on, "status": ("!=", CANCELLED)}),
			"recorded_by": frappe.session.user,
		}
	).insert(ignore_permissions=True)
	return doc.name
