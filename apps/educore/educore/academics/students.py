"""Applicants, students and enrolments on programme offerings (doc_events on Education's DocTypes).

The offering carries the campus, mode of study and faculty/department into each record, so campus and
faculty User Permissions apply to applicants, students and enrolments without extra code. Education's own
"Enroll" action (education.education.api.enroll_student) keeps working: the offering and campus follow
the applicant into the Student and the Program Enrollment.
"""

import frappe
from frappe import _


def _offering(name):
	return frappe.get_cached_doc("Programme Offering", name) if name else None


def validate_applicant(doc, method=None):
	from educore.admissions import application

	status = doc.application_status or "Draft"
	if status == "Draft":
		# an online application being filled in: up to three ranked choices, the first under decision
		application.tidy_draft(doc)
	# points and eligibility are always recomputed, so neither can be typed in
	application.assess(doc)
	from educore.admissions.fees import set_fee

	set_fee(doc)

	offering = _offering(doc.get("educore_programme_offering"))
	if not offering:
		if status == "Draft":
			return
		frappe.throw(_("Choose the programme offering: the programme, campus and mode of study applied for"))
	doc.program = offering.program
	doc.campus = offering.campus
	doc.educore_mode_of_study = offering.mode_of_study
	if doc.is_new() and not offering.is_active:
		frappe.throw(_("{0} is not taking applications").format(offering.name))
	if doc.is_new() and status != "Draft":
		# a paper application captured by staff: only for a programme accredited for the intake
		_check_accreditation(doc)
	if not doc.is_new() and doc.has_value_changed("application_status"):
		before = doc.get_doc_before_save()
		# an online application must be complete to submit; a paper application staff capture was checked in person
		if before and before.application_status == "Draft" and status == "Applied" and doc.get("educore_applicant_user"):
			application.check_submission(doc)
			_check_accreditation(doc)
		_record_decision(doc, offering)


#: Decisions that need a written reason, and the decisions that are recorded with who and when
NEEDS_REASON = ("Rejected",)
DECISIONS = ("Approved", "Rejected")


def _intake_year(doc) -> str | None:
	if doc.get("student_admission"):
		return frappe.db.get_value("Student Admission", doc.student_admission, "academic_year") or doc.get("academic_year")
	return doc.get("academic_year")


def _check_accreditation(doc):
	"""Every programme applied for may take students for the intake (educore.academics.accreditation)"""
	from educore.academics import accreditation

	programmes = [doc.program] + [c.program for c in doc.get("educore_choices") or [] if c.program]
	for program in dict.fromkeys(p for p in programmes if p):
		accreditation.check_intake(program, _intake_year(doc))


def _record_decision(doc, offering):
	status = doc.application_status
	if status == "Approved":
		from educore.academics import accreditation

		accreditation.check_intake(doc.program, _intake_year(doc))
		from educore.admissions.application import decision_blockers

		blockers = decision_blockers(doc)
		if blockers:
			frappe.throw(_("Not ready to approve:") + "<br>" + "<br>".join(f"• {b}" for b in blockers))
		_check_intake_capacity(doc, offering)
		from educore.admissions import offers

		offers.on_approved(doc)
	if status in NEEDS_REASON and not (doc.get("educore_decision_reason") or "").strip():
		frappe.throw(_("Write the reason in Decision Notes before rejecting the application or withdrawing the offer"))
	if status in DECISIONS:
		doc.educore_decided_by = frappe.session.user
		doc.educore_decided_on = frappe.utils.now_datetime()
	elif status == "Applied":
		# reconsidered: the old decision no longer stands, and a new rejection needs a new reason;
		# the timeline keeps the history
		doc.educore_decided_by = None
		doc.educore_decided_on = None
		doc.educore_decision_reason = None
		from educore.admissions import offers

		offers.on_reconsidered(doc)


def _check_intake_capacity(doc, offering):
	if not offering.intake_capacity:
		return
	taken = frappe.db.count(
		"Student Applicant",
		{
			"educore_programme_offering": offering.name,
			"academic_year": doc.academic_year,
			"application_status": ("in", ("Approved", "Admitted")),
			"name": ("!=", doc.name),
		},
	)
	if taken >= offering.intake_capacity:
		frappe.throw(
			_("{0} is full for {1}: all {2} places are offered. Withdraw an offer or raise the intake capacity first.").format(
				offering.name, doc.academic_year, offering.intake_capacity
			)
		)


