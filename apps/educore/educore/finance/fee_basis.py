"""What the tuition follows, as each university sets it on its fee structures: the year, or the courses.

A Fee Structure (one per programme offering and year, educore.finance.student_fees) charges its tuition:

- Per year: the structure's fee lines are the year's fees, whatever the courses (where EduCore started).
- Per credit: the fee lines are charged once (registration, examination, levies); the tuition is the rate times
  the credits of the courses the student registers for.
- Per module: the same, the rate times the number of courses.

A course the student has taken before and not passed may have its own rate (a repeat rate), for universities that
charge repeats less (or more). An approved course change on fees per credit or module raises an extra invoice for
what is added and a credit note for what is dropped, by the refund schedule (educore.finance.refunds,
educore.api.v1.course_changes); on fees per year, a course change changes nothing.
"""

import frappe

from frappe import _
from frappe.utils import add_days, flt, fmt_money, getdate, nowdate

from educore.finance import taxes

PER_YEAR, PER_CREDIT, PER_MODULE = "Per year", "Per credit", "Per module"
BASES = (PER_YEAR, PER_CREDIT, PER_MODULE)
TUITION = "Tuition Fee"


def basis(structure) -> str:
	return structure.get("educore_fee_basis") or PER_YEAR


def per_course(structure) -> bool:
	return basis(structure) != PER_YEAR


def tuition_category(structure) -> str:
	return structure.get("educore_tuition_category") or TUITION


def validate(doc):
	"""On a Fee Structure: a rate, and the tuition left out of the fee lines charged once"""
	if basis(doc) not in BASES:
		frappe.throw(_("Choose how the tuition is charged"))
	if not per_course(doc):
		return
	doc.educore_tuition_category = tuition_category(doc)
	if not frappe.db.exists("Fee Category", doc.educore_tuition_category):
		frappe.throw(_("Choose the fee category the tuition is booked to"))
	if flt(doc.get("educore_unit_rate")) <= 0:
		frappe.throw(_("Enter the tuition {0}").format(_("per credit") if basis(doc) == PER_CREDIT else _("per module")))
	if flt(doc.get("educore_repeat_rate")) < 0:
		frappe.throw(_("The tuition for a repeated module cannot be negative"))
	if any(c.fees_category == doc.educore_tuition_category for c in doc.components):
		frappe.throw(
			_("Leave {0} out of the fee lines: it is worked out from the courses the student registers for").format(doc.educore_tuition_category)
		)


def _units(structure, course: str, student: str, program: str | None) -> float:
	from educore.registration import rules

	return flt(rules.credits(course, student, program)) if basis(structure) == PER_CREDIT else 1.0


def _repeats(student: str) -> set[str]:
	"""Courses the student has a result for that is not a pass: taking them again is a repeat"""
	from educore.registration import rules

	return {c for c, result in rules.results_by_course(student).items() if result != "Pass"}


def priced(structure, student: str, program: str | None, courses: list[str]) -> list[dict]:
	"""Each course with its units, whether it is a repeat and what it costs"""
	repeats = _repeats(student)
	rate = flt(structure.get("educore_unit_rate"))
	repeat_rate = flt(structure.get("educore_repeat_rate")) or rate
	out = []
	for course in courses:
		units = _units(structure, course, student, program)
		repeat = course in repeats
		out.append({"course": course, "units": units, "repeat": repeat, "rate": repeat_rate if repeat else rate, "amount": flt(units * (repeat_rate if repeat else rate), 2)})
	return out


def tuition_lines(structure, student: str, program: str | None, courses: list[str]) -> list[dict]:
	"""The invoice lines for the tuition: first attempts, and repeats where they cost something else"""
	unit = _("credits") if basis(structure) == PER_CREDIT else _("modules")
	groups: dict[tuple, float] = {}
	for p in priced(structure, student, program, courses):
		key = (p["repeat"], p["rate"])
		groups[key] = groups.get(key, 0) + p["units"]
	category = tuition_category(structure)
	lines = []
	for (repeat, rate), units in sorted(groups.items()):
		what = _("{0} {1} repeated") if repeat else _("{0} {1}")
		lines.append({"category": category, "description": f"{category}, {what.format(f'{units:g}', unit)}", "qty": units, "rate": rate})
	return lines


