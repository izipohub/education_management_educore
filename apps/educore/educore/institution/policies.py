"""The policy register: each approved policy of the university, its versions (each with the document, who approved
it, the resolution and when it took effect) and when it is reviewed next.

Kept by the Registrar's office and Quality Assurance. All staff read every policy; a policy marked for students is
also shown to students and applicants. Reviews falling due within the university's notice (Institution Settings)
show on the keepers' home.
"""

import frappe
from frappe import _
from frappe.utils import add_months, cint, getdate, nowdate

KEEP_ROLES = ("Registrar", "Quality Assurance Officer")
ACTIVE, WITHDRAWN = "Active", "Withdrawn"
#: a policy's review: Overdue (the date has passed), Due (within the notice), or nothing
OVERDUE, DUE = "Overdue", "Due"
DOCUMENT_TYPES = (".pdf", ".doc", ".docx")
MAX_DOCUMENT_MB = 20
SETTINGS_DEFAULTS = {"policy_review_notice_months": 3}


def ensure_defaults():
	for field, value in SETTINGS_DEFAULTS.items():
		if frappe.db.get_single_value("Institution Settings", field) in (None, "", 0):
			frappe.db.set_single_value("Institution Settings", field, value)


def notice_months() -> int:
	return cint(frappe.db.get_single_value("Institution Settings", "policy_review_notice_months"))


def can_keep() -> bool:
	return bool(set(frappe.get_roles()) & set(KEEP_ROLES))


def validate_policy(doc):
	doc.title = (doc.title or "").strip()
	doc.code = (doc.code or "").strip().upper() or None
	if doc.status == WITHDRAWN and not doc.withdrawn_on:
		doc.withdrawn_on = nowdate()
	if doc.status == ACTIVE:
		doc.withdrawn_on = None
	seen = set()
	for v in doc.versions:
		v.version = (v.version or "").strip()
		if not v.version:
			frappe.throw(_("Give each version its number, e.g. 2.0"))
		if v.version in seen:
			frappe.throw(_("Version {0} is listed twice").format(v.version))
		seen.add(v.version)
		if v.approved_on and getdate(v.approved_on) > getdate(nowdate()):
			frappe.throw(_("Version {0}: the approval date is in the future").format(v.version))
		if v.approved_on and v.effective_from and getdate(v.effective_from) < getdate(v.approved_on):
			frappe.throw(_("Version {0} takes effect before it was approved").format(v.version))
		if v.resolution and doc.approving_committee:
			committee = frappe.db.get_value("Committee Resolution", v.resolution, "committee")
			if committee != doc.approving_committee:
				frappe.throw(_("Resolution {0} is of {1}, not of {2}").format(v.resolution, committee, doc.approving_committee))


def current(doc):
	"""The version in force: the latest to have taken effect, else the first still to come"""
	today = getdate(nowdate())
	rows = sorted(doc.versions, key=lambda v: getdate(v.effective_from))
	in_force = [v for v in rows if getdate(v.effective_from) <= today]
	return in_force[-1] if in_force else (rows[0] if rows else None)


def review_state(next_review, status=ACTIVE) -> str | None:
	if status != ACTIVE or not next_review:
		return None
	today = getdate(nowdate())
	if getdate(next_review) < today:
		return OVERDUE
	if getdate(next_review) <= add_months(today, notice_months()):
		return DUE
	return None


def due_for_review() -> list[dict]:
	return [
		p
		for p in frappe.get_all("Institutional Policy", filters={"status": ACTIVE, "next_review": ("is", "set")}, fields=["name", "title", "next_review"])
		if review_state(p.next_review)
	]


def readable(doc) -> bool:
	"""Staff read every policy; students and applicants the active ones marked for them (and Guests on the
	applicant site)"""
	roles = set(frappe.get_roles())
	if roles & {"University Staff"}:
		return True
	return bool(doc.for_students and doc.status == ACTIVE)


def in_force(doc):
	"""The version in force today, or None while the first is still to come"""
	today = getdate(nowdate())
	rows = [v for v in doc.versions if v.effective_from and getdate(v.effective_from) <= today]
	return max(rows, key=lambda v: getdate(v.effective_from)) if rows else None


# --- acceptance: a code of conduct, ICT acceptable use, student rules ---------------------------------------
NOBODY = "Nobody"
AUDIENCE_ROLES = {"Staff": ("University Staff",), "Students": ("Student",), "Staff and students": ("University Staff", "Student")}


def _audience(doc) -> tuple:
	return AUDIENCE_ROLES.get(doc.get("acknowledged_by") or NOBODY, ())


def to_accept(user: str | None = None) -> list[dict]:
	"""The policies this person is asked to accept: in force, for someone like them, this version not yet accepted"""
	user = user or frappe.session.user
	if user == "Guest":
		return []
	roles = set(frappe.get_roles(user))
	out = []
	for name in frappe.get_all("Institutional Policy", filters={"status": ACTIVE, "acknowledged_by": ("not in", ("", NOBODY))}, pluck="name"):
		doc = frappe.get_doc("Institutional Policy", name)
		version = in_force(doc)
		if not version or not roles & set(_audience(doc)):
			continue
		if frappe.db.exists("Policy Acknowledgement", {"policy": name, "version_row": version.name, "user": user}):
			continue
		out.append({"policy": name, "title": doc.title, "version": version.version, "effective_from": str(version.effective_from), "has_document": bool(version.document)})
	return out


def accept(policy: str, user: str | None = None) -> None:
	user = user or frappe.session.user
	doc = frappe.get_doc("Institutional Policy", policy)
	version = in_force(doc)
	if not version or doc.status != ACTIVE or not set(frappe.get_roles(user)) & set(_audience(doc)):
		frappe.throw(_("This policy is not one you are asked to accept"))
	if frappe.db.exists("Policy Acknowledgement", {"policy": policy, "version_row": version.name, "user": user}):
		return
	frappe.get_doc(
		{"doctype": "Policy Acknowledgement", "policy": policy, "version_row": version.name, "version": version.version, "user": user, "acknowledged_on": frappe.utils.now_datetime()}
	).insert(ignore_permissions=True)


def acceptance(doc, limit: int = 500) -> dict | None:
	"""Who has accepted the version in force, and who has not yet (up to limit names each)"""
	version = in_force(doc)
	roles = _audience(doc)
	if not version or not roles:
		return None
	users = set(
		frappe.get_all("Has Role", filters={"role": ("in", roles), "parenttype": "User", "parent": ("not in", ("Administrator", "Guest"))}, pluck="parent")
	)
	enabled = set(frappe.get_all("User", filters={"name": ("in", list(users) or [""]), "enabled": 1}, pluck="name"))
	accepted = {r.user: r.acknowledged_on for r in frappe.get_all("Policy Acknowledgement", filters={"policy": doc.name, "version_row": version.name}, fields=["user", "acknowledged_on"])}
	waiting = sorted(enabled - set(accepted))
	name_of = lambda u: frappe.utils.get_fullname(u)  # noqa: E731
	return {
		"version": version.version,
		"accepted": len(set(accepted) & enabled),
		"waiting": len(waiting),
		"waiting_names": [{"user": u, "full_name": name_of(u)} for u in waiting[:limit]],
	}
