"""Student records, for the registry: the list of students and one student's record.

Reads go through frappe.get_list and the student's own read permission, so campus and faculty User Permissions
apply: a Windhoek registry officer sees Windhoek's students only. The only writes are holds: the Registry and Student
Affairs place and lift their own (educore.finance.clearance).
"""

import frappe
from frappe import _
from frappe.utils import flt

from educore.academics import history
from educore.api import paging
from educore.api.v1.apply import PERSONAL_FIELDS
from educore.registration import rules as registration_rules

#: who opens student records in the app
RECORD_ROLES = (
	"Registrar",
	"Registry Officer",
	"Faculty Officer",
	"Dean",
	"Head of Department",
	"Campus Director",
	"Executive Management",
	# read only, for their own work: examinations, student support, sponsored students
	"Examinations Officer",
	"Student Affairs Officer",
	"Financial Aid Officer",
	# contact details and support needs of residence applicants and residents (only those: _residence_only)
	"Accommodation Officer",
	# who the student is and their holds, to place and lift the library's (educore.finance.library)
	"Librarian",
	)


#: what each part of the record needs; everyone in RECORD_ROLES sees who the student is, their registration, their
#: contact details and next of kin, holds and history. A part someone may not see is not sent at all.
PARTS = {
	"results": (
		"Registrar", "Registry Officer", "Faculty Officer", "Dean", "Head of Department", "Campus Director",
		"Executive Management", "Examinations Officer", "Student Affairs Officer", "Financial Aid Officer",
	),
	"attendance": (
		"Registrar", "Registry Officer", "Faculty Officer", "Dean", "Head of Department", "Campus Director",
		"Executive Management", "Examinations Officer", "Student Affairs Officer",
	),
	"fees": ("Registrar", "Registry Officer", "Faculty Officer", "Campus Director", "Executive Management", "Financial Aid Officer"),
	"requests": ("Registrar", "Registry Officer", "Faculty Officer", "Dean", "Student Affairs Officer"),
	"discipline": ("Registrar", "Dean", "Student Affairs Officer"),
	# identity numbers, nationality, language, the application's documents
	"particulars": ("Registrar", "Registry Officer", "Faculty Officer", "Student Affairs Officer", "Financial Aid Officer"),
	"documents": ("Registrar", "Registry Officer", "Faculty Officer"),
	"support": ("Registrar", "Registry Officer", "Student Affairs Officer", "Accommodation Officer"),
}


#: who approves a student's accommodations (Student Affairs, which keeps disability support), and who else reads them
#: for their own work; lecturers read them on their class lists (educore.api.v1.teaching)
ACCOMMODATION_ROLES = ("Student Affairs Officer",)
ACCOMMODATION_READERS = ("Registrar", "Registry Officer", "Examinations Officer", "Student Affairs Officer")
ACCOMMODATIONS_MAX = 500

#: who keeps the student's official photo (the one on the student card)
PHOTO_ROLES = ("Registrar", "Registry Officer")
PHOTO_TYPES, PHOTO_MB = (".jpg", ".jpeg", ".png"), 2

#: particulars everyone who opens the record sees
CONTACT_FIELDS = ("educore_title", "educore_postal_address", "educore_alternative_phone")


def parts_seen(user: str | None = None) -> set[str]:
	roles = set(frappe.get_roles(user))
	return {part for part, holders in PARTS.items() if roles & set(holders)}


def _residence_only() -> bool:
	"""The Accommodation Officer, and no other records role: reads only applicants and residents"""
	return set(frappe.get_roles()) & set(RECORD_ROLES) == {"Accommodation Officer"}


def _require_records_role():
	if not set(frappe.get_roles()) & set(RECORD_ROLES):
		frappe.throw(_("Student records are for the registry and faculty offices"), frappe.PermissionError)


def _latest_enrolment(student: str) -> dict | None:
	return frappe.db.get_value(
		"Program Enrollment",
		{"student": student, "docstatus": 1},
		["name", "program", "educore_programme_offering as offering", "academic_year", "educore_year_of_study as year_of_study"],
		as_dict=True,
		order_by="academic_year desc, enrollment_date desc",
	)


