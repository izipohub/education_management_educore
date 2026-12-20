"""Post requests and shortlisting panels: the academic side of recruiting, which HRMS keeps on the Desk.

- A head of department requests a new post for their department: the post (a Designation), how many, the kind of
  employment, why it is needed and what it covers. The request carries the department's workload for the current
  semester (educore.academics.workload): the hours a week its lecturers teach above the university's most, and the
  hours a week of its classes that have no lecturer yet. Where the university requires it (Institution Settings),
  a post is requested only when that shortfall is above nothing.
- The holder of the "Position requests (Dean)" approval for the faculty supports or declines it; then, where the
  university requires it, the holder of "Position requests (HR)" approves or declines it. Nobody decides a request they
  made, and HR does not approve one they supported as Dean.
- An approved request opens a vacancy (an HRMS Job Opening, unpublished) for HR to publish, where the university
  wants that; else HR links the vacancy it opened itself. HR shortlists applicants on the Desk as usual.
- The head names the shortlisting panel (staff accounts). Each panel member scores each shortlisted applicant on the
  university's criteria, each out of the university's scale, with a recommendation. Where the university hides
  scores, a member sees the others' scores of an applicant only once they have given their own. The head, the Dean,
  HR and the chair see every score and the averages.
"""

import json
import math

import frappe
from frappe import _
from frappe.utils import cint, flt, now_datetime

from educore.access import approvals
from educore.institution import rules

DRAFT, DEAN, HR, APPROVED, DECLINED, WITHDRAWN = "Draft", "With the Dean", "With HR", "Approved", "Declined", "Withdrawn"
OPEN = (DEAN, HR)
DEAN_APPROVAL, HR_APPROVAL = "post_request", "post_request_hr"
HOD = "Head of Department"
STAFF = "University Staff"
EMPLOYMENT = ("Full-time", "Part-time", "Fixed-term contract")
RECOMMENDATIONS = ("Recommend", "Reserve", "Do not recommend")
SHORTLISTED = "Shortlisted"
FIELDS = [
	"name", "department", "faculty", "campus", "designation", "posts", "employment_type", "justification", "duties", "status",
	"academic_year", "semester", "overload_hours", "unstaffed_hours", "shortfall_hours", "max_hours", "requested_by",
	"requested_on", "dean_by", "dean_on", "dean_note", "hr_by", "hr_on", "hr_note", "declined_by", "declined_note", "job_opening",
]


def _has(roles, user: str | None = None) -> bool:
	return bool(set(frappe.get_roles(user)) & set(roles))


def _save(doc):
	doc.flags.educore_write = True
	doc.insert(ignore_permissions=True) if doc.is_new() else doc.save(ignore_permissions=True)
	return doc


def _short(department: str | None) -> str:
	return (department or "").rsplit(" - ", 1)[0]


def _full_name(user: str | None) -> str:
	return (frappe.db.get_value("User", user, "full_name") if user else None) or user or ""


def _tell(users, subject: str, message: str, doc, tab: str):
	from educore import notifications

	for user in set(u for u in users if u):
		notifications.post(user, subject, message, f"/post-requests?tab={tab}", doc)


# --- scope ------------------------------------------------------------------------------------------------------


def _units_of(user: str) -> set[str] | None:
	"""The academic units a user works on (their User Permissions on Department); None: every unit"""
	allowed = frappe.get_all("User Permission", filters={"user": user, "allow": "Department"}, pluck="for_value")
	return set(allowed) if allowed else None


def _within(user: str, department: str | None) -> bool:
	"""Whether the department is one the user is given, or inside one"""
	allowed = _units_of(user)
	if allowed is None:
		return True
	unit = department
	while unit:
		if unit in allowed:
			return True
		unit = frappe.get_cached_value("Department", unit, "parent_department")
	return False


def _subtree(department: str) -> list[str]:
	lft, rgt = frappe.db.get_value("Department", department, ["lft", "rgt"]) or (None, None)
	if lft is None:
		return [department]
	return frappe.get_all("Department", filters={"lft": (">=", lft), "rgt": ("<=", rgt)}, pluck="name")


