"""The sponsor's page: the students it pays for, its invoices and statement, each student's progress, and confirming a
student's sponsorship or asking to end it.

The Financial Aid Officer (or the Bursar) gives a sponsor its login, made from the sponsor's email; one login per
sponsor (Sponsor.portal_user). A sponsor never ends a sponsorship itself: ending one cancels invoices and credit
notes, which Financial Aid does (educore.finance.sponsors.withdraw) once the sponsor asks. Whether sponsors see
results, and whether they sign in at all, is the university's choice (Institution Settings).
"""

import frappe
from frappe import _
from frappe.utils import flt, now_datetime

from educore.finance import sponsors as sponsorship
from educore.institution import rules

POSITION = "Sponsor"
#: who gives and takes away a sponsor's login, and hears when a sponsor asks to end a sponsorship
LOGIN_ROLES = ("Financial Aid Officer", "Bursar")


def sponsor_of(user: str | None = None) -> str | None:
	return frappe.db.get_value("Sponsor", {"portal_user": user or frappe.session.user, "disabled": 0}, "name")


def _mine() -> str:
	sponsor = sponsor_of()
	if not sponsor or not rules.on("sponsor_logins"):
		frappe.throw(_("This page is for sponsors"), frappe.PermissionError)
	return sponsor


def _require_staff():
	if not set(frappe.get_roles()) & set(LOGIN_ROLES):
		frappe.throw(_("Sponsor logins are given by Financial Aid"), frappe.PermissionError)


def give_login(sponsor: str) -> dict:
	from educore.access import portal_logins

	_require_staff()
	if not rules.on("sponsor_logins"):
		frappe.throw(_("The university does not give sponsors a login"))
	doc = frappe.get_doc("Sponsor", sponsor)
	if doc.disabled:
		frappe.throw(_("{0} is no longer a sponsor").format(doc.sponsor_name))
	if doc.portal_user and frappe.db.get_value("User", doc.portal_user, "enabled") and POSITION in frappe.get_roles(doc.portal_user):
		return {"user": doc.portal_user, "already": True}
	if not doc.email:
		frappe.throw(_("{0} has no email address: add it first").format(doc.sponsor_name))
	other = frappe.db.get_value("Sponsor", {"portal_user": doc.email.strip().lower(), "name": ("!=", sponsor)}, "sponsor_name")
	if other:
		frappe.throw(_("{0} already signs in for {1}").format(doc.email, other))
	user = portal_logins.give(doc.email, doc.contact_person or doc.sponsor_name, POSITION)
	frappe.db.set_value("Sponsor", sponsor, "portal_user", user)
	doc.add_comment("Info", _("Login given to {0}").format(user))
	return {"user": user, "already": False}


def take_login(sponsor: str) -> dict:
	from educore.access import portal_logins

	_require_staff()
	user = frappe.db.get_value("Sponsor", sponsor, "portal_user")
	if user:
		portal_logins.take(user, POSITION)
		frappe.db.set_value("Sponsor", sponsor, "portal_user", None)
		frappe.get_doc("Sponsor", sponsor).add_comment("Info", _("Login taken away from {0}").format(user))
	return {"user": None}


def _progress(student: str, academic_year: str) -> dict:
	"""Published results for the year (educore.academics.results): modules, modules passed, credits earned"""
	from educore.academics import results

	rows = [r for r in results.published_of(student) if r.academic_year == academic_year]
	passed = [r for r in rows if r.result == results.PASS]
	return {
		"results": len(rows),
		"passed": len(passed),
		"credits": flt(sum(flt(r.credits) for r in passed)),
		"modules": [{"code": r.code, "course": r.course, "grade": r.grade, "result": r.result} for r in rows],
	}


