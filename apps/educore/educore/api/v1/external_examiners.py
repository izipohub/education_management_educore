"""External examiners: the Registrar appoints them to a module for an academic year; they review its moderated marks.

An external examiner comes from another institution and checks that the marks meet the standard (QAA, UK Quality
Code, external expertise). In EduCore:

- The Registrar appoints a person to a module for one academic year, optionally on one campus, and ends the
  appointment. A member of staff or a student of the university cannot be appointed: the examiner is independent.
- The examiner signs in to the portal and sees only the classes of the modules they are appointed to, and only once
  the department has moderated the marks. They see student numbers and marks, not names or anything else of the
  student's record.
- While the marks wait for the examination board (Moderated), the examiner records a verdict, endorsed or concerns
  raised, with a report. They change no mark. The board sees the verdict on the sheet (educore.api.v1.examinations).
- The second sitting (supplementary and special examinations) is reviewed the same way, with its own verdict, once
  the department has moderated its marks (Examination Settings, supp_moderation).

Who the examiner is comes only from the session; no function takes an examiner as a parameter.
"""

import frappe
from frappe import _
from frappe.utils import flt, now_datetime, nowdate

from educore.academics import results

APPOINT_ROLES = ("Registrar",)
EXAMINER_ROLE = "External Examiner"
#: an examiner sees a class's marks once moderated, and may report until the board approves them
VISIBLE = ("Moderated", "Approved", "Published")
REPORTABLE = ("Moderated",)
VERDICTS = ("Endorsed", "Concerns raised")
#: roles that make someone part of the university, and so not an external examiner
INTERNAL_ROLES = ("University Staff", "Student", "Applicant", "System Manager")


def _require(roles, message=None):
	if not set(frappe.get_roles()) & set(roles):
		frappe.throw(message or _("Not permitted"), frappe.PermissionError)


# --- the Registrar ------------------------------------------------------------------------------------


def _row(a) -> dict:
	return {
		"name": a.name,
		"examiner": a.examiner,
		"examiner_name": a.examiner_name,
		"institution": a.institution,
		"course": a.course,
		"code": frappe.db.get_value("Course", a.course, "educore_course_code"),
		"academic_year": a.academic_year,
		"campus": a.campus,
		"fee": a.get("fee"),
		"status": a.status,
		"appointed_on": str(a.appointed_on) if a.appointed_on else None,
	}


@frappe.whitelist(methods=["GET"])
def appointments(academic_year: str | None = None) -> dict:
	_require(APPOINT_ROLES, _("External examiners are appointed by the Registrar"))
	years = sorted(frappe.get_all("Academic Year", pluck="name"), reverse=True)
	academic_year = academic_year or (years[0] if years else None)
	rows = frappe.get_all(
		"External Examiner Appointment",
		filters={"academic_year": academic_year},
		fields=["name", "examiner", "examiner_name", "institution", "course", "academic_year", "campus", "fee", "status", "appointed_on"],
		order_by="status asc, course asc",
	)
	return {
		"academic_year": academic_year,
		"academic_years": years,
		"rows": [_row(a) for a in rows],
		"courses": frappe.get_all("Course", fields=["name", "educore_course_code as code"], order_by="name asc", limit=0),
		"campuses": frappe.get_all("Campus", pluck="name", order_by="name asc"),
	}


def _examiner_user(email: str, full_name: str) -> str:
	email = (email or "").strip().lower()
	if not frappe.utils.validate_email_address(email):
		frappe.throw(_("{0} is not an email address").format(email))
	if frappe.db.exists("User", email):
		internal = set(frappe.get_roles(email)) & set(INTERNAL_ROLES)
		if internal:
			frappe.throw(_("{0} is a member of staff, a student or an applicant here: an external examiner comes from outside the university").format(email))
		user = frappe.get_doc("User", email)
		if EXAMINER_ROLE not in {r.role_profile for r in user.role_profiles}:
			user.append("role_profiles", {"role_profile": EXAMINER_ROLE})
			user.save(ignore_permissions=True)
		return user.name
	if not (full_name or "").strip():
		frappe.throw(_("Give the examiner's name"))
	first, _sep, last = full_name.strip().partition(" ")
	user = frappe.new_doc("User")
	user.update({"email": email, "first_name": first, "last_name": last, "user_type": "Website User", "send_welcome_email": 1})
	user.append("role_profiles", {"role_profile": EXAMINER_ROLE})
	user.insert(ignore_permissions=True)
	return user.name