def _owing(student: str) -> float:
	return flt(
		frappe.db.sql(
			"select sum(outstanding_amount) from `tabSales Invoice` where docstatus = 1 and student = %s and outstanding_amount > 0", student
		)[0][0]
	)


@frappe.whitelist(methods=["GET"])
def students(
	search: str | None = None,
	campus: str | None = None,
	program: str | None = None,
	standing: str | None = None,
	status: str = "Active",
	start: int = 0,
	page_length: int = paging.PAGE_LENGTH,
) -> dict:
	"""The students this user may see, newest first, one page at a time, with their programme, year and what they owe.
	total counts every student the filters match, so the list can say how many there are past this page"""
	_require_records_role()
	start, page_length = paging.window(start, page_length)
	filters = [["Student", "enabled", "=", 1 if status == "Active" else 0]]
	if _residence_only():
		from educore.facilities.residences import students_in_residence_records

		filters.append(["Student", "name", "in", students_in_residence_records() or [""]])
	if campus:
		filters.append(["Student", "campus", "=", campus])
	if standing:
		filters.append(["Student", "educore_academic_standing", "=", standing])
	if program:
		# in the query, not after it, so a page is always full and the total is right
		filters.append(["Student", "name", "in", _students_in(program) or [""]])
	or_filters = None
	if search:
		like = f"%{search.strip()}%"
		or_filters = [["student_name", "like", like], ["name", "like", like], ["educore_national_id", "like", like]]
	rows = frappe.get_list(
		"Student",
		filters=filters,
		or_filters=or_filters,
		fields=["name", "student_name", "campus", "student_email_id", "educore_academic_standing as standing", "joining_date"],
		order_by="joining_date desc, name desc",
		limit_start=start,
		limit_page_length=page_length,
	)
	total = paging.total("Student", filters, or_filters)
	out = []
	for row in rows:
		enrolment = _latest_enrolment(row.name) or {}
		out.append({**row, **{k: enrolment.get(k) for k in ("program", "offering", "academic_year", "year_of_study")}, "owing": _owing(row.name)})
	return {
		"rows": out,
		"total": total,
		"start": start,
		"page_length": page_length,
		"campuses": frappe.get_list("Campus", pluck="name", order_by="name asc", limit=0),
		"programmes": frappe.get_all("Program", filters={"educore_programme_code": ("is", "set")}, pluck="name", order_by="name asc"),
		"standings": [o for o in (frappe.get_meta("Student").get_field("educore_academic_standing").options or "").split("\n") if o],
	}


def _students_in(program: str) -> list[str]:
	"""Students whose latest enrolment is on this programme: one who changed programme shows under the new one only"""
	return [
		r[0]
		for r in frappe.db.sql(
			"""select pe.student from `tabProgram Enrollment` pe
			where pe.docstatus = 1 and pe.program = %(program)s
			and not exists (
				select 1 from `tabProgram Enrollment` later
				where later.student = pe.student and later.docstatus = 1 and later.name != pe.name
				and (later.academic_year > pe.academic_year
					or (later.academic_year = pe.academic_year and later.enrollment_date > pe.enrollment_date))
			)""",
			{"program": program},
		)
	]


