"""The approval matrix: which positions may give each approval.

The Registrar chooses the positions for each academic approval and the Bursar for each finance and
campus facilities approval (Approval Matrix, the Approval matrix screen in Setup); finance approvals go only to
finance management or the executive. Every change is kept in the matrix's version history, which the Internal
Auditor reads. An approval nobody has configured uses its default below: the choices the university made when
each process was built. ICT (System Manager) holds none: it runs the system, it does not approve. Only the
built-in Administrator account holds every approval, to put things right.

What the matrix does not change (fixed in each process, whoever holds the approval):
- nobody approves their own request: a waiver they asked for, a curriculum version they prepared, an
  application they captured, the assessment plan or the marks of a class they teach;
- campus and faculty scope: an approver only sees and decides the records of their campus or faculty.
"""

import frappe
from frappe import _

from educore.access.roles import ROLES, all_positions

ALWAYS = "Administrator"  # the role only the built-in Administrator account has

#: key: (area, label, what it covers, default positions). The order is the order on screen.
APPROVALS: dict[str, tuple[str, str, str, tuple[str, ...]]] = {
	"admission_decision": (
		"Admissions", "Admission decisions", "Approve or reject an application, or withdraw an offer",
		("Admissions Officer", "Registrar"),
	),
	"admission_reconsider": (
		"Admissions", "Reconsider an application", "Reopen a rejected, declined or lapsed application",
		("Registrar",),
	),
	"registration": (
		"Registration", "Course registration", "Approve a student's registration or a change of courses",
		("Faculty Officer", "Registrar"),
	),
	"studies_request": (
		"Registration", "Status changes", "Approve interrupting or cancelling studies, or moving campus",
		("Registrar", "Registry Officer"),
	),
	"curriculum_version": (
		"Curriculum", "Curriculum versions", "Approve a curriculum version for the Senate",
		("Dean",),
	),
	"catalogue": (
		"Curriculum", "New courses and programmes", "Approve a faculty's proposed course or programme for the catalogue",
		("Dean",),
	),
	"curriculum_senate": (
		"Curriculum", "Senate approval", "Record the Senate's approval of a curriculum version",
		("Registrar",),
	),
	"assessment_plan": (
		"Examinations", "Assessment plans", "Approve or return a class's assessment plan",
		("Head of Department", "Dean"),
	),
	"moderation": (
		"Examinations", "Moderation", "Moderate submitted marks",
		("Head of Department", "Dean"),
	),
	"marks": (
		"Examinations", "Marks approval", "Approve moderated marks on the examination board's decision",
		("Examinations Officer",),
	),
	"results": (
		"Examinations", "Results", "Publish approved and supplementary results to students",
		("Examinations Officer",),
	),
	"result_amendment": (
		"Examinations", "Result amendments", "Approve a correction, re-mark or appeal of a published result on the examination board's decision",
		("Registrar",),
	),
	"exam_timetable": (
		"Examinations", "Examination timetable", "Publish an examination session's timetable",
		("Registrar",),
	),
	"recognition": (
		"Examinations", "Exemptions and credit transfers", "Approve an exemption from a module, or credit transferred from another institution",
		("Registrar",),
	),
	"graduation": (
		"Examinations", "Graduation", "Confirm that students have completed their programme",
		("Registrar",),
	),
	"research_board": (
		"Postgraduate research", "Research board decisions", "Record the board's approval of a research proposal, its examiners and the outcome of the examination",
		("Registrar", "Dean"),
	),
	"discipline_appeal": (
		"Student affairs", "Disciplinary appeals", "Record the appeal body's decision on an appeal",
		("Registrar",),
	),
	"academic_misconduct": (
		"Examinations", "Academic misconduct", "Decide a case of suspected cheating or plagiarism in the faculty, and its academic sanction",
		("Dean",),
	),
	"post_request": (
		"Human resources", "Position requests (Dean)", "Support or decline a head of department's request for a new post in the faculty",
		("Dean",),
	),
	"post_request_hr": (
		"Human resources", "Position requests (HR)", "Approve or decline a new post the Dean supports, and open its vacancy",
		("HR Manager",),
	),
	"salary_change": (
		"Human resources", "Salary changes", "Approve a change to a staff member's salary that someone else asked for",
		("HR Manager", "Bursar"),
	),
	"fee_waiver": (
		"Finance", "Fee waivers", "Approve, reject or withdraw a fee waiver",
		("Bursar",),
	),
	"sponsorship": (
		"Finance", "Sponsorships", "Approve a sponsorship before the student's fees move to the sponsor, or decline it",
		("Bursar",),
	),
	"fee_refund": (
		"Finance", "Fee refunds", "Approve or reject paying back a student's credit balance",
		("Bursar",),
	),
	"bursary_award": (
		"Finance", "Bursary awards", "Award a bursary to a student Financial Aid recommends, or decline it",
		("Bursar",),
	),
	"staff_claim": (
		"Finance", "Staff claims", "Approve a verified claim for part-time teaching, marking, invigilation or external examining",
		("Bursar", "Finance Officer"),
	),
	"cash_up": (
		"Finance", "Cash-ups", "Sign off a cashier's daily cash-up and its difference, or return it",
		("Finance Officer",),
	),
	"fee_correction": (
		"Finance", "Fee adjustments", "Approve reversing a payment, an adjustment to a student's fees or a payment arrangement the fees office asks for",
		("Finance Officer",),
	),
	"payroll": (
		"Finance", "Payroll", "Approve a month's payroll before payslips are released and staff are paid",
		("Bursar",),
	),
	"purchase": (
		"Finance", "Purchases", "Approve a purchase request over the Bursar's limit or over its unit's budget",
		("Bursar",),
	),
	"asset_disposal": (
		"Finance", "Asset disposals", "Approve writing off, selling or donating an asset",
		("Bursar",),
	),
	"access_academic": (
		"Staff access", "Academic positions", "Confirm giving or removing an academic, teaching or student-services position",
		("Registrar",),
	),
	"access_other": (
		"Staff access", "Executive, HR, operations and ICT positions", "Confirm giving or removing any other staff position",
		("Executive Management",),
	),
	"access_finance": (
		"Finance", "Finance positions", "Confirm giving or removing a finance position",
		("Bursar",),
	),
	"facility_booking": (
		"Campus facilities", "Facility bookings", "Approve bookings of rooms that need approval and of pool vehicles",
		("Facilities Manager",),
	),
}