def departments_of(user: str | None = None) -> list[str]:
	"""The academic departments a head may request a post for: the teaching units they are given, and those inside"""
	from educore.academics import lecturers

	user = user or frappe.session.user
	if not _has((HOD,), user):
		return []
	allowed = _units_of(user)
	if allowed is None:
		return []
	out = []
	for unit in allowed:
		for d in _subtree(unit):
			if frappe.get_cached_value("Department", d, "educore_unit_type") in lecturers.TEACHING_UNIT_TYPES and d not in out:
				out.append(d)
	return sorted(out)


# --- the department's workload ------------------------------------------------------------------------------------


def shortfall(department: str, academic_year: str | None = None, semester: str | None = None) -> dict:
	"""The department's teaching shortfall in a semester (the current one unless given): hours a week its lecturers
	teach above the most, and hours a week of its classes with no lecturer; and about how many full posts that is"""
	from educore.academics import timetable
	from educore.academics import workload
	from educore.api.v1.teaching_allocation import _semester_of

	if not academic_year or not semester:
		academic_year, semester = timetable.current_semester()
	units = _subtree(department)
	limits = workload.rule()
	most = flt(limits.get("max_hours"))
	out = {"academic_year": academic_year, "semester": semester, "max_hours": most, "overload_hours": 0.0, "unstaffed_hours": 0.0,
		"unstaffed_classes": 0, "lecturers_over": 0, "lecturers": 0}
	if not academic_year:
		out.update({"shortfall_hours": 0.0, "posts": 0})
		return out

	instructors = frappe.get_all("Instructor", filters={"department": ("in", units), "status": ("!=", "Left")}, pluck="name")
	out["lecturers"] = len(instructors)
	for load in workload.for_lecturers(academic_year, semester, instructors).values():
		above = flt(load["hours"]) - most if most else 0
		if above > 0:
			out["overload_hours"] += above
			out["lecturers_over"] += 1

	courses = frappe.get_all("Course", filters={"department": ("in", units)}, pluck="name")
	groups = frappe.get_all(
		"Student Group",
		filters={"academic_year": academic_year, "disabled": 0, "group_based_on": "Course", "course": ("in", courses or [""])},
		fields=["name", "course"],
		limit=0,
	)
	taught = set(frappe.get_all("Student Group Instructor", filters={"parent": ("in", [g.name for g in groups] or [""])}, pluck="parent"))
	runs: dict[str, str] = {}
	empty = []
	for g in groups:
		if g.name in taught:
			continue
		if g.course not in runs:
			runs[g.course] = _semester_of(g.course)
		if runs[g.course] in (semester, "Year"):
			empty.append(g.name)
	out["unstaffed_classes"] = len(empty)
	for s in frappe.get_all("Timetable Slot", filters={"student_group": ("in", empty or [""]), "semester": semester}, fields=["start_time", "end_time"], limit=0):
		out["unstaffed_hours"] += workload._hours(s.start_time, s.end_time)

	out["overload_hours"] = round(out["overload_hours"], 2)
	out["unstaffed_hours"] = round(out["unstaffed_hours"], 2)
	out["shortfall_hours"] = round(out["overload_hours"] + out["unstaffed_hours"], 2)
	out["posts"] = math.ceil(out["shortfall_hours"] / most) if most and out["shortfall_hours"] > 0 else 0
	return out


# --- requesting ---------------------------------------------------------------------------------------------------


def can_request(user: str | None = None) -> bool:
	return cint(rules.on("post_requests_on")) and bool(departments_of(user))


def _clean_panel(panel) -> list[dict]:
	if isinstance(panel, str):
		panel = json.loads(panel or "[]")
	out, seen = [], set()
	for row in panel or []:
		user = (row.get("user") if isinstance(row, dict) else row) or ""
		if not user or user in seen:
			continue
		if not frappe.db.get_value("User", user, "enabled") or STAFF not in frappe.get_roles(user):
			frappe.throw(_("{0} is not a member of staff").format(user))
		seen.add(user)
		out.append({"user": user, "full_name": _full_name(user), "chair": 1 if isinstance(row, dict) and cint(row.get("chair")) else 0})
	if sum(r["chair"] for r in out) > 1:
		frappe.throw(_("One member chairs the panel"))
	return out