@frappe.whitelist(methods=["GET"])
def student(name: str) -> dict:
	"""One student's record: who they are, their next of kin, every year's registration, fees and documents"""
	_require_records_role()
	doc = frappe.get_doc("Student", name)
	doc.check_permission("read")  # campus and faculty scope
	if _residence_only():
		from educore.facilities.residences import students_in_residence_records

		if name not in students_in_residence_records():
			frappe.throw(_("The Accommodation Officer reads the records of residence applicants and residents"), frappe.PermissionError)

	enrolments = []
	for pe in frappe.get_all(
		"Program Enrollment",
		filters={"student": name, "docstatus": ("<", 2)},
		fields=[
			"name", "program", "educore_programme_offering as offering", "campus", "academic_year",
			"educore_year_of_study as year_of_study", "enrollment_date", "docstatus",
			"educore_registration_status as registration_status",
		],
		order_by="academic_year desc, enrollment_date desc",
	):
		when = registration_rules.semesters(pe.program, name)
		courses = sorted(
			(
				{"course": c.course, "course_name": c.course_name, "credits": registration_rules.credits(c.course, name, pe.program), "semester": when.get(c.course, "Year")}
				for c in frappe.get_doc("Program Enrollment", pe.name).courses
			),
			key=lambda c: (registration_rules.SEMESTER_ORDER.get(c["semester"], 9), c["course_name"]),
		)
		enrolments.append({
			**pe,
			"status": "Registered" if pe.docstatus == 1 else (pe.registration_status or "Draft"),
			"courses": courses,
			"credits": sum(c["credits"] for c in courses),
		})

	sees = parts_seen()
	from educore.access import record_access

	record_access.record(doc.name, doc.student_name, sees)
	invoices = (
		frappe.get_all(
			"Sales Invoice",
			filters={"student": name, "docstatus": 1},
			fields=["name", "posting_date", "grand_total", "outstanding_amount", "status"],
			order_by="posting_date desc",
		)
		if "fees" in sees
		else []
	)
	owing = flt(sum(max(flt(i.outstanding_amount), 0) for i in invoices), 2)
	results = _results(name) if "results" in sees else None
	attendance = _attendance(name) if "attendance" in sees else None
	particulars = {
		field: str(doc.get(field)) if field == "educore_passport_expiry" and doc.get(field) else doc.get(field)
		for field in PERSONAL_FIELDS
		if field.startswith("educore_")
	}
	if "particulars" not in sees:
		# how to reach them and their next of kin, which everyone who opens the record may need
		particulars = {k: v for k, v in particulars.items() if k in CONTACT_FIELDS or k.startswith("educore_kin_") or k.startswith("educore_fee_payer")}
	if "fees" not in sees:
		particulars = {k: v for k, v in particulars.items() if not k.startswith("educore_fee_payer")}
	if "support" not in sees:
		particulars = {k: v for k, v in particulars.items() if k not in ("educore_disability", "educore_support_needs")}
	else:
		particulars.update({k: doc.get(k) for k in ("educore_disability", "educore_support_needs")})
	# approved accommodations: for those who provide them as well as those who support the student
	if "support" in sees or set(frappe.get_roles()) & set(ACCOMMODATION_READERS):
		particulars["educore_accommodations"] = doc.get("educore_accommodations")
	from educore.academics.student_access import is_minor

	minor = is_minor(doc.date_of_birth)
	guardians = []
	for row in doc.guardians:
		g = frappe.db.get_value("Guardian", row.guardian, ["mobile_number", "email_address", "work_address", "user"], as_dict=True) or {}
		guardians.append({
			"guardian": row.guardian, "has_login": bool(g.get("user")),
			"name": row.guardian_name, "relation": row.relation, "phone": g.get("mobile_number"), "email": g.get("email_address"), "address": g.get("work_address"),
			# whether the guardian may see the student's records: under 18, or the student shares them (educore.academics.student_access)
			"sees_records": minor or bool(row.get("educore_shares_records")),
		})
	holds = _holds(name)
	cases = _cases(name) if "discipline" in sees else None
	studies = {
		"left_on": str(doc.educore_left_on) if doc.get("educore_left_on") else None,
		"interrupted_until": doc.get("educore_interrupted_until"),
		"note": doc.get("educore_left_reason"),
	}

	return {
		"name": doc.name,
		"student_name": doc.student_name,
		# the official photo the Registry keeps, else the one the student gave their profile
		"photo": doc.get("image") or (frappe.db.get_value("User", doc.user, "user_image") if doc.user else None),
		"may_set_photo": bool(set(frappe.get_roles()) & set(PHOTO_ROLES)),
		# student cards issued, for the Registry that issues them (educore.academics.cards)
		"cards": _cards(doc.name),
		"enabled": bool(doc.enabled),
		"campus": doc.get("campus"),
		"joining_date": str(doc.joining_date) if doc.joining_date else None,
		"application": doc.student_applicant,
		"login": doc.user,
		"standing": doc.get("educore_academic_standing"),
		"standing_note": doc.get("educore_standing_note"),
		# the parts of the record this person sees (PARTS); the others are not sent
		"sees": sorted(sees),
		"snapshot": _snapshot(enrolments, results, attendance, owing if "fees" in sees else None),
		"alerts": _alerts(holds, studies, cases, attendance, results),
		"studies": studies,
		"completion": {
			"on": str(doc.educore_completed_on),
			"programme": doc.get("educore_completed_programme"),
			"reference": doc.get("educore_completion_reference"),
			# the class of the award, kept when completion was confirmed (educore.academics.classification)
			"classification": doc.get("educore_award_class"),
			"summary": doc.get("educore_award_value"),
		}
		if doc.get("educore_completed_on")
		else None,
		"personal": {
			"email": doc.student_email_id,
			"mobile": doc.student_mobile_number,
			"date_of_birth": str(doc.date_of_birth) if doc.date_of_birth and "particulars" in sees else None,
			"gender": doc.gender,
			"nationality": doc.nationality if "particulars" in sees else None,
			"address": doc.address_line_1,
			"city": doc.city,
		},
		"particulars": particulars,
		# the Registry corrects name, date of birth, gender and identity numbers with a document (educore.academics.particulars)
		"corrections": _corrections(doc.name) if "particulars" in sees else None,
		"guardians": guardians,
		# Student Affairs sets the accommodations lecturers and invigilators provide (set_accommodations)
		"may_set_accommodations": bool(set(frappe.get_roles()) & set(ACCOMMODATION_ROLES)),
		"sponsors": [
			{**s, "cover": _cover(s)}
			for s in frappe.get_all(
				"Sponsorship",
				filters={"student": name, "status": ("!=", "Withdrawn")},
				fields=["sponsor_name", "academic_year", "cover_type", "cover_value", "amount", "status", "sponsor_reference"],
				order_by="academic_year desc",
			)
		]
		if "fees" in sees
		else [],
		# every office's active holds; this person places and lifts their own office's (educore.finance.clearance)
		"holds": holds,
		"hold_office": _hold_office(),
		# what happened to their studies and when (educore.academics.history); disciplinary events only for those
		# who see discipline
		"history": [
			e for e in history.of_student(name)
			if (e.get("about") != "discipline" or cases is not None) and (e.get("about") != "particulars" or "particulars" in sees)
		],
		"enrolments": enrolments,
		"results": results,
		"attendance": attendance,
		"requests": _requests(name) if "requests" in sees else None,
		"cases": cases,
		"invoices": invoices,
		# what is owed (a credit is not a negative debt: it counts towards the next deposit)
		"owing": owing,
		"documents": _documents(doc) if "documents" in sees else [],
	}