#: positions the matrix offers: EduCore's staff roles, not the building blocks every employee has
POSITIONS = tuple(role for role, desk in ROLES.items() if desk and role not in ("University Staff", "Desk Access"))
POSITION_LABELS = {"Executive Management": "Executive Management (Vice-Chancellor, Pro-Vice-Chancellors)"}

#: approvals that act on a record through Frappe's own permissions: only positions whose job carries
#: that upstream role can open the record at all (an admission decision saves the Student Applicant)
NEEDS = {"admission_decision": "Academics User", "admission_reconsider": "Academics User"}


#: who keeps each area's approvals on the matrix: the Bursar the money and the campus's facilities (finance and
#: administration), the Registrar every academic approval. Nobody keeps both, so no one position can hand itself
#: the approvals of the other side.
KEEPERS = {"Finance": ("Bursar",), "Campus facilities": ("Bursar",)}
DEFAULT_KEEPERS = ("Registrar",)
#: positions an area's approvals can go to, where not every position may hold them: spending, writing off and
#: waiving the university's money stays with finance management and the executive
ELIGIBLE = {"Finance": ("Executive Management", "Bursar", "Finance Officer")}


def keepers(key: str) -> tuple[str, ...]:
	"""The positions that choose who gives this approval"""
	_check(key)
	return KEEPERS.get(APPROVALS[key][0], DEFAULT_KEEPERS)


def keeps(key: str, user: str | None = None) -> bool:
	return bool(set(frappe.get_roles(user)) & {*keepers(key), ALWAYS})