def estimate(structure_name: str | None, student: str | None, academic_year: str) -> float:
	"""The year's fees before the student registers: the lines charged once, with the tuition for the courses on their
	registration if they have one, else their year of study's courses not passed yet"""
	if not structure_name:
		return 0.0
	structure = frappe.get_cached_doc("Fee Structure", structure_name)
	fixed = flt(structure.total_amount)
	if not per_course(structure) or not student:
		return fixed
	from educore.registration import rules

	registration = frappe.db.get_value("Program Enrollment", {"student": student, "academic_year": academic_year, "docstatus": ("<", 2)})
	program = structure.program
	if registration:
		courses = frappe.get_all("Program Enrollment Course", filters={"parent": registration}, pluck="course")
	else:
		year = rules.year_of_study(student, academic_year)
		passed = {c for c, r in rules.results_by_course(student).items() if r == "Pass"}
		courses = [c["course"] for c in rules.curriculum(program, student) if c["year"] == year and c["course"] not in passed]
	return flt(fixed + sum(p["amount"] for p in priced(structure, student, program, courses)), 2)


def _item_row(invoice, category: str):
	return next((i for i in invoice.items if i.item_code == category), None)


def course_change(registration, adds: list[str], drops: list[str], reference: str) -> list[str]:
	"""Fees per credit or module: an extra invoice for the courses added and a credit note for those dropped, on the
	registration's year invoice. Returns what was made (none on fees per year, or before the year is invoiced)."""
	from educore.finance import student_fees

	invoice_name = frappe.db.get_value(
		"Sales Invoice", {"educore_program_enrollment": registration.name, "docstatus": 1, "is_return": 0}, "name"
	)
	structure_name = frappe.db.get_value("Sales Invoice", invoice_name, "educore_fee_structure") if invoice_name else None
	if not structure_name:
		return []
	structure = frappe.get_doc("Fee Structure", structure_name)
	if not per_course(structure):
		return []
	made = []
	with student_fees._as_system():
		invoice = frappe.get_doc("Sales Invoice", invoice_name)
		if adds:
			made.append(_extra_invoice(invoice, structure, registration, adds, reference))
		if drops:
			note = _drop_credit(invoice, structure, registration, drops, reference)
			if note:
				made.append(note)
	return made


def _extra_invoice(invoice, structure, registration, courses: list[str], reference: str) -> str:
	from educore.finance import student_fees

	posting_date = getdate(nowdate())
	student_fees.ensure_fiscal_year(posting_date, invoice.company)
	extra = frappe.new_doc("Sales Invoice")
	extra.update(
		{
			"customer": invoice.customer,
			"student": invoice.student,
			"company": invoice.company,
			"set_posting_time": 1,
			"posting_date": posting_date,
			"due_date": add_days(posting_date, student_fees.PAYMENT_DAYS),
			"debit_to": invoice.debit_to,
			"cost_center": invoice.cost_center,
			"campus": invoice.get("campus"),
			"educore_fee_structure": structure.name,
			"educore_adjusts_enrollment": registration.name,
			"remarks": _("Courses added, {0} ({1})").format(registration.academic_year, reference),
		}
	)
	_append_tuition(extra, structure, registration.student, registration.program, courses)
	taxes.apply(extra)
	extra.insert(ignore_permissions=True)
	extra.submit()
	return extra.name


def _append_tuition(invoice, structure, student: str, program: str | None, courses: list[str]):
	income = frappe.db.get_value("Fee Category Default", {"parent": tuition_category(structure), "company": structure.company}, "income_account")
	for line in tuition_lines(structure, student, program, courses):
		invoice.append(
			"items",
			{
				"item_code": line["category"],
				"item_name": line["category"],
				"description": line["description"],
				"qty": line["qty"],
				"rate": line["rate"],
				"cost_center": structure.cost_center,
				"income_account": income,
			},
		)


def drop_share(registration, course: str) -> float:
	"""The share of a dropped course's tuition credited back: the refund schedule, from its semester's start"""
	from educore.finance import refunds

	return refunds.drop_share(registration, course)


def _drop_credit(invoice, structure, registration, courses: list[str], reference: str) -> str | None:
	from educore.finance import student_fees

	amount = flt(
		sum(p["amount"] * drop_share(registration, p["course"]) for p in priced(structure, registration.student, registration.program, courses)),
		2,
	)
	item = _item_row(invoice, tuition_category(structure))
	if amount <= 0 or not item:
		return None
	return student_fees.credit_note(
		invoice,
		[(item, amount)],
		_("courses dropped ({0})").format(reference),
		educore_adjusts_enrollment=registration.name,
	)


def describe(names: list[str]) -> str:
	"""For the registration's comment: "Fees: invoiced N$ 1,200.00; credited N$ 600.00" """
	parts = []
	for name in names:
		doc = frappe.db.get_value("Sales Invoice", name, ["is_return", "grand_total", "currency"], as_dict=True)
		amount = fmt_money(abs(flt(doc.grand_total)), currency=doc.currency)
		parts.append(_("credited {0} ({1})").format(amount, name) if doc.is_return else _("invoiced {0} ({1})").format(amount, name))
	return _("Fees: {0}").format("; ".join(parts)) if parts else ""