def _documents(doc) -> list[dict]:
	if not doc.student_applicant:
		return []
	return [
		{"document_type": d.document_type, "status": d.status, "file_url": d.file}
		for d in frappe.get_doc("Student Applicant", doc.student_applicant).get("educore_documents") or []
	]


def _results(student: str) -> list[dict]:
	from educore.academics import results

	return results.published_of(student)


def _attendance(student: str) -> list[dict]:
	from educore.academics import attendance

	return attendance.of_student(student)


def _snapshot(enrolments: list, results: list | None, attendance: list | None, owing: float | None) -> dict:
	"""Where the student stands, at a glance: each figure only from parts this person sees"""
	from educore.academics.results import PASS

	current = next((e for e in enrolments if e["status"] == "Registered"), enrolments[0] if enrolments else None)
	out: dict = {
		"year_of_study": current.get("year_of_study") if current else None,
		"academic_year": current.get("academic_year") if current else None,
		"program": current.get("program") if current else None,
		"registered": bool(current and current["status"] == "Registered"),
		"credits_needed": flt(frappe.db.get_value("Program", current["program"], "educore_credits")) if current else None,
		"period": current_period(),
	}
	if results is not None:
		out["credits_earned"] = sum(flt(r.credits) for r in results if r.result == PASS)
		latest = results[0].academic_year if results else None
		year = [r for r in results if r.academic_year == latest]
		marks = [flt(r.final_mark) for r in year if r.final_mark is not None]
		out["results"] = {
			"academic_year": latest,
			"passed": sum(1 for r in year if r.result == PASS),
			"courses": len(year),
			"average": round(sum(marks) / len(marks), 1) if marks else None,
		}
	if attendance is not None:
		rates = [a["rate"] for a in attendance if a.get("rate") is not None]
		out["attendance"] = {"average": round(sum(rates) / len(rates)) if rates else None, "below": sum(1 for a in attendance if a.get("below"))}
	if owing is not None:
		out["owing"] = owing
	return out


