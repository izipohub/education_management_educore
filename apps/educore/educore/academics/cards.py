"""Student cards, issued by the Registry.

- A card is issued for the academic year the student is registered for, with the photograph the Registry keeps. Each
  card has a number and is kept on file (Student Card): who issued it and when, and how many times it was printed.
- Printing again while the card is active (a printer jam, a faded print) reprints the same card.
- A new academic year renews the card free of charge; the old one is marked Replaced.
- A lost or damaged card is replaced: the old one is marked Lost or Replaced, with the reason, and the replacement
  fee the Bursar sets (Registration Settings, card_replacement_fee) is invoiced to the student's account.
"""

import frappe
from frappe import _
from frappe.utils import flt, nowdate

ACTIVE, REPLACED, LOST, WITHDRAWN = "Active", "Replaced", "Lost", "Withdrawn"
#: who issues, prints and replaces student cards
CARD_ROLES = ("Registrar", "Registry Officer")
FEE_ITEM = "Service Fee"


def require():
	if not set(frappe.get_roles()) & set(CARD_ROLES):
		frappe.throw(_("Student cards are issued by the Registry"), frappe.PermissionError)


def _registration(student: str):
	return frappe.db.get_value(
		"Program Enrollment",
		{"student": student, "docstatus": 1},
		["program", "academic_year"],
		as_dict=True,
		order_by="academic_year desc",
	)


def _check(student: str):
	doc = frappe.get_doc("Student", student)
	doc.check_permission("read")  # campus scope
	if not doc.enabled:
		frappe.throw(_("{0} is no longer a registered student").format(doc.student_name))
	if not doc.get("image"):
		frappe.throw(_("Add the student's photograph before printing the card"))
	pe = _registration(student)
	if not pe:
		frappe.throw(_("{0} is not registered for an academic year").format(doc.student_name))
	return doc, pe


def active(student: str):
	name = frappe.db.get_value("Student Card", {"student": student, "status": ACTIVE}, "name", order_by="creation desc")
	return frappe.get_doc("Student Card", name) if name else None


def _new(doc, pe, replaces: str | None = None, reason: str | None = None) -> "frappe.Document":
	card = frappe.get_doc(
		{
			"doctype": "Student Card",
			"student": doc.name,
			"student_name": doc.student_name,
			"campus": doc.get("campus"),
			"academic_year": pe.academic_year,
			"valid_until": frappe.db.get_value("Academic Year", pe.academic_year, "year_end_date"),
			"status": ACTIVE,
			"issued_by": frappe.session.user,
			"issued_on": nowdate(),
			"replaces": replaces,
			"replacement_reason": reason,
		}
	)
	card.insert(ignore_permissions=True)
	return card


def issue(student: str) -> "frappe.Document":
	"""The card to print: the active card for the year the student is registered for, or a new one (a renewal
	for a new year is free)"""
	doc, pe = _check(student)
	card = active(student)
	if card and card.academic_year == pe.academic_year:
		return card
	if card:
		card.db_set({"status": REPLACED, "replacement_reason": _("Renewed for {0}").format(pe.academic_year)})
		return _new(doc, pe, replaces=card.name, reason=_("Renewal for {0}").format(pe.academic_year))
	return _new(doc, pe)


def replace(student: str, reason: str, lost: bool = True, charge: bool = True) -> "frappe.Document":
	"""A new card for a lost or damaged one; the replacement fee is invoiced"""
	reason = (reason or "").strip()
	if not reason:
		frappe.throw(_("Give the reason for the replacement"))
	doc, pe = _check(student)
	old = active(student)
	if not old:
		frappe.throw(_("{0} has no card to replace; issue one instead").format(doc.student_name))
	old.db_set({"status": LOST if lost else REPLACED, "replacement_reason": reason})
	card = _new(doc, pe, replaces=old.name, reason=reason)
	fee = flt(frappe.db.get_single_value("Registration Settings", "card_replacement_fee")) if charge else 0
	if fee > 0:
		from educore.finance import charges

		card.db_set(
			"fee_invoice",
			charges.invoice(doc.name, doc.get("campus"), FEE_ITEM, _("Student card replacement"), fee, _("Student card {0}, replacing {1}").format(card.name, old.name)),
		)
	return card


def printed(card) -> None:
	card.db_set("printed", (card.printed or 0) + 1, update_modified=False)


def of_student(student: str) -> list[dict]:
	return [
		{**c, "issued_on": str(c.issued_on or ""), "valid_until": str(c.valid_until or "")}
		for c in frappe.get_all(
			"Student Card",
			filters={"student": student},
			fields=["name", "academic_year", "valid_until", "status", "issued_on", "issued_by", "replaces", "replacement_reason", "fee_invoice", "printed"],
			order_by="creation desc",
		)
	]


def waiting(campus: str | None = None) -> dict:
	"""Students registered for the latest year without a card for it: those with a photograph are ready to print,
	the others wait for one. Campus scope applies."""
	from educore.access.scope import campuses

	allowed = list(campuses())
	if campus:
		allowed = [c for c in allowed if c == campus]
	year = frappe.db.get_value("Program Enrollment", {"docstatus": 1}, "academic_year", order_by="academic_year desc")
	if not year or not allowed:
		return {"academic_year": year, "ready": [], "no_photo": []}
	rows = frappe.db.sql(
		"""select s.name, s.student_name, s.campus, s.image, pe.program
		from `tabProgram Enrollment` pe join `tabStudent` s on s.name = pe.student
		where pe.docstatus = 1 and pe.academic_year = %(year)s and s.enabled = 1 and s.campus in %(campuses)s
		and not exists (select 1 from `tabStudent Card` c where c.student = s.name and c.status = 'Active' and c.academic_year = %(year)s)
		order by s.student_name""",
		{"year": year, "campuses": tuple(allowed)},
		as_dict=True,
	)
	strip = lambda r: {k: r[k] for k in ("name", "student_name", "campus", "program")}  # noqa: E731
	return {
		"academic_year": year,
		"ready": [strip(r) for r in rows if r.image],
		"no_photo": [strip(r) for r in rows if not r.image],
	}