def validate_student(doc, method=None):
	if not doc.get("campus") and doc.student_applicant:
		doc.campus = frappe.db.get_value("Student Applicant", doc.student_applicant, "campus")
	# the next of kin on the application becomes the student's guardian, to be reached in an emergency
	if doc.is_new() and doc.student_applicant and not doc.get("guardians"):
		add_next_of_kin(doc)


#: Education's Student Guardian relations; any other relationship on the form is "Others"
GUARDIAN_RELATIONS = {"Mother": "Mother", "Father": "Father"}


def add_next_of_kin(student):
	"""A Guardian from the application's next of kin (name, phone, email), linked on the student"""
	kin = frappe.db.get_value(
		"Student Applicant",
		student.student_applicant,
		["educore_kin_name", "educore_kin_relationship", "educore_kin_phone", "educore_kin_email", "educore_kin_address"],
		as_dict=True,
	)
	if not kin or not kin.educore_kin_name:
		return
	guardian = frappe.get_doc(
		{
			"doctype": "Guardian",
			"guardian_name": kin.educore_kin_name,
			"mobile_number": kin.educore_kin_phone,
			"email_address": kin.educore_kin_email,
			"work_address": kin.educore_kin_address,
		}
	).insert(ignore_permissions=True)
	student.append(
		"guardians",
		{
			"guardian": guardian.name,
			"guardian_name": guardian.guardian_name,
			"relation": GUARDIAN_RELATIONS.get(kin.educore_kin_relationship, "Others"),
		},
	)


def copy_particulars(student: str):
	"""For a student registered before the particulars were kept: copy them from the application, with the guardian"""
	from educore.api.v1.apply import PERSONAL_FIELDS

	doc = frappe.get_doc("Student", student)
	if not doc.student_applicant:
		return
	applicant = frappe.get_doc("Student Applicant", doc.student_applicant)
	for field in PERSONAL_FIELDS:
		if field.startswith("educore_") and applicant.get(field) and not doc.get(field):
			doc.set(field, applicant.get(field))
	if not doc.get("guardians"):
		add_next_of_kin(doc)
	doc.flags.ignore_permissions = True
	doc.save()


def validate_enrollment(doc, method=None):
	if not doc.get("educore_programme_offering"):
		doc.educore_programme_offering = _offering_from_application(doc)
	offering = _offering(doc.get("educore_programme_offering"))
	if not offering:
		frappe.throw(_("Choose the programme offering the student is enrolled on"))
	if doc.program and doc.program != offering.program:
		frappe.throw(_("{0} is an offering of {1}, not of {2}").format(offering.name, offering.program, doc.program))
	doc.program = offering.program
	doc.campus = offering.campus
	doc.educore_mode_of_study = offering.mode_of_study
	doc.department = offering.department
	if not doc.get("educore_year_of_study") and doc.student and doc.academic_year:
		# the first year on admission; registration sets it for the years after (educore.registration.rules)
		from educore.registration.rules import year_of_study

		doc.educore_year_of_study = year_of_study(doc.student, doc.academic_year)


def on_enrollment_submit(doc, method=None):
	# the student's faculty/department follows their latest enrolment, so faculty users see them;
	# a student without a home campus takes the campus of their first enrolment
	values = {"department": doc.department}
	if not frappe.db.get_value("Student", doc.student, "campus"):
		values["campus"] = doc.campus
	frappe.db.set_value("Student", doc.student, values)

	# the year's fees, from the offering's fee structure
	from educore.finance.student_fees import invoice_enrollment

	invoice_enrollment(doc)


def _offering_from_application(doc):
	"""The offering the student applied for, when this enrolment is on the same programme"""
	applicant = frappe.db.get_value("Student", doc.student, "student_applicant")
	if not applicant:
		return None
	offering, program = frappe.db.get_value("Student Applicant", applicant, ["educore_programme_offering", "program"])
	return offering if program == doc.program else None