def current_period(day: str | None = None) -> dict:
	"""Where the academic calendar stands today (the Registrar's Academic Terms): the semester in session, or the
	recess and when the next semester begins"""
	from frappe.utils import getdate, nowdate

	day = getdate(day or nowdate())
	term = frappe.db.get_value(
		"Academic Term", {"term_start_date": ("<=", day), "term_end_date": (">=", day)}, ["term_name", "academic_year", "term_end_date"], as_dict=True
	)
	if term:
		return {"in_session": True, "label": term.term_name, "academic_year": term.academic_year, "until": str(term.term_end_date)}
	upcoming = frappe.db.get_value(
		"Academic Term", {"term_start_date": (">", day)}, ["term_name", "academic_year", "term_start_date"], as_dict=True, order_by="term_start_date asc"
	)
	return {
		"in_session": False,
		"label": _("Recess"),
		"next": f"{upcoming.term_name} {upcoming.academic_year}" if upcoming else None,
		"next_on": str(upcoming.term_start_date) if upcoming else None,
	}


def _alerts(holds: list, studies: dict, cases: list | None, attendance: list | None, results: list | None) -> list[str]:
	"""What someone opening the record should know first, in plain words"""
	from educore.academics.results import SUPPLEMENTARY

	alerts = [_("{0} hold: {1}").format(_(h["office"]), h["reason"]) for h in holds]
	if studies.get("interrupted_until"):
		alerts.append(_("Studies interrupted; re-registration due for {0}").format(studies["interrupted_until"]))
	if cases:
		open_cases = [c for c in cases if c["open"]]
		if open_cases:
			alerts.append(_("Open disciplinary case ({0})").format(_(open_cases[0]["status"]).lower()))
	if attendance:
		below = [a["code"] or a["course"] for a in attendance if a.get("below")]
		if below:
			alerts.append(_("Attendance below the required minimum: {0}").format(", ".join(below)))
	if results:
		supp = [r.code or r.course for r in results if r.academic_year == results[0].academic_year and r.result == SUPPLEMENTARY]
		if supp:
			alerts.append(_("Supplementary examination due: {0}").format(", ".join(supp)))
	return alerts


def _requests(student: str) -> list[dict]:
	"""Everything the student asked for: enquiries, changes to studies, transcripts; newest first"""
	rows = []
	for r in frappe.get_all(
		"Service Request", filters={"student": student}, fields=["name", "category", "status", "submitted_on", "due_on"], order_by="creation desc", limit=50
	):
		rows.append({"kind": _("Enquiry"), "name": r.name, "what": r.category, "status": r.status, "on": str(r.submitted_on or ""), "route": "service-request"})
	for r in frappe.get_all(
		"Studies Request", filters={"student": student}, fields=["name", "request_type", "status", "submitted_on"], order_by="creation desc", limit=50
	):
		rows.append({"kind": _("Change to studies"), "name": r.name, "what": _(r.request_type), "status": r.status, "on": str(r.submitted_on or ""), "route": None})
	for r in frappe.get_all(
		"Transcript Request", filters={"student": student}, fields=["name", "delivery", "status", "requested_on"], order_by="creation desc", limit=50
	):
		rows.append({"kind": _("Transcript"), "name": r.name, "what": _(r.delivery), "status": r.status, "on": str(r.requested_on or ""), "route": None})
	return sorted(rows, key=lambda r: r["on"], reverse=True)