def save_draft(data: dict, name: str | None = None) -> str:
	"""A head's request, kept as a draft until they send it to the Dean"""
	if not cint(rules.on("post_requests_on")):
		frappe.throw(_("The university does not take post requests here"))
	user = frappe.session.user
	if name:
		doc = frappe.get_doc("Post Request", name)
		if doc.requested_by != user or doc.status != DRAFT:
			frappe.throw(_("Only your own draft is changed"), frappe.PermissionError)
	else:
		doc = frappe.new_doc("Post Request")
		doc.status, doc.requested_by = DRAFT, user
	department = data.get("department") or doc.department
	if department not in departments_of(user):
		frappe.throw(_("You request posts for your own department"), frappe.PermissionError)
	designation = data.get("designation") or doc.designation
	if not designation or not frappe.db.exists("Designation", designation):
		frappe.throw(_("Choose the post"))
	posts = cint(data.get("posts") or doc.posts or 1)
	if posts < 1 or posts > 20:
		frappe.throw(_("Request between 1 and 20 posts"))
	employment = data.get("employment_type") or doc.employment_type or EMPLOYMENT[0]
	if employment not in EMPLOYMENT:
		frappe.throw(_("Choose the kind of employment"))
	campus = data.get("campus") or None
	if campus and not frappe.db.exists("Campus", campus):
		frappe.throw(_("Choose a campus"))
	from educore.academics.assessment_types import faculty_of

	doc.update({
		"department": department,
		"faculty": faculty_of(department),
		"campus": campus,
		"designation": designation,
		"posts": posts,
		"employment_type": employment,
		"justification": (data.get("justification") if data.get("justification") is not None else doc.justification or "").strip(),
		"duties": (data.get("duties") if data.get("duties") is not None else doc.duties or "").strip(),
	})
	if "panel" in data:
		doc.set("panel", _clean_panel(data.get("panel")))
	_save(doc)
	return doc.name


def deans_for(doc) -> list[str]:
	return [u for u in approvals.users_holding(DEAN_APPROVAL) if _within(u, doc.department) and u != doc.requested_by]


def hr_for(doc) -> list[str]:
	return [u for u in approvals.users_holding(HR_APPROVAL) if u not in (doc.requested_by, doc.dean_by)]


def send(name: str) -> dict:
	"""The head sends the draft to the Dean, with the department's workload as it stands"""
	doc = frappe.get_doc("Post Request", name)
	if doc.requested_by != frappe.session.user or doc.status != DRAFT:
		frappe.throw(_("Only your own draft is sent"), frappe.PermissionError)
	if not (doc.justification or "").strip():
		frappe.throw(_("Say why the post is needed"))
	if doc.department not in departments_of():
		frappe.throw(_("You request posts for your own department"), frappe.PermissionError)
	gap = shortfall(doc.department)
	if cint(rules.on("post_request_needs_shortfall")) and gap["shortfall_hours"] <= 0:
		frappe.throw(_("The department's workload shows no shortfall this semester, and the university requests posts only for one"))
	doc.update({
		"status": DEAN,
		"requested_on": now_datetime(),
		**{k: gap[k] for k in ("academic_year", "semester", "overload_hours", "unstaffed_hours", "shortfall_hours", "max_hours")},
	})
	_save(doc)
	_tell(deans_for(doc), _("Post request to decide: {0}").format(_short(doc.department)), _("{0} x {1}").format(doc.posts, doc.designation), doc, "decide")
	return describe(doc.name)


def withdraw(name: str):
	doc = frappe.get_doc("Post Request", name)
	if doc.requested_by != frappe.session.user or doc.status not in (DRAFT, DEAN, HR):
		frappe.throw(_("You withdraw only your own request, before it is decided"), frappe.PermissionError)
	if doc.status == DRAFT:
		frappe.delete_doc("Post Request", doc.name, ignore_permissions=True, force=True)
		return
	doc.status = WITHDRAWN
	_save(doc)


