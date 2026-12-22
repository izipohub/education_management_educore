"""Holds and financial clearance.

- An office places a hold on a student with the reason and lifts it with a note; holds are kept as a history (Student
  Hold). Finance holds for money (a returned payment, a sponsor that withdrew, an unpaid fine); the Registry for its
  records (a missing certified document, a false declaration under investigation); Student Affairs while a
  disciplinary matter is open. Each office lifts only its own holds, and the student is told when one is placed.
- A student is financially cleared when they owe no more than the university allows at clearance (Registration
  Settings, clearance_max_owing) and no hold is active.
- What a hold or a lack of clearance stops, whichever office placed it: registration; recording the completion of the programme
  and printing the award certificate, when the university requires clearance for graduation (graduation_needs_clearance).
"""

import frappe
from frappe import _
from frappe.utils import flt, fmt_money, nowdate
from educore.institution import money

ACTIVE, LIFTED = "Active", "Lifted"
FINANCE, REGISTRY, STUDENT_AFFAIRS, ACCOMMODATION, LIBRARY = "Finance", "Registry", "Student Affairs", "Accommodation", "Library"

#: who places and lifts each office's holds
OFFICE_ROLES = {
	FINANCE: ("Bursar", "Finance Officer", "Student Fees Officer"),
	REGISTRY: ("Registrar", "Registry Officer"),
	STUDENT_AFFAIRS: ("Student Affairs Officer",),
	ACCOMMODATION: ("Accommodation Officer",),
	LIBRARY: ("Librarian",),
}


def office_of(user: str | None = None) -> str | None:
	"""The office whose holds this person places, if any"""
	roles = set(frappe.get_roles(user))
	return next((office for office, holders in OFFICE_ROLES.items() if roles & set(holders)), None)


def contact(office: str) -> str:
	return _("Contact {0}").format(_("the Registry") if office == REGISTRY else _(office))


def _nad(amount: float) -> str:
	return money.fmt(amount)


def owing(student: str) -> float:
	"""What the student owes on their invoices (a credit is not counted against a debt)"""
	return flt(
		frappe.db.sql(
			"select sum(outstanding_amount) from `tabSales Invoice` where docstatus = 1 and student = %s and outstanding_amount > 0",
			student,
		)[0][0],
		2,
	)


def owing_by_student(students: list[str]) -> dict[str, float]:
	"""What each student owes, in one query (the clearance list of a whole university)"""
	if not students:
		return {}
	rows = frappe.db.sql(
		"""select student, sum(outstanding_amount) from `tabSales Invoice`
		where docstatus = 1 and outstanding_amount > 0 and student in %(students)s group by student""",
		{"students": tuple(students)},
	)
	return {student: flt(total, 2) for student, total in rows}


def active_holds(student: str) -> list[dict]:
	return frappe.get_all(
		"Student Hold",
		filters={"student": student, "status": ACTIVE},
		fields=["name", "office", "reason", "placed_by", "placed_on"],
		order_by="placed_on asc, creation asc",
	)


def status(student: str, leave_out: str | None = None) -> dict:
	"""Cleared or not, and why not, in plain words; leave_out: an invoice not counted (a transcript's own fee, which
	stops the transcript by itself)"""
	settings = frappe.get_cached_doc("Registration Settings")
	owed = owing(student)
	if leave_out:
		owed = flt(owed - max(0.0, flt(frappe.db.get_value("Sales Invoice", leave_out, "outstanding_amount"))), 2)
	from educore.finance.corrections import covered

	# a payment arrangement the student keeps to covers part of what is owed (educore.finance.corrections)
	arranged = covered(student)
	holds = active_holds(student)
	reasons = [_("{0} hold: {1}").format(_(h.office), h.reason) for h in holds]
	if flt(owed - arranged, 2) > flt(settings.clearance_max_owing):
		reasons.insert(0, _("Fees owing: {0}").format(_nad(owed)))
	return {"cleared": not reasons, "owing": owed, "arranged": arranged, "holds": [{**h, "placed_on": str(h.placed_on)} for h in holds], "reasons": reasons}


def graduation_needs_clearance() -> bool:
	return bool(frappe.db.get_single_value("Registration Settings", "graduation_needs_clearance"))


def require_for_graduation(student: str, student_name: str | None = None):
	if not graduation_needs_clearance():
		return
	state = status(student)
	if not state["cleared"]:
		frappe.throw(
			_("{0} is not financially cleared: {1}").format(
				student_name or frappe.db.get_value("Student", student, "student_name"), "; ".join(state["reasons"])
			)
		)


def place(student: str, reason: str, office: str = FINANCE) -> str:
	reason = (reason or "").strip()
	if not reason:
		frappe.throw(_("Give the reason for the hold"))
	if office not in OFFICE_ROLES:
		frappe.throw(_("Unknown office {0}").format(office))
	doc = frappe.get_doc(
		{
			"doctype": "Student Hold",
			"student": student,
			"office": office,
			"reason": reason,
			"status": ACTIVE,
			"placed_by": frappe.session.user,
			"placed_on": nowdate(),
		}
	)
	doc.insert(ignore_permissions=True)
	from educore import notifications

	notifications.post(
		frappe.db.get_value("Student", student, "user"),
		_("{0} placed a hold on your studies").format(_("The Registry") if office == REGISTRY else _(office)),
		_("{0}. Until it is lifted you cannot register, and transcripts and graduation wait. {1}.").format(reason, contact(office)),
		record=doc,
	)
	return doc.name


def lift(name: str, note: str, office: str = FINANCE) -> None:
	note = (note or "").strip()
	if not note:
		frappe.throw(_("Say why the hold is lifted"))
	doc = frappe.get_doc("Student Hold", name)
	if doc.status != ACTIVE:
		frappe.throw(_("This hold is lifted already"))
	if (doc.office or FINANCE) != office:
		frappe.throw(_("Only {0} lifts this hold").format(_(doc.office)), frappe.PermissionError)
	doc.update({"status": LIFTED, "lifted_by": frappe.session.user, "lifted_on": nowdate(), "lift_note": note})
	doc.save(ignore_permissions=True)