def _cases(student: str) -> list[dict]:
	from educore.academics import discipline

	closed = (discipline.CLOSED, discipline.DISMISSED)
	return [
		{"name": c.name, "status": c.status, "level": c.level, "reported_on": str(c.reported_on or ""), "charge": c.charge, "open": c.status not in closed}
		for c in frappe.get_all(
			"Disciplinary Case",
			filters={"student": student},
			fields=["name", "status", "level", "reported_on", "charge"],
			order_by="creation desc",
		)
	]


def _cover(row) -> str:
	from educore.api.v1.sponsors import _cover_label

	return _cover_label(row)


def _holds(student: str) -> list[dict]:
	from educore.finance.clearance import active_holds

	return [
		{"name": h.name, "office": h.office, "reason": h.reason, "placed_on": str(h.placed_on), "placed_by": frappe.db.get_value("User", h.placed_by, "full_name")}
		for h in active_holds(student)
	]


def _hold_office() -> str | None:
	"""The office whose holds this person places from the student record (Finance places theirs from clearance)"""
	from educore.finance import clearance

	office = clearance.office_of()
	return office if office in (clearance.REGISTRY, clearance.STUDENT_AFFAIRS, clearance.ACCOMMODATION, clearance.LIBRARY) else None


def _may_hold(student: str) -> str:
	_require_records_role()
	frappe.get_doc("Student", student).check_permission("read")  # campus and faculty scope
	office = _hold_office()
	if not office:
		frappe.throw(_("Holds on a student record are placed by the Registry, Student Affairs, Accommodation and the Library"), frappe.PermissionError)
	return office


@frappe.whitelist(methods=["POST"])
def place_hold(student_id: str, reason: str) -> dict:
	"""A hold by this person's office: registration, transcripts and graduation wait until it is lifted"""
	from educore.finance import clearance

	clearance.place(student_id, reason, _may_hold(student_id))
	return student(student_id)


@frappe.whitelist(methods=["POST"])
def lift_hold(hold: str, note: str) -> dict:
	from educore.finance import clearance

	student_id = frappe.db.get_value("Student Hold", hold, "student")
	if not student_id:
		frappe.throw(_("Unknown hold {0}").format(hold))
	clearance.lift(hold, note, _may_hold(student_id))
	return student(student_id)


@frappe.whitelist(methods=["POST"])
def set_photo(student_id: str) -> dict:
	"""The student's official photo (multipart, as "file"): JPG or PNG, at most 2 MB; kept private to those who
	may open the student's record"""
	import os

	if not set(frappe.get_roles()) & set(PHOTO_ROLES):
		frappe.throw(_("The student photograph is maintained by the Registry"), frappe.PermissionError)
	frappe.get_doc("Student", student_id).check_permission("read")  # campus scope
	upload = frappe.request.files.get("file") if frappe.request and frappe.request.files else None
	if not upload or not upload.filename:
		frappe.throw(_("Select a photograph"))
	ext = os.path.splitext(upload.filename)[1].lower()
	if ext not in PHOTO_TYPES:
		frappe.throw(_("The photograph must be a JPG or PNG file"))
	content = upload.stream.read()
	if not content or len(content) > PHOTO_MB * 1024 * 1024:
		frappe.throw(_("The photograph must be smaller than {0} MB").format(PHOTO_MB))
	file = frappe.get_doc(
		{
			"doctype": "File",
			"file_name": f"student-{student_id}-{frappe.generate_hash(length=6)}{ext}",
			"attached_to_doctype": "Student",
			"attached_to_name": student_id,
			"attached_to_field": "image",
			"is_private": 1,
			"content": content,
		}
	).insert(ignore_permissions=True)
	frappe.db.set_value("Student", student_id, "image", file.file_url)
	return student(student_id)