# --- deciding -----------------------------------------------------------------------------------------------------


def can_support(doc, user: str | None = None) -> bool:
	user = user or frappe.session.user
	return doc.status == DEAN and user != doc.requested_by and approvals.can(DEAN_APPROVAL, user) and _within(user, doc.department)


def can_approve(doc, user: str | None = None) -> bool:
	user = user or frappe.session.user
	return doc.status == HR and user not in (doc.requested_by, doc.dean_by) and approvals.can(HR_APPROVAL, user)


def _open_vacancy(doc) -> str | None:
	"""An unpublished HRMS Job Opening for the approved post, for HR to publish"""
	company = frappe.defaults.get_global_default("company") or frappe.db.get_value("Company", {}, "name")
	if not company:
		return None
	opening = frappe.get_doc({
		"doctype": "Job Opening",
		"job_title": _("{0}, {1}").format(doc.designation, _short(doc.department)),
		"designation": doc.designation,
		"department": doc.department,
		"company": company,
		"status": "Open",
		"publish": 0,
		"vacancies": doc.posts,
		"description": "<p>{0}</p><p>{1}</p>".format(frappe.utils.escape_html(doc.justification or ""), frappe.utils.escape_html(doc.duties or "")),
	})
	opening.flags.ignore_permissions = True
	opening.insert(ignore_permissions=True)
	return opening.name


def _approve(doc, note: str = ""):
	doc.status = APPROVED
	if cint(rules.on("post_request_open_vacancy")) and not doc.job_opening:
		doc.job_opening = _open_vacancy(doc)
	_save(doc)
	_tell([doc.requested_by], _("Post approved: {0}").format(doc.designation), note or _short(doc.department), doc, "mine")
	_tell([r.user for r in doc.panel], _("You are on a shortlisting panel: {0}").format(doc.designation),
		_("Score the shortlisted applicants once HR has shortlisted them"), doc, "panel")
	if doc.job_opening:
		_tell(hr_for(doc) if not doc.hr_by else [doc.hr_by], _("Vacancy to publish: {0}").format(doc.designation), doc.job_opening, doc, "decide")


def support(name: str, note: str = "") -> dict:
	"""The Dean supports the request; it goes to HR, or is approved where the university has no HR step"""
	doc = frappe.get_doc("Post Request", name)
	if not can_support(doc):
		frappe.throw(_("The Dean of the faculty decides this request, never the one who made it"), frappe.PermissionError)
	doc.update({"dean_by": frappe.session.user, "dean_on": now_datetime(), "dean_note": (note or "").strip()})
	if cint(rules.on("post_request_hr_step")):
		doc.status = HR
		_save(doc)
		_tell(hr_for(doc), _("Post request to approve: {0}").format(_short(doc.department)), _("{0} x {1}").format(doc.posts, doc.designation), doc, "decide")
	else:
		_approve(doc, doc.dean_note)
	return describe(doc.name)


def approve(name: str, note: str = "") -> dict:
	doc = frappe.get_doc("Post Request", name)
	if not can_approve(doc):
		frappe.throw(_("HR approves a request the Dean supports, never one they made or supported"), frappe.PermissionError)
	doc.update({"hr_by": frappe.session.user, "hr_on": now_datetime(), "hr_note": (note or "").strip()})
	_approve(doc, doc.hr_note)
	return describe(doc.name)


def decline(name: str, reason: str) -> dict:
	doc = frappe.get_doc("Post Request", name)
	if not (can_support(doc) or can_approve(doc)):
		frappe.throw(_("You may not decide this request"), frappe.PermissionError)
	if not (reason or "").strip():
		frappe.throw(_("Say why the request is declined"))
	doc.update({"status": DECLINED, "declined_by": frappe.session.user, "declined_note": reason.strip()})
	_save(doc)
	_tell([doc.requested_by], _("Post request declined: {0}").format(doc.designation), doc.declined_note, doc, "mine")
	return describe(doc.name)


