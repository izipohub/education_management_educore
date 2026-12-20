"""Student cards, issued by the Registry.

- A card is issued for the academic year the student is registered for, with the photograph the Registry keeps. Each
  card has a number and is kept on file (Student Card): who issued it and when, and how many times it was printed.
- Printing again while the card is active (a printer jam, a faded print) reprints the same card, with a reason; each
  print is kept with who printed it and when. Reprints past the free ones (Registration Settings, free_card_reprints,
  default 1) are invoiced the replacement fee.
- Cards are issued and printed with POST only: opening a link never issues or prints one.
- A card is withdrawn when the student's studies end (cancelled, completed) or they are expelled; a suspended or
  expelled student's card does not verify, and no card is issued while a suspension or expulsion is in force.
- A new academic year renews the card free of charge; the old one is marked Replaced.
- A lost or damaged card is replaced: the old one is marked Lost or Replaced, with the reason, and the replacement
  fee the Bursar sets (Registration Settings, card_replacement_fee) is invoiced to the student's account.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt, now_datetime, nowdate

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
	from educore.academics import discipline

	if barred := discipline.in_force(student):
		frappe.throw(_("No card is issued to {0}: {1}").format(doc.student_name, barred[0]))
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


def free_reprints() -> int:
	"""Registration Settings' free reprints of a card, its default (1) while never saved"""
	value = frappe.db.sql("select value from `tabSingles` where doctype = 'Registration Settings' and field = 'free_card_reprints'")
	return cint(value[0][0]) if value and value[0][0] not in (None, "") else 1


def to_print(students: list[str], reason: str | None = None) -> list[tuple]:
	"""The cards to print for the students, each print recorded: a new card where there is none for the year, else
	the same card again, which needs a reason and, past the free reprints, is invoiced the replacement fee"""
	require()
	reason = (reason or "").strip()
	out = []
	for student in students:
		doc, pe = _check(student)
		card = active(student)
		again = bool(card and card.academic_year == pe.academic_year and cint(card.printed))
		if again and not reason:
			frappe.throw(_("{0}'s card {1} is already printed: say why it is printed again").format(doc.student_name, card.name))
		if not again:
			card = issue(student)
		out.append((doc, card))
		printed(card, reason if again else None)
	return out


def printed(card, reason: str | None = None) -> None:
	"""A print of the card, kept with who and when; a reprint past the free ones is invoiced"""
	card.reload()
	row = card.append("prints", {"printed_on": now_datetime(), "printed_by": frappe.session.user, "reason": reason})
	reprints = len(card.prints) - 1
	fee = flt(frappe.db.get_single_value("Registration Settings", "card_replacement_fee"))
	if reason and fee > 0 and reprints > free_reprints():
		from educore.finance import charges

		row.fee_invoice = charges.invoice(
			card.student, card.campus, FEE_ITEM, _("Student card reprint"), fee, _("Student card {0}, printed again: {1}").format(card.name, reason)
		)
	card.printed = cint(card.printed) + 1
	card.flags.ignore_permissions = True
	card.save()


def withdraw(student: str, reason: str) -> list[str]:
	"""The student's active cards withdrawn: they no longer verify"""
	names = frappe.get_all("Student Card", filters={"student": student, "status": ACTIVE}, pluck="name")
	for name in names:
		frappe.db.set_value("Student Card", name, {"status": WITHDRAWN, "replacement_reason": reason})
	return names


def on_student_update(doc, method=None):
	"""Student on_update: studies ended (the student disabled, or completed) withdraw the card"""
	if not doc.enabled and doc.has_value_changed("enabled"):
		withdraw(doc.name, _("Studies ended"))
	elif doc.get("educore_completed_on") and doc.has_value_changed("educore_completed_on"):
		withdraw(doc.name, _("Completed the {0}").format(doc.get("educore_completed_programme") or _("programme")))


def of_student(student: str) -> list[dict]:
	return [
		{**c, "issued_on": str(c.issued_on or ""), "valid_until": str(c.valid_until or ""), "prints": prints_of(c.name)}
		for c in frappe.get_all(
			"Student Card",
			filters={"student": student},
			fields=["name", "academic_year", "valid_until", "status", "issued_on", "issued_by", "replaces", "replacement_reason", "fee_invoice", "printed"],
			order_by="creation desc",
		)
	]


def prints_of(card: str) -> list[dict]:
	return [
		{**p, "printed_on": str(p.printed_on or "")}
		for p in frappe.get_all(
			"Student Card Print", filters={"parent": card, "parenttype": "Student Card"}, fields=["printed_on", "printed_by", "reason", "fee_invoice"], order_by="idx"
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