def _cards(student: str) -> list[dict] | None:
	from educore.academics import cards

	if not set(frappe.get_roles()) & set(cards.CARD_ROLES):
		return None
	return cards.of_student(student)


@frappe.whitelist(methods=["POST"])
def replace_card(student_id: str, reason: str, lost: int | str = 1) -> dict:
	"""A new card for a lost or damaged one; the replacement fee is invoiced. Print it from the record."""
	from educore.academics import cards

	cards.require()
	cards.replace(student_id, reason, bool(int(lost)))
	return student(student_id)


@frappe.whitelist(methods=["POST"])
def set_accommodations(student_id: str, accommodations: str | None = None) -> dict:
	"""Student Affairs records what lecturers and invigilators are to provide (extra time, a reader). Only what to
	provide: the disability or diagnosis stays in the support part, which lecturers never see. Empty clears it."""
	if not set(frappe.get_roles()) & set(ACCOMMODATION_ROLES):
		frappe.throw(_("Accommodations are approved by Student Affairs"), frappe.PermissionError)
	doc = frappe.get_doc("Student", student_id)
	doc.check_permission("read")  # campus scope
	text = (accommodations or "").strip() or None
	if text and len(text) > ACCOMMODATIONS_MAX:
		frappe.throw(_("Keep accommodations under {0} characters: what to provide, not why").format(ACCOMMODATIONS_MAX))
	if text == (doc.get("educore_accommodations") or None):
		return {"accommodations": text}
	frappe.db.set_value("Student", doc.name, "educore_accommodations", text)
	doc.add_comment("Info", _("Approved accommodations changed by {0}").format(frappe.session.user))
	return {"accommodations": text}


# --- correcting particulars (the Registry) ----------------------------------------------------------------


def _corrections(student: str) -> dict:
	from educore.academics import particulars

	return {
		"can_correct": particulars.can_correct() and frappe.has_permission("Student", "write", student),
		"current": particulars.current(student) if particulars.can_correct() else None,
		"genders": frappe.get_all("Gender", pluck="name", order_by="name asc") if particulars.can_correct() else [],
		"history": particulars.history(student),
	}


@frappe.whitelist(methods=["POST"])
def correct_particulars(student_id: str, changes: str | dict, reason: str) -> dict:
	"""The Registry corrects name, date of birth, gender or identity number, with the document attached (form field "file")"""
	from educore.academics import particulars

	changes = frappe.parse_json(changes) if isinstance(changes, str) else changes
	upload = frappe.request.files.get("file") if frappe.request and frappe.request.files else None
	particulars.correct(student_id, changes or {}, reason, (upload.stream.read(), upload.filename) if upload else None)
	return student(student_id)


@frappe.whitelist(methods=["GET"])
def correction_document(name: str):
	"""The document a correction rests on, for the Registry and the auditor"""
	from educore.academics import particulars

	doc = frappe.get_doc(particulars.DOCTYPE, name)
	doc.check_permission("read")
	if not set(frappe.get_roles()) & {"Auditor"}:
		frappe.get_doc("Student", doc.student).check_permission("read")  # campus scope
	if not doc.document:
		frappe.throw(_("No document"), frappe.DoesNotExistError)
	file = frappe.get_doc("File", {"file_url": doc.document})
	frappe.local.response.filename = file.file_name
	frappe.local.response.filecontent = file.get_content()
	frappe.local.response.type = "download"


@frappe.whitelist(methods=["POST"])
def invite_guardian(student_id: str, guardian: str) -> dict:
	"""The registry invites a guardian who may see the student's records to sign in (educore.academics.guardian_portal)"""
	from educore.academics import guardian_portal

	return guardian_portal.invite(student_id, guardian)