def can_manage(doc, user: str | None = None) -> bool:
	"""Who keeps an approved request's vacancy and panel: the head who made it and HR"""
	user = user or frappe.session.user
	return doc.status == APPROVED and (user == doc.requested_by or approvals.can(HR_APPROVAL, user))


def link_vacancy(name: str, job_opening: str) -> dict:
	"""HR links the vacancy it opened itself, where the request did not open one"""
	doc = frappe.get_doc("Post Request", name)
	if not (doc.status == APPROVED and approvals.can(HR_APPROVAL)):
		frappe.throw(_("HR links the vacancy of an approved request"), frappe.PermissionError)
	if not frappe.db.exists("Job Opening", job_opening):
		frappe.throw(_("Choose the vacancy"))
	doc.job_opening = job_opening
	_save(doc)
	return describe(doc.name)


def set_panel(name: str, panel) -> dict:
	doc = frappe.get_doc("Post Request", name)
	if not ((doc.status == DRAFT and doc.requested_by == frappe.session.user) or can_manage(doc)):
		frappe.throw(_("The head who requested the post, or HR, names the panel"), frappe.PermissionError)
	before = {r.user for r in doc.panel}
	doc.set("panel", _clean_panel(panel))
	_save(doc)
	if doc.status == APPROVED:
		added = [r.user for r in doc.panel if r.user not in before]
		_tell(added, _("You are on a shortlisting panel: {0}").format(doc.designation), _("Score the shortlisted applicants"), doc, "panel")
	return describe(doc.name)


# --- the panel ----------------------------------------------------------------------------------------------------


def criteria() -> list[str]:
	lines = [line.strip() for line in (rules.text("panel_criteria") or "").splitlines() if line.strip()]
	return lines or [_("Overall")]


def scale() -> int:
	return max(cint(rules.number("panel_scale")) or 5, 1)


def on_panel(doc, user: str | None = None) -> bool:
	user = user or frappe.session.user
	return any(r.user == user for r in doc.panel)


def _chairs(doc, user: str) -> bool:
	return any(r.user == user and cint(r.chair) for r in doc.panel)


def sees_all(doc, user: str | None = None) -> bool:
	"""The head, the Dean of the faculty, HR and the chair see every panel score"""
	user = user or frappe.session.user
	return (
		user == doc.requested_by
		or _chairs(doc, user)
		or approvals.can(HR_APPROVAL, user)
		or (approvals.can(DEAN_APPROVAL, user) and _within(user, doc.department))
	)


def can_see(doc, user: str | None = None) -> bool:
	user = user or frappe.session.user
	if doc.status == DRAFT:
		return user == doc.requested_by
	return sees_all(doc, user) or on_panel(doc, user) or _has(("Internal Auditor",), user)


def applicants(doc) -> list[dict]:
	if not doc.job_opening:
		return []
	return frappe.get_all(
		"Job Applicant",
		filters={"job_title": doc.job_opening, "status": SHORTLISTED},
		fields=["name", "applicant_name", "email_id", "phone_number", "cover_letter", "resume_attachment", "resume_link"],
		order_by="applicant_name asc",
		limit=0,
	)


def score(name: str, job_applicant: str, scores: dict | str, recommendation: str, comment: str = "") -> dict:
	"""A panel member's scores for one shortlisted applicant, changed until the post is filled"""
	doc = frappe.get_doc("Post Request", name)
	user = frappe.session.user
	if doc.status != APPROVED or not on_panel(doc, user):
		frappe.throw(_("Members of the panel score the applicants of an approved post"), frappe.PermissionError)
	applicant = next((a for a in applicants(doc) if a.name == job_applicant), None)
	if not applicant:
		frappe.throw(_("Only shortlisted applicants for this post are scored"))
	if isinstance(scores, str):
		scores = json.loads(scores or "{}")
	top, kept = scale(), {}
	for criterion in criteria():
		value = scores.get(criterion)
		if value in (None, ""):
			frappe.throw(_("Score {0}").format(criterion))
		value = cint(value)
		if value < 0 or value > top:
			frappe.throw(_("Scores are between 0 and {0}").format(top))
		kept[criterion] = value
	if recommendation not in RECOMMENDATIONS:
		frappe.throw(_("Give your recommendation"))
	existing = frappe.db.get_value("Applicant Score", {"post_request": doc.name, "job_applicant": job_applicant, "panel_member": user})
	row = frappe.get_doc("Applicant Score", existing) if existing else frappe.new_doc("Applicant Score")
	row.update({
		"post_request": doc.name,
		"job_opening": doc.job_opening,
		"job_applicant": job_applicant,
		"applicant_name": applicant.applicant_name,
		"panel_member": user,
		"scores": json.dumps(kept),
		"total": sum(kept.values()),
		"out_of": top * len(kept),
		"recommendation": recommendation,
		"comment": (comment or "").strip(),
		"scored_on": now_datetime(),
	})
	_save(row)
	return panel(doc.name)