def positions_for(key: str) -> tuple[str, ...]:
	"""The positions that can be given this approval"""
	_check(key)
	out = POSITIONS
	area = ELIGIBLE.get(APPROVALS[key][0])
	if area:
		out = tuple(p for p in out if p in area)
	needed = NEEDS.get(key)
	if needed:
		jobs = all_positions()
		out = tuple(p for p in out if needed in jobs.get(p, ()))
	return out


def _check(key: str):
	if key not in APPROVALS:
		frappe.throw(_("Unknown approval {0}").format(key))


def _configured() -> dict[str, list[str]]:
	doc = frappe.get_cached_doc("Approval Matrix")
	rights: dict[str, list[str]] = {}
	for row in doc.rights:
		rights.setdefault(row.approval, []).append(row.role)
	return rights


def holders(key: str) -> tuple[str, ...]:
	"""The roles that may give this approval, the built-in Administrator included"""
	_check(key)
	roles = _configured().get(key) or list(APPROVALS[key][3])
	return (*roles, ALWAYS)


def holders_of(*keys: str) -> tuple[str, ...]:
	return tuple(dict.fromkeys(role for key in keys for role in holders(key)))


def can(key: str, user: str | None = None) -> bool:
	return bool(set(frappe.get_roles(user)) & set(holders(key)))


def users_holding(key: str) -> list[str]:
	"""The enabled logins holding this approval through a position (not merely as the built-in Administrator)"""
	roles = [r for r in holders(key) if r != ALWAYS]
	if not roles:
		return []
	users = frappe.get_all("Has Role", filters={"role": ("in", roles), "parenttype": "User"}, pluck="parent", distinct=True)
	return [u for u in users if u not in ("Administrator", "Guest") and frappe.db.get_value("User", u, "enabled")]


def unheld() -> list[str]:
	"""Approvals no enabled login holds: only the built-in Administrator could give them (a leaver held the last one)"""
	return [key for key in APPROVALS if not users_holding(key)]


def require(key: str, message: str | None = None):
	if not can(key):
		frappe.throw(message or _("You may not give this approval: {0}").format(_(APPROVALS[key][1])), frappe.PermissionError)


def mine(user: str | None = None) -> list[str]:
	"""The approvals this user holds"""
	roles = set(frappe.get_roles(user))
	return [key for key in APPROVALS if roles & set(holders(key))]


def is_default(key: str) -> bool:
	return not _configured().get(key)


def validate_matrix(doc):
	seen = set()
	for row in doc.rights:
		_check(row.approval)
		if row.role not in positions_for(row.approval):
			frappe.throw(_("{0} cannot be given this approval: {1}").format(row.role, _(APPROVALS[row.approval][1])))
		if (row.approval, row.role) in seen:
			frappe.throw(_("{0} is listed twice for {1}").format(row.role, _(APPROVALS[row.approval][1])))
		seen.add((row.approval, row.role))


def set_holders(key: str, roles: list[str]):
	"""Replaces the positions for one approval. An empty list goes back to the default."""
	_check(key)
	doc = frappe.get_doc("Approval Matrix")
	kept = [row for row in doc.rights if row.approval != key]
	doc.rights = []
	for row in kept:
		doc.append("rights", {"approval": row.approval, "role": row.role})
	for role in dict.fromkeys(roles):
		if role != ALWAYS:
			doc.append("rights", {"approval": key, "role": role})
	doc.save(ignore_permissions=True)


def after_save():
	# the cached matrix is otherwise refreshed only once the request commits
	frappe.clear_document_cache("Approval Matrix", "Approval Matrix")
	# the admission decisions run through a Frappe Workflow: its transitions follow the matrix. While the app
	# installs, Frappe saves this empty single before the roles exist; install and migrate sync the workflow anyway.
	if frappe.flags.in_install or not frappe.db.exists("Workflow", "EduCore Admission Decision"):
		return
	from educore.setup import workflows

	workflows.sync()