@frappe.whitelist(methods=["POST"])
def appoint(
	email: str, course: str, academic_year: str, full_name: str | None = None, institution: str | None = None, campus: str | None = None, fee: float | None = None
) -> dict:
	"""Appoints an external examiner to a module for a year; a new examiner gets an account and an email to set a password"""
	_require(APPOINT_ROLES, _("External examiners are appointed by the Registrar"))
	for doctype, name in (("Course", course), ("Academic Year", academic_year)):
		if not name or not frappe.db.exists(doctype, name):
			frappe.throw(_("Choose the {0}").format(_(doctype).lower()))
	if campus and not frappe.db.exists("Campus", campus):
		frappe.throw(_("Choose the campus"))
	user = _examiner_user(email, full_name or "")
	if frappe.db.exists(
		"External Examiner Appointment", {"examiner": user, "course": course, "academic_year": academic_year, "status": "Active", "campus": campus or ("is", "not set")}
	):
		frappe.throw(_("{0} is already appointed to {1} for {2}").format(user, course, academic_year))
	doc = frappe.get_doc(
		{
			"doctype": "External Examiner Appointment",
			"examiner": user,
			"institution": (institution or "").strip() or None,
			"course": course,
			"academic_year": academic_year,
			"campus": campus or None,
			"fee": max(flt(fee), 0),
			"status": "Active",
			"appointed_by": frappe.session.user,
			"appointed_on": nowdate(),
		}
	).insert(ignore_permissions=True)
	return _row(doc)


@frappe.whitelist(methods=["POST"])
def end_appointment(name: str) -> dict:
	_require(APPOINT_ROLES, _("External examiners are appointed by the Registrar"))
	doc = frappe.get_doc("External Examiner Appointment", name)
	if doc.status != "Ended":
		doc.update({"status": "Ended", "ended_on": nowdate()})
		doc.save(ignore_permissions=True)
	return _row(doc)


# --- the examiner -------------------------------------------------------------------------------------


def _my_appointments() -> list:
	if EXAMINER_ROLE not in frappe.get_roles():
		frappe.throw(_("This page is for external examiners"), frappe.PermissionError)
	return frappe.get_all(
		"External Examiner Appointment",
		filters={"examiner": frappe.session.user, "status": "Active"},
		fields=["course", "academic_year", "campus"],
	)


def _appointed_to(group: str) -> bool:
	g = frappe.db.get_value("Student Group", group, ["course", "academic_year", "campus"], as_dict=True)
	if not g:
		return False
	return any(a.course == g.course and a.academic_year == g.academic_year and (not a.campus or a.campus == g.campus) for a in _my_appointments())


def _visible_sheet(group: str):
	"""The class's mark sheet, if this examiner is appointed to it and the department has moderated it"""
	if not _appointed_to(group):
		frappe.throw(_("You are not the external examiner for this class"), frappe.PermissionError)
	name = frappe.db.get_value("Mark Sheet", {"student_group": group, "status": ("in", VISIBLE)})
	if not name:
		frappe.throw(_("The marks for this class are not moderated yet"), frappe.PermissionError)
	return frappe.get_doc("Mark Sheet", name)


def verdict_of(doc) -> dict | None:
	"""The examiner's verdict on a mark sheet, for the examiner and the board"""
	if not doc or not doc.get("examiner_verdict"):
		return None
	return {
		"verdict": doc.examiner_verdict,
		"report": doc.examiner_report,
		"by": frappe.db.get_value("User", doc.examiner_by, "full_name") if doc.examiner_by else None,
		"on": str(doc.examiner_on) if doc.examiner_on else None,
	}


def supp_verdict_of(doc) -> dict | None:
	"""The examiner's verdict on the second sitting's moderated marks"""
	if not doc or not doc.get("supp_examiner_verdict"):
		return None
	return {
		"verdict": doc.supp_examiner_verdict,
		"report": doc.supp_examiner_report,
		"by": frappe.db.get_value("User", doc.supp_examiner_by, "full_name") if doc.supp_examiner_by else None,
		"on": str(doc.supp_examiner_on) if doc.supp_examiner_on else None,
	}


#: the second sitting's marks: the examiner sees them once moderated, and may report until the board publishes them
SUPP_VISIBLE = ("Moderated", "Published")


def _second_sitting(doc) -> dict | None:
	"""The second sitting's marks, student numbers only"""
	if doc.supp_status not in SUPP_VISIBLE:
		return None
	rows = []
	for e in doc.entries:
		sitting = results.second_sitting(e)
		if not sitting:
			continue
		published = not results.current_sitting(e)
		rows.append(
			{
				"student": e.student,
				"sitting": sitting,
				"first_final_mark": e.first_final_mark if e.get("first_result") else None,
				"exam_mark": results.sitting_mark(e, sitting),
				"final_mark": e.final_mark if published else None,
				"result": e.result if published else None,
			}
		)
	return {"status": doc.supp_status, "entries": rows, "examiner": supp_verdict_of(doc), "can_report": doc.supp_status == "Moderated"}