def panel(name: str) -> dict:
	"""The shortlisted applicants and the scores this user may see"""
	doc = frappe.get_doc("Post Request", name)
	user = frappe.session.user
	if not can_see(doc, user):
		frappe.throw(_("This post request is not yours to see"), frappe.PermissionError)
	everything = sees_all(doc, user) or _has(("Internal Auditor",), user)
	hidden = cint(rules.on("panel_scores_hidden"))
	rows = frappe.get_all(
		"Applicant Score",
		filters={"post_request": doc.name},
		fields=["job_applicant", "panel_member", "scores", "total", "out_of", "recommendation", "comment", "scored_on"],
		limit=0,
	)
	by_applicant: dict[str, list] = {}
	for r in rows:
		by_applicant.setdefault(r.job_applicant, []).append(r)
	out = []
	for a in applicants(doc):
		given = by_applicant.get(a.name, [])
		mine = next((r for r in given if r.panel_member == user), None)
		shown = given if everything or (not hidden) or mine else []
		out.append({
			**a,
			"mine": {**mine, "scores": json.loads(mine.scores or "{}")} if mine else None,
			"scores": [
				{**r, "scores": json.loads(r.scores or "{}"), "member": _full_name(r.panel_member)}
				for r in shown
				if r.panel_member != user
			],
			"scored": len(given),
			"average": round(sum(flt(r.total) for r in shown) / len(shown), 2) if shown and (everything or not hidden or mine) else None,
			"recommended": sum(1 for r in shown if r.recommendation == RECOMMENDATIONS[0]),
		})
	if everything:
		out.sort(key=lambda a: -(a["average"] or 0))
	return {
		"name": doc.name,
		"designation": doc.designation,
		"department": _short(doc.department),
		"criteria": criteria(),
		"scale": scale(),
		"on_panel": on_panel(doc, user),
		"sees_all": everything,
		"members": [{"user": r.user, "full_name": r.full_name, "chair": cint(r.chair)} for r in doc.panel],
		"applicants": out,
	}


# --- reading ------------------------------------------------------------------------------------------------------


def describe(name: str) -> dict:
	doc = frappe.get_doc("Post Request", name)
	user = frappe.session.user
	if not can_see(doc, user):
		frappe.throw(_("This post request is not yours to see"), frappe.PermissionError)
	data = {k: doc.get(k) for k in FIELDS}
	return {
		**data,
		"department_label": _short(doc.department),
		"faculty_label": _short(doc.faculty),
		"requested_by_name": _full_name(doc.requested_by),
		"dean_by_name": _full_name(doc.dean_by),
		"hr_by_name": _full_name(doc.hr_by),
		"panel": [{"user": r.user, "full_name": r.full_name, "chair": cint(r.chair)} for r in doc.panel],
		"mine": doc.requested_by == user,
		"can_edit": doc.status == DRAFT and doc.requested_by == user,
		"can_withdraw": doc.requested_by == user and doc.status in (DRAFT, DEAN, HR),
		"can_support": can_support(doc, user),
		"can_approve": can_approve(doc, user),
		"can_manage": can_manage(doc, user),
		"can_link_vacancy": doc.status == APPROVED and approvals.can(HR_APPROVAL, user),
		"on_panel": on_panel(doc, user),
		"hr_step": cint(rules.on("post_request_hr_step")),
	}


