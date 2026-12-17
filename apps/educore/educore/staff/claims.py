"""Claims for work paid by the hour or by the piece: part-time teaching, marking, invigilation and external examining.

- The claimant submits a claim for a month: teaching hours against the classes they are allocated to (where the
  university requires that), scripts marked for a class, hours invigilated, or an external examiner's fee for an
  appointment. The rates are the university's (Institution Settings, educore.institution.rules); an examiner's fee is
  the one the Registrar set on the appointment.
- The work is verified by whoever saw it done: the Head of Department of the class's department for teaching and
  marking, the Examinations Officer for invigilation and external examining. A claim is never verified by its
  claimant; a verifier may return it with the reason, and the claimant corrects and submits it again.
- The holder of the "Staff claims" approval (finance; educore.access.approvals) approves the verified claim, never
  one they made or verified.
- An approved claim of a member of staff is paid in the next payroll the Payroll Officer prepares, as taxed
  earnings on the payslip (educore.staff.payroll); it is paid once that payroll is approved. An external examiner
  is not on the payroll: Finance pays the approved fee and records the payment reference.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt, get_first_day, getdate, now_datetime, nowdate

from educore.access import approvals
from educore.institution import rules

TEACHING, MARKING, INVIGILATION, EXAMINING = "Part-time teaching", "Marking", "Invigilation", "External examining"
KINDS = (TEACHING, MARKING, INVIGILATION, EXAMINING)
SUBMITTED, VERIFIED, APPROVED, PAID, RETURNED, WITHDRAWN = "Submitted", "Verified", "Approved", "Paid", "Returned", "Withdrawn"
APPROVAL = "staff_claim"
EXAMS = ("Examinations Officer",)
HOD = "Head of Department"
PAY_ROLES = ("Bursar", "Finance Officer")
RATE_FIELDS = {TEACHING: "claim_rate_teaching", MARKING: "claim_rate_marking", INVIGILATION: "claim_rate_invigilation"}


def _has(roles, user: str | None = None) -> bool:
	return bool(set(frappe.get_roles(user)) & set(roles))


def _save(doc):
	doc.flags.educore_write = True
	doc.insert(ignore_permissions=True) if doc.is_new() else doc.save(ignore_permissions=True)
	return doc


def _employee(user: str) -> str | None:
	return frappe.db.get_value("Employee", {"user_id": user, "status": "Active"})


def can_claim(user: str | None = None) -> bool:
	user = user or frappe.session.user
	return bool(_employee(user)) or "External Examiner" in frappe.get_roles(user)


def rates() -> dict:
	return {kind: flt(rules.number(field)) for kind, field in RATE_FIELDS.items()}


def my_classes(user: str | None = None) -> list[dict]:
	"""Classes the claimant is allocated to, this year and last"""
	from educore.academics.lecturers import instructors_of

	instructors = instructors_of(user or frappe.session.user)
	if not instructors:
		return []
	return frappe.db.sql(
		"""select distinct g.name, g.student_group_name, g.course, g.academic_year, c.department
		from `tabStudent Group Instructor` i join `tabStudent Group` g on g.name = i.parent
		left join `tabCourse` c on c.name = g.course
		where i.instructor in %s and g.group_based_on = 'Course' order by g.academic_year desc, g.student_group_name asc""",
		(instructors,),
		as_dict=True,
	)


def my_appointments(user: str | None = None) -> list[dict]:
	rows = frappe.get_all(
		"External Examiner Appointment",
		filters={"examiner": user or frappe.session.user},
		fields=["name", "course", "academic_year", "fee", "status"],
		order_by="academic_year desc",
	)
	for r in rows:
		r["claimed"] = bool(frappe.db.exists("Staff Claim", {"appointment": r.name, "status": ("not in", (RETURNED, WITHDRAWN))}))
	return rows


# --- the claimant ----------------------------------------------------------------------------------------------


def _lines(kind: str, lines: list[dict], user: str) -> tuple[list[dict], str | None]:
	"""Checked lines with rate and amount, and the department whose head verifies"""
	rate = rates().get(kind, 0)
	if rate <= 0:
		frappe.throw(_("The university has not set a rate for {0}").format(_(kind).lower()))
	own = {c.name: c for c in my_classes(user)}
	out, departments = [], set()
	for raw in lines or []:
		line = frappe._dict(raw)
		quantity = flt(line.quantity, 2)
		if quantity <= 0:
			frappe.throw(_("Each line needs its hours or scripts"))
		if not line.date:
			frappe.throw(_("Give the date of each line"))
		if getdate(line.date) > getdate(nowdate()):
			frappe.throw(_("Work is claimed once it is done"))
		group = line.student_group or None
		if kind in (TEACHING, MARKING):
			if not group or not frappe.db.exists("Student Group", group):
				frappe.throw(_("Choose the class for each line"))
			if (kind == MARKING or rules.on("claim_teaching_own_classes")) and group not in own:
				frappe.throw(_("{0} is not one of your classes").format(group))
			course = frappe.db.get_value("Student Group", group, "course")
			departments.add(frappe.db.get_value("Course", course, "department"))
		if kind == INVIGILATION and not (line.description or "").strip():
			frappe.throw(_("Say which examination you invigilated"))
		out.append(
			{
				"date": line.date,
				"student_group": group if kind in (TEACHING, MARKING) else None,
				"description": (line.description or "").strip()[:140] or None,
				"quantity": quantity,
				"rate": rate,
				"amount": flt(quantity * rate, 2),
			}
		)
	if not out:
		frappe.throw(_("Add the work you are claiming for"))
	if len(departments - {None}) > 1:
		frappe.throw(_("Claim for one department's classes at a time: each Head of Department verifies their own"))
	return out, next(iter(departments - {None}), None)


def submit(kind: str, period=None, lines: list[dict] | None = None, appointment: str | None = None, name: str | None = None) -> str:
	"""A new claim, or a returned one corrected and submitted again"""
	user = frappe.session.user
	if not can_claim(user):
		frappe.throw(_("Claims are made by members of staff and external examiners"), frappe.PermissionError)
	if kind not in KINDS:
		frappe.throw(_("Choose what the claim is for"))
	doc = frappe.get_doc("Staff Claim", name) if name else frappe.new_doc("Staff Claim")
	if name and (doc.claimant != user or doc.status != RETURNED):
		frappe.throw(_("Only your own returned claim is submitted again"), frappe.PermissionError)
	employee = _employee(user)
	if kind == EXAMINING:
		a = frappe.db.get_value("External Examiner Appointment", appointment, ["examiner", "fee", "academic_year", "course"], as_dict=True) if appointment else None
		if not a or a.examiner != user:
			frappe.throw(_("Choose one of your appointments"), frappe.PermissionError)
		if flt(a.fee) <= 0:
			frappe.throw(_("The Registrar has not set a fee for this appointment"))
		if frappe.db.exists("Staff Claim", {"appointment": appointment, "status": ("not in", (RETURNED, WITHDRAWN)), "name": ("!=", doc.name or "")}):
			frappe.throw(_("This appointment is claimed already"))
		checked = [{"date": nowdate(), "description": _("External examining, {0}, {1}").format(a.course, a.academic_year), "quantity": 1, "rate": flt(a.fee), "amount": flt(a.fee)}]
		department, period = None, nowdate()
	else:
		if not employee:
			frappe.throw(_("Only members of staff claim for teaching, marking or invigilation"), frappe.PermissionError)
		checked, department = _lines(kind, lines, user)
		months = {str(get_first_day(line["date"])) for line in checked}
		if len(months) > 1:
			frappe.throw(_("Claim for one month at a time"))
		period = months.pop()
		limit = cint(rules.number("claim_max_teaching_hours"))
		if kind == TEACHING and limit:
			earlier = flt(
				frappe.db.sql(
					"""select sum(l.quantity) from `tabStaff Claim Line` l join `tabStaff Claim` c on c.name = l.parent
					where c.claimant = %s and c.kind = %s and c.period = %s and c.status not in ('Returned', 'Withdrawn') and c.name != %s""",
					(user, TEACHING, period, doc.name or ""),
				)[0][0]
			)
			if earlier + sum(line["quantity"] for line in checked) > limit:
				frappe.throw(_("The university pays at most {0} teaching hours a month; {1} are claimed already").format(limit, earlier))
	doc.update(
		{
			"claimant": user,
			"claimant_name": frappe.utils.get_fullname(user),
			"employee": employee if kind != EXAMINING else None,
			"kind": kind,
			"period": get_first_day(period),
			"department": department,
			"appointment": appointment if kind == EXAMINING else None,
			"status": SUBMITTED,
			"submitted_on": now_datetime(),
			"verified_by": None,
			"verified_on": None,
			"return_reason": None,
		}
	)
	doc.set("lines", checked)
	doc.total = flt(sum(line["amount"] for line in checked), 2)
	_save(doc)
	_tell(verifiers(doc), _("Claim to verify: {0}").format(doc.claimant_name), _("{0}, {1}").format(_(doc.kind), frappe.format(doc.total, {"fieldtype": "Currency", "options": "NAD"})), doc, "verify")
	return doc.name


def withdraw(name: str):
	doc = frappe.get_doc("Staff Claim", name)
	if doc.claimant != frappe.session.user:
		frappe.throw(_("This is not your claim"), frappe.PermissionError)
	if doc.status not in (SUBMITTED, RETURNED):
		frappe.throw(_("A verified claim is withdrawn by asking the approver to return it"))
	doc.status = WITHDRAWN
	_save(doc)


def mine() -> list[dict]:
	return [_row(c) for c in frappe.get_all("Staff Claim", filters={"claimant": frappe.session.user}, fields=FIELDS, order_by="submitted_on desc", limit=50)]


# --- verifying and approving -----------------------------------------------------------------------------------


FIELDS = [
	"name", "claimant", "claimant_name", "employee", "kind", "period", "department", "appointment", "status", "total", "submitted_on",
	"verified_by", "verified_on", "approved_by", "approved_on", "return_reason", "payroll_run", "paid_reference", "paid_on",
]


def heads_of(department: str | None) -> list[str]:
	if not department:
		return []
	users = frappe.get_all("User Permission", filters={"allow": "Department", "for_value": department}, pluck="user", distinct=True)
	return [u for u in users if HOD in frappe.get_roles(u) and frappe.db.get_value("User", u, "enabled")]


def verifiers(doc) -> list[str]:
	if doc.kind in (TEACHING, MARKING):
		users = heads_of(doc.department)
	else:
		users = frappe.get_all("Has Role", filters={"role": ("in", EXAMS), "parenttype": "User"}, pluck="parent", distinct=True)
	return [u for u in users if u != doc.claimant]


def can_verify(doc, user: str | None = None) -> bool:
	user = user or frappe.session.user
	return doc.status == SUBMITTED and doc.claimant != user and user in verifiers(doc)


def can_approve(doc, user: str | None = None) -> bool:
	user = user or frappe.session.user
	return doc.status == VERIFIED and approvals.can(APPROVAL, user) and user not in (doc.claimant, doc.verified_by)


def can_pay(doc, user: str | None = None) -> bool:
	return doc.status == APPROVED and not doc.employee and _has(PAY_ROLES, user)


def _tell(users, subject: str, message: str, doc, tab: str):
	from educore import notifications

	for user in set(users):
		notifications.post(user, subject, message, f"/claims?tab={tab}", doc)


def verify(name: str):
	doc = frappe.get_doc("Staff Claim", name)
	if not can_verify(doc):
		frappe.throw(_("This claim is verified by {0}").format(_("the Head of Department") if doc.kind in (TEACHING, MARKING) else _("the Examinations Officer")), frappe.PermissionError)
	doc.update({"status": VERIFIED, "verified_by": frappe.session.user, "verified_on": now_datetime()})
	_save(doc)
	_tell([u for u in approvals.users_holding(APPROVAL) if u not in (doc.claimant, doc.verified_by)], _("Claim to approve: {0}").format(doc.claimant_name), _(doc.kind), doc, "approve")


def approve(name: str):
	doc = frappe.get_doc("Staff Claim", name)
	approvals.require(APPROVAL, _("You may not approve claims"))
	if doc.status != VERIFIED:
		frappe.throw(_("Only a verified claim is approved"))
	if frappe.session.user in (doc.claimant, doc.verified_by):
		frappe.throw(_("Someone other than the claimant and the verifier approves a claim"), frappe.PermissionError)
	doc.update({"status": APPROVED, "approved_by": frappe.session.user, "approved_on": now_datetime()})
	_save(doc)
	_tell([doc.claimant], _("Claim approved"), _("Paid in the next payroll") if doc.employee else _("Finance pays it"), doc, "mine")


def return_claim(name: str, reason: str):
	doc = frappe.get_doc("Staff Claim", name)
	if not (can_verify(doc) or can_approve(doc)):
		frappe.throw(_("You may not return this claim"), frappe.PermissionError)
	if not (reason or "").strip():
		frappe.throw(_("Say what needs correcting"))
	doc.update({"status": RETURNED, "return_reason": reason.strip()})
	_save(doc)
	_tell([doc.claimant], _("Claim returned"), doc.return_reason, doc, "mine")


def mark_paid(name: str, reference: str):
	"""An external examiner's approved fee, paid by Finance outside payroll"""
	doc = frappe.get_doc("Staff Claim", name)
	if not can_pay(doc):
		frappe.throw(_("Finance records the payment of an approved external examiner's claim"), frappe.PermissionError)
	if not (reference or "").strip():
		frappe.throw(_("Give the payment reference"))
	doc.update({"status": PAID, "paid_reference": reference.strip()[:140], "paid_on": nowdate()})
	_save(doc)
	_tell([doc.claimant], _("Claim paid"), doc.paid_reference, doc, "mine")