@frappe.whitelist(methods=["GET"])
def my_sheets() -> dict:
	"""The classes of the modules this examiner is appointed to, with where their marks stand"""
	rows = []
	for a in _my_appointments():
		filters = {"course": a.course, "academic_year": a.academic_year, "group_based_on": "Course", "disabled": 0}
		if a.campus:
			filters["campus"] = a.campus
		for g in frappe.get_all("Student Group", filters=filters, fields=["name", "course", "campus", "academic_year"], order_by="name asc"):
			sheet = frappe.db.get_value("Mark Sheet", {"student_group": g.name}, ["name", "status", "examiner_verdict", "supp_status", "supp_examiner_verdict"], as_dict=True)
			visible = bool(sheet and sheet.status in VISIBLE)
			rows.append({
				"group": g.name,
				"course": g.course,
				"code": frappe.db.get_value("Course", g.course, "educore_course_code"),
				"campus": g.campus,
				"academic_year": g.academic_year,
				"students": frappe.db.count("Student Group Student", {"parent": g.name, "active": 1}),
				# before moderation the examiner sees only that the marks are not ready
				"status": sheet.status if visible else "Not ready",
				"ready": visible,
				"verdict": sheet.examiner_verdict if visible else None,
				"to_review": visible
				and ((sheet.status in REPORTABLE and not sheet.examiner_verdict) or (sheet.supp_status == "Moderated" and not sheet.supp_examiner_verdict)),
			})
	return {"rows": rows}


@frappe.whitelist(methods=["GET"])
def sheet(group: str) -> dict:
	"""A moderated class's marks: student numbers and marks only"""
	doc = _visible_sheet(group)
	g = frappe.db.get_value("Student Group", group, ["course", "campus", "academic_year"], as_dict=True)
	return {
		"group": group,
		"course": g.course,
		"code": frappe.db.get_value("Course", g.course, "educore_course_code"),
		"campus": g.campus,
		"academic_year": g.academic_year,
		"status": doc.status,
		"entries": [
			{
				# the student number identifies the script; names and the rest of the record are not the examiner's
				"student": e.student,
				"ca_mark": results.mark(e.ca_mark),
				"exam_mark": results.mark(e.exam_mark),
				"final_mark": e.final_mark if e.result and e.result not in (results.NOT_ADMITTED, results.ABSENT) else None,
				"grade": e.grade,
				"result": e.result,
				"moderation_note": e.moderation_note,
				"moderated": bool(e.moderation_note),
			}
			for e in doc.entries
		],
		"summary": results.summary(doc),
		"rules": {f: results.settings().get(f) for f in ("ca_weight", "pass_mark", "supplementary_from")},
		"moderated_on": str(doc.moderated_on) if doc.moderated_on else None,
		"examiner": verdict_of(doc),
		"can_report": doc.status in REPORTABLE,
		"second_sitting": _second_sitting(doc),
	}


@frappe.whitelist(methods=["POST"])
def report(group: str, verdict: str, report: str | None = None) -> dict:
	"""The examiner's verdict on the moderated marks, for the board: endorsed, or concerns raised with what they are"""
	doc = _visible_sheet(group)
	if doc.status not in REPORTABLE:
		frappe.throw(_("The examination board has approved these marks: the review is closed"))
	if verdict not in VERDICTS:
		frappe.throw(_("Choose Endorsed or Concerns raised"))
	report = (report or "").strip() or None
	if verdict == "Concerns raised" and not report:
		frappe.throw(_("Say what the concerns are, for the examination board"))
	doc.db_set({"examiner_verdict": verdict, "examiner_report": report, "examiner_by": frappe.session.user, "examiner_on": now_datetime()})
	doc.add_comment("Workflow", _("External examiner: {0}").format(_(verdict)) + (f": {report}" if report else ""))
	return sheet(group)


@frappe.whitelist(methods=["POST"])
def report_supplementary(group: str, verdict: str, report: str | None = None) -> dict:
	"""The examiner's verdict on the second sitting's moderated marks, for the board"""
	doc = _visible_sheet(group)
	if doc.supp_status != "Moderated":
		frappe.throw(_("No second-sitting marks are waiting for your review"))
	if verdict not in VERDICTS:
		frappe.throw(_("Choose Endorsed or Concerns raised"))
	report = (report or "").strip() or None
	if verdict == "Concerns raised" and not report:
		frappe.throw(_("Say what the concerns are, for the examination board"))
	doc.db_set({"supp_examiner_verdict": verdict, "supp_examiner_report": report, "supp_examiner_by": frappe.session.user, "supp_examiner_on": now_datetime()})
	doc.add_comment("Workflow", _("External examiner on the second sitting: {0}").format(_(verdict)) + (f": {report}" if report else ""))
	return sheet(group)