def _rows(names: list[str]) -> list[dict]:
	return [describe(n) for n in names]


def mine() -> list[str]:
	return frappe.get_all("Post Request", filters={"requested_by": frappe.session.user}, pluck="name", order_by="creation desc", limit=50)


def to_decide(user: str | None = None) -> list[str]:
	user = user or frappe.session.user
	out = []
	for r in frappe.get_all("Post Request", filters={"status": ("in", OPEN)}, fields=FIELDS, order_by="requested_on asc", limit=0):
		doc = frappe._dict(r)
		if can_support(doc, user) or can_approve(doc, user):
			out.append(r.name)
	return out


def waiting(step: str, user: str | None = None) -> int:
	"""Requests waiting for this user at one step: the Dean's ("dean") or HR's ("hr")"""
	user = user or frappe.session.user
	check, status = (can_support, DEAN) if step == "dean" else (can_approve, HR)
	rows = frappe.get_all("Post Request", filters={"status": status}, fields=FIELDS, limit=0)
	return sum(1 for r in rows if check(frappe._dict(r), user))


def approved_for(user: str | None = None) -> list[str]:
	"""Approved posts this user keeps or sees: their own, the faculty's for the Dean, every one for HR"""
	user = user or frappe.session.user
	out = []
	for r in frappe.get_all("Post Request", filters={"status": APPROVED}, fields=["name", "department", "requested_by"], order_by="hr_on desc", limit=100):
		if r.requested_by == user or approvals.can(HR_APPROVAL, user) or (approvals.can(DEAN_APPROVAL, user) and _within(user, r.department)):
			out.append(r.name)
	return out


def my_panels(user: str | None = None) -> list[str]:
	user = user or frappe.session.user
	parents = frappe.get_all("Post Request Panel Member", filters={"user": user, "parenttype": "Post Request"}, pluck="parent", distinct=True)
	return frappe.get_all("Post Request", filters={"name": ("in", parents or [""]), "status": APPROVED}, pluck="name", order_by="hr_on desc")


def to_score(user: str | None = None) -> int:
	"""Shortlisted applicants this panel member has not scored yet"""
	user = user or frappe.session.user
	count = 0
	for name in my_panels(user):
		doc = frappe.get_doc("Post Request", name)
		done = set(frappe.get_all("Applicant Score", filters={"post_request": name, "panel_member": user}, pluck="job_applicant"))
		count += sum(1 for a in applicants(doc) if a.name not in done)
	return count


def options(user: str | None = None) -> dict:
	from educore.academics import timetable

	user = user or frappe.session.user
	departments = departments_of(user)
	year, semester = timetable.current_semester()
	return {
		"departments": [{"value": d, "label": _short(d), "shortfall": shortfall(d, year, semester)} for d in departments],
		"designations": frappe.get_all("Designation", pluck="name", order_by="name asc"),
		"campuses": frappe.get_all("Campus", pluck="name", order_by="name asc"),
		"employment": list(EMPLOYMENT),
		"recommendations": list(RECOMMENDATIONS),
		"criteria": criteria(),
		"scale": scale(),
	}


def staff(query: str = "") -> list[dict]:
	"""Staff accounts to name on a panel"""
	if not (_has((HOD,)) or approvals.can(HR_APPROVAL)):
		frappe.throw(_("The head of department or HR names a panel"), frappe.PermissionError)
	users = frappe.get_all("Has Role", filters={"role": STAFF, "parenttype": "User"}, pluck="parent", distinct=True)
	like = f"%{(query or '').strip()}%"
	return frappe.get_all(
		"User",
		filters={"name": ("in", users or [""]), "enabled": 1},
		or_filters={"full_name": ("like", like), "name": ("like", like)},
		fields=["name as user", "full_name"],
		order_by="full_name asc",
		limit=20,
	)


def overview() -> dict:
	user = frappe.session.user
	return {
		"can_request": can_request(user),
		"mine": _rows(mine()),
		"decide": _rows(to_decide(user)),
		"approved": _rows(approved_for(user)),
		"panels": _rows(my_panels(user)),
		"options": options(user),
	}