def _row(c, user: str | None = None) -> dict:
	doc = frappe._dict(c)
	return {
		**c,
		"lines": frappe.get_all("Staff Claim Line", filters={"parent": c["name"]}, fields=["date", "student_group", "description", "quantity", "rate", "amount"], order_by="idx asc"),
		"can_verify": can_verify(doc, user),
		"can_approve": can_approve(doc, user),
		"can_pay": can_pay(doc, user),
	}


def queue(user: str | None = None) -> dict:
	"""Claims waiting for this user: to verify, to approve, to pay outside payroll"""
	user = user or frappe.session.user
	out = {"verify": [], "approve": [], "pay": []}
	open_claims = frappe.get_all("Staff Claim", filters={"status": ("in", (SUBMITTED, VERIFIED, APPROVED))}, fields=FIELDS, order_by="submitted_on asc", limit=0)
	for c in open_claims:
		doc = frappe._dict(c)
		if can_verify(doc, user):
			out["verify"].append(_row(c, user))
		elif can_approve(doc, user):
			out["approve"].append(_row(c, user))
		elif can_pay(doc, user):
			out["pay"].append(_row(c, user))
	return out


# --- payroll ---------------------------------------------------------------------------------------------------


def for_payroll(period, run: str) -> dict[str, tuple[float, list[str]]]:
	"""Approved claims of staff for this month or earlier and not yet paid, by staff record: (total, claims). Claims
	this run took earlier are released first, so a recalculation takes them again."""
	end = frappe.utils.get_last_day(period)
	frappe.db.sql("update `tabStaff Claim` set payroll_run = null where payroll_run = %s and status = %s", (run, APPROVED))
	out: dict[str, tuple[float, list[str]]] = {}
	for c in frappe.get_all(
		"Staff Claim",
		filters={"status": APPROVED, "employee": ("is", "set"), "period": ("<=", end), "payroll_run": ("is", "not set")},
		fields=["name", "employee", "total"],
	):
		total, names = out.get(c.employee, (0.0, []))
		out[c.employee] = (flt(total + flt(c.total), 2), [*names, c.name])
	return out


def take(names: list[str], run: str):
	for name in names:
		frappe.db.set_value("Staff Claim", name, "payroll_run", run, update_modified=False)


def paid_in(run: str):
	"""The payroll is approved: its claims are paid"""
	for name in frappe.get_all("Staff Claim", filters={"payroll_run": run, "status": APPROVED}, pluck="name"):
		frappe.db.set_value("Staff Claim", name, {"status": PAID, "paid_on": nowdate()})