def overview(academic_year: str | None = None) -> dict:
	from educore.api.v1.sponsors import _cover_label, _current_year, _owing

	sponsor = _mine()
	doc = frappe.get_doc("Sponsor", sponsor)
	years = sorted({y for y in frappe.get_all("Sponsorship", filters={"sponsor": sponsor}, pluck="academic_year", distinct=True) if y}, reverse=True)
	academic_year = academic_year if academic_year in years else (_current_year(years) if years else None)
	see_results = rules.on("sponsors_see_results")
	students = []
	for s in frappe.get_all(
		"Sponsorship",
		filters={"sponsor": sponsor, "academic_year": academic_year},
		fields=[
			"name", "student", "student_name", "cover_type", "cover_value", "amount", "status", "sponsor_reference",
			"sponsor_invoice", "sponsor_confirmed_on", "end_requested_on", "end_reason",
		],
		order_by="student_name asc",
	):
		enrolment = frappe.db.get_value(
			"Program Enrollment",
			{"student": s.student, "academic_year": academic_year, "docstatus": 1},
			["program", "educore_year_of_study as year_of_study"],
			as_dict=True,
		) or frappe._dict()
		students.append(
			{
				"sponsorship": s.name,
				"student": s.student,
				"name": s.student_name,
				"reference": s.sponsor_reference,
				"cover": _cover_label(s),
				"status": s.status,
				"amount": flt(s.amount),
				"owing": flt(frappe.db.get_value("Sales Invoice", s.sponsor_invoice, "outstanding_amount")) if s.sponsor_invoice else 0.0,
				"program": enrolment.program,
				"year_of_study": enrolment.year_of_study,
				"confirmed_on": str(s.sponsor_confirmed_on) if s.sponsor_confirmed_on else None,
				"end_requested_on": str(s.end_requested_on) if s.end_requested_on else None,
				"end_reason": s.end_reason,
				"progress": _progress(s.student, academic_year) if see_results and s.status != sponsorship.WITHDRAWN else None,
			}
		)
	invoices = (
		frappe.get_all(
			"Sales Invoice",
			filters={"customer": doc.customer, "docstatus": 1},
			fields=["name", "posting_date", "due_date", "grand_total", "outstanding_amount", "status"],
			order_by="posting_date desc",
			limit=100,
		)
		if doc.customer
		else []
	)
	payments = (
		frappe.get_all(
			"Payment Entry",
			filters={"party_type": "Customer", "party": doc.customer, "docstatus": 1, "payment_type": "Receive"},
			fields=["name", "posting_date", "paid_amount", "reference_no"],
			order_by="posting_date desc",
			limit=50,
		)
		if doc.customer
		else []
	)
	return {
		"sponsor": {"number": doc.name, "name": doc.sponsor_name, "contact": doc.contact_person},
		"academic_year": academic_year,
		"academic_years": years,
		"students": students,
		"invoices": [{**i, "posting_date": str(i.posting_date), "due_date": str(i.due_date)} for i in invoices],
		"payments": [{**p, "posting_date": str(p.posting_date)} for p in payments],
		"owing": _owing(doc.customer),
		"sees_results": see_results,
	}


def _own_sponsorship(name: str):
	doc = frappe.get_doc("Sponsorship", name)
	if doc.sponsor != _mine():
		frappe.throw(_("This is not one of your students"), frappe.PermissionError)
	if doc.status == sponsorship.WITHDRAWN:
		frappe.throw(_("This sponsorship has ended"))
	return doc


def _tell_financial_aid(doc, subject: str, message: str):
	from educore.notifications import post

	users = frappe.get_all(
		"Has Role", filters={"role": "Financial Aid Officer", "parenttype": "User"}, pluck="parent", distinct=True
	)
	for user in users:
		if frappe.db.get_value("User", user, "enabled"):
			post(user, subject, message, f"/sponsors/{doc.sponsor}", doc)


def confirm(name: str) -> dict:
	doc = _own_sponsorship(name)
	if not doc.sponsor_confirmed_on:
		frappe.db.set_value("Sponsorship", name, "sponsor_confirmed_on", now_datetime())
		doc.add_comment("Info", _("Confirmed by the sponsor"))
	return overview(doc.academic_year)


def ask_to_end(name: str, reason: str) -> dict:
	doc = _own_sponsorship(name)
	reason = (reason or "").strip()
	if not reason:
		frappe.throw(_("Say why the sponsorship should end"))
	frappe.db.set_value("Sponsorship", name, {"end_requested_on": now_datetime(), "end_reason": reason})
	doc.add_comment("Info", _("The sponsor asked to end this sponsorship: {0}").format(reason))
	_tell_financial_aid(
		doc,
		_("{0} asks to end the sponsorship of {1}").format(doc.sponsor_name, doc.student_name),
		reason,
	)
	return overview(doc.academic_year)


def end_requests() -> int:
	"""Sponsorships whose sponsor asked to end them and Financial Aid has not yet withdrawn"""
	return frappe.db.count("Sponsorship", {"end_requested_on": ("is", "set"), "status": ("!=", sponsorship.WITHDRAWN)})


def sees_student(student: str, user: str | None = None) -> bool:
	"""The signed-in sponsor pays for this student (now or in a year shown on its page) and may see results"""
	sponsor = sponsor_of(user)
	if not sponsor or not rules.on("sponsor_logins") or not rules.on("sponsors_see_results"):
		return False
	return bool(frappe.db.exists("Sponsorship", {"sponsor": sponsor, "student": student, "status": ("!=", sponsorship.WITHDRAWN)}))
