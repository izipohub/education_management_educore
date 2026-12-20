"""The staff home: the numbers each position needs, for the campuses and faculties the user works on.

Every figure comes through frappe.get_list (or get_all only after a permission check), so campus and faculty
User Permissions apply: an Oshakati officer's dashboard counts Oshakati only. A section appears only for the roles
it concerns, and only when the user may read what it counts.
"""

import frappe
from frappe import _
from frappe.utils import add_months, flt, getdate, nowdate

ADMISSIONS = ("Admissions Officer", "Registrar", "Campus Director", "Executive Management")
ENROLMENT = ("Registry Officer", "Registrar", "Campus Director", "Executive Management")
REGISTRATION = ("Faculty Officer", "Registrar", "Dean", "Head of Department", "Campus Director", "Executive Management")
FEES = ("Bursar", "Finance Officer", "Student Fees Officer", "Cashier", "Executive Management", "Campus Director")
RESULTS = ("Registrar", "Examinations Officer", "Dean", "Head of Department", "Campus Director", "Executive Management")
RECORDS = ("Registrar", "Registry Officer")
STAFF = ("Executive Management", "HR Manager", "HR User", "Campus Director")
HEADS = ("Head of Department", "Dean")
#: the order marks go through (educore.examinations)
MARK_STAGES = ("Draft", "Submitted", "Moderated", "Approved", "Published")


def _has(roles: tuple) -> bool:
	return bool(set(frappe.get_roles()) & set(roles))


def _count(doctype: str, filters: dict) -> int:
	return len(frappe.get_list(doctype, filters=filters, pluck="name", limit=0))


def _by(doctype: str, field: str, filters: dict) -> list[dict]:
	"""Counts per value of a field, largest first"""
	rows = frappe.get_list(doctype, filters=filters, fields=[field, {"COUNT": "*", "as": "count"}], group_by=field, limit=0)
	return sorted(({"label": r[field] or "Not set", "value": r["count"]} for r in rows), key=lambda r: -r["value"])


def _intake_year() -> str | None:
	"""The newest academic year with applications this user can see"""
	years = frappe.get_list("Student Applicant", pluck="academic_year", distinct=True, limit=0)
	return max((y for y in years if y), default=None)


def _in_scope(filters: dict) -> dict:
	"""The filters, narrowed to the campus chosen on the dashboard (stats() sets it for this request)"""
	campus = getattr(frappe.local, "educore_dashboard_campus", None)
	return {**filters, "campus": campus} if campus else filters


@frappe.whitelist(methods=["GET"])
def stats(campus: str | None = None) -> dict:
	# the campuses this user may see (their User Permissions); a campus outside them is refused
	campuses = frappe.get_list("Campus", pluck="name", order_by="name asc", limit=0)
	if campus and campus not in campuses:
		frappe.throw(_("You do not work on {0}").format(campus), frappe.PermissionError)
	frappe.local.educore_dashboard_campus = campus or None
	frappe.local.educore_dashboard_campuses = campuses

	sections = {}
	# the student figures for the student offices (a lecturer reads their own students on My modules)
	from educore.api.v1.student_records import RECORD_ROLES

	if _has((*RECORD_ROLES, *ADMISSIONS, *ENROLMENT)) and frappe.has_permission("Student", "read"):
		sections["students"] = _students()
	if _has(ADMISSIONS) and frappe.has_permission("Student Applicant", "read"):
		sections["admissions"] = _admissions()
	if _has(ENROLMENT) and frappe.has_permission("Student Applicant", "read"):
		sections["enrolment"] = _enrolment()
	if _has(REGISTRATION) and frappe.has_permission("Program Enrollment", "read"):
		sections["registration"] = _registration()
	if _has(FEES) and frappe.has_permission("Sales Invoice", "read"):
		sections["fees"] = _fees()
	if _has(RESULTS):
		sections["results"] = _results()
	if _has(RECORDS):
		sections["records"] = _records()
	if _has(STAFF) and frappe.has_permission("Employee", "read"):
		sections["staff"] = _staff()
	if _has(HEADS):
		sections["department"] = _safely_dict(_department)
	from educore.academics.lecturers import instructors_of

	if instructors_of(frappe.session.user):
		sections["teaching"] = _safely_dict(_teaching)
	return {
		"today": nowdate(),
		"campus": campus,
		"campuses": campuses,
		"sections": sections,
		# what is waiting for this person, from every queue their positions work on
		"work": _work(),
		# a lecturer's lessons today, each with its register
		"lessons": _lessons_today(),
		# the academic calendar's next dates and the committees' next meetings, for staff
		"upcoming": _upcoming() if _has(("University Staff",)) else None,
	}


def _campus_scope(filters: dict) -> dict:
	"""For records read past Desk permissions (the role is checked first): the campus chosen, else the user's campuses"""
	campus = getattr(frappe.local, "educore_dashboard_campus", None)
	campuses = getattr(frappe.local, "educore_dashboard_campuses", None) or []
	return {**filters, "campus": campus or ("in", campuses or [""])}


def _results() -> dict:
	"""Mark sheets of the latest year that has any, by where they are in their way to publication"""
	years = frappe.get_all("Mark Sheet", filters=_campus_scope({}), pluck="academic_year", distinct=True)
	year = max((y for y in years if y), default=None)
	if not year:
		return {"academic_year": None, "total": 0, "published": 0, "by_status": []}
	rows = frappe.get_all("Mark Sheet", filters=_campus_scope({"academic_year": year}), fields=["status", {"COUNT": "*", "as": "count"}], group_by="status")
	counts = {r.status: r.count for r in rows}
	return {
		"academic_year": year,
		"total": sum(counts.values()),
		"published": counts.get("Published", 0),
		"by_status": [{"label": s, "value": counts.get(s, 0)} for s in MARK_STAGES],
		"pass_rate": _overall(_pass_rates(None, limit=1000)),
	}


def _overall(rates: list[dict]) -> int | None:
	sat = sum(r["sat"] for r in rates)
	return round(100 * sum(r["passed"] for r in rates) / sat) if sat else None


def _records() -> dict:
	"""The registry's requests waiting: transcripts to issue, studies requests to decide"""
	transcripts = frappe.db.count("Transcript Request", _campus_scope({"status": "Requested"}))
	studies = frappe.db.count("Studies Request", _campus_scope({"status": "Submitted"}))
	return {"transcripts": transcripts, "studies": studies, "total": transcripts + studies}


def _upcoming() -> dict:
	today = nowdate()
	events = frappe.get_all(
		"Calendar Event",
		filters={"cancelled": 0},
		# a one-day date has no end
		or_filters={"starts_on": (">=", today), "ends_on": (">=", today)},
		fields=["name", "title", "category", "starts_on", "ends_on"],
		order_by="starts_on asc",
		limit=5,
	)
	meetings = frappe.get_all(
		"Committee Meeting",
		filters={"status": "Scheduled", "meeting_date": (">=", today)},
		fields=["name", "committee", "meeting_date", "venue"],
		order_by="meeting_date asc",
		limit=3,
	)
	return {"events": events, "meetings": meetings}


def _students() -> dict:
	filters = _in_scope({"enabled": 1})
	return {
		"total": _count("Student", filters),
		"by_campus": _by("Student", "campus", filters),
		"by_gender": _by("Student", "gender", filters),
	}


def _by_month(rows: list, months: int = 12) -> list[dict]:
	"""Counts per calendar month for the last `months` months, oldest first, empty months included"""
	today = getdate(nowdate())
	keys = [getdate(add_months(today, -i)).strftime("%Y-%m") for i in range(months - 1, -1, -1)]
	counts = dict.fromkeys(keys, 0)
	for day in rows:
		key = getdate(day).strftime("%Y-%m") if day else None
		if key in counts:
			counts[key] += 1
	return [{"label": key, "value": value} for key, value in counts.items()]


def _admissions() -> dict:
	year = _intake_year()
	base = _in_scope({"academic_year": year} if year else {})
	submitted = {**base, "application_status": ("!=", "Draft")}
	applications = frappe.get_list(
		"Student Applicant",
		filters=submitted,
		fields=["application_date", "program", "educore_pathway as pathway", "educore_applicant_user as online"],
		limit=0,
	)
	programmes: dict[str, int] = {}
	for row in applications:
		if row.program:
			programmes[row.program] = programmes.get(row.program, 0) + 1
	pathway_counts: dict[str, int] = {}
	for row in applications:
		key = row.pathway or _("Not recorded")
		pathway_counts[key] = pathway_counts.get(key, 0) + 1
	online = sum(1 for r in applications if r.online)
	status = {r["label"]: r["value"] for r in _by("Student Applicant", "application_status", base)}
	online_waiting = {**base, "application_status": "Applied", "educore_applicant_user": ("is", "set")}
	offerings = {}
	for row in frappe.get_list(
		"Student Applicant",
		filters={**base, "application_status": ("in", ("Applied", "Approved", "Admitted"))},
		fields=["educore_programme_offering as offering", "application_status as status"],
		limit=0,
	):
		if row.offering:
			entry = offerings.setdefault(row.offering, {"label": row.offering, "applied": 0, "taken": 0})
			entry["taken" if row.status in ("Approved", "Admitted") else "applied"] += 1
	for entry in offerings.values():
		entry["capacity"] = frappe.db.get_value("Programme Offering", entry["label"], "intake_capacity") or 0
	return {
		"academic_year": year,
		"pipeline": [
			{"label": "Submitted", "value": status.get("Applied", 0)},
			{"label": "Offered", "value": status.get("Approved", 0)},
			{"label": "Admitted", "value": status.get("Admitted", 0)},
		],
		"unsuccessful": status.get("Rejected", 0),
		"declined_or_lapsed": status.get("Declined", 0) + status.get("Lapsed", 0),
		"fee_unpaid": _count("Student Applicant", {**online_waiting, "educore_fee_status": "Unpaid"}),
		"offers_pending": _count("Student Applicant", {**base, "application_status": "Approved", "educore_offer_status": "Awaiting response"}),
		"total": len(applications),
		"offer_responses": _by("Student Applicant", "educore_offer_status", {**base, "educore_offer_status": ("is", "set")}),
		"by_month": _by_month([r.application_date for r in applications]),
		"by_programme": sorted(({"label": k, "value": v} for k, v in programmes.items()), key=lambda r: -r["value"])[:8],
		"by_pathway": sorted(({"label": k, "value": v} for k, v in pathway_counts.items()), key=lambda r: -r["value"]),
		"by_channel": [{"label": _("Online"), "value": online}, {"label": _("Paper"), "value": len(applications) - online}],
		"offerings": sorted(
			(o for o in offerings.values() if o["capacity"]), key=lambda o: -(o["taken"] / o["capacity"])
		)[:8],
	}


def _enrolment() -> dict:
	year = _intake_year()
	base = _in_scope({"academic_year": year} if year else {})
	return {
		"academic_year": year,
		"waiting": _count("Student Applicant", {**base, "application_status": "Approved"}),
		"enrolled": _count("Student Applicant", {**base, "application_status": "Admitted"}),
	}


def _registration() -> dict:
	from educore.registration import rules

	period = rules.current_period()
	if not period:
		return {"academic_year": None}
	base = _in_scope({"academic_year": period.academic_year, "educore_registration_status": ("is", "set")})
	return {
		"academic_year": period.academic_year,
		"state": rules.period_state(period),
		"closes_on": str(period.closes_on),
		"submitted": _count("Program Enrollment", {**base, "docstatus": 0, "educore_registration_status": "Submitted"}),
		"returned": _count("Program Enrollment", {**base, "docstatus": 0, "educore_registration_status": "Returned"}),
		"approved": _count("Program Enrollment", {**base, "docstatus": 1}),
	}


def _fees() -> dict:
	"""Student fees invoiced this calendar year, what is collected and what is owed, per campus"""
	year_start = f"{getdate(nowdate()).year}-01-01"
	rows = frappe.get_list(
		"Sales Invoice",
		filters=_in_scope({"docstatus": 1, "student": ("is", "set"), "posting_date": (">=", year_start)}),
		fields=["campus", {"SUM": "grand_total", "as": "invoiced"}, {"SUM": "outstanding_amount", "as": "outstanding"}],
		group_by="campus",
		limit=0,
	)
	campuses = [
		{"label": r.campus or "Not set", "invoiced": flt(r.invoiced, 2), "collected": flt(flt(r.invoiced) - flt(r.outstanding), 2)}
		for r in rows
	]
	invoiced = sum(c["invoiced"] for c in campuses)
	collected = sum(c["collected"] for c in campuses)
	return {
		"year": getdate(nowdate()).year,
		"invoiced": flt(invoiced, 2),
		"collected": flt(collected, 2),
		"outstanding": flt(invoiced - collected, 2),
		"by_campus": sorted(campuses, key=lambda c: -c["invoiced"]),
		"by_month": _collected_by_month(),
		"largest": _largest_balances(),
	}


def _collected_by_month(months: int = 12) -> list[dict]:
	"""Student fees received per calendar month (Payment Entries from student customers), oldest first"""
	today = getdate(nowdate())
	start = getdate(add_months(today, -(months - 1))).replace(day=1)
	filters = {"docstatus": 1, "payment_type": "Receive", "party_type": "Customer", "posting_date": (">=", start)}
	campus = getattr(frappe.local, "educore_dashboard_campus", None)
	if campus:
		filters["party"] = ("in", frappe.get_list("Student", filters={"campus": campus}, pluck="customer", limit=0) or [""])
	totals = dict.fromkeys((getdate(add_months(today, -i)).strftime("%Y-%m") for i in range(months - 1, -1, -1)), 0.0)
	for row in frappe.get_list("Payment Entry", filters=filters, fields=["posting_date", "paid_amount"], limit=0):
		key = getdate(row.posting_date).strftime("%Y-%m")
		if key in totals:
			totals[key] += flt(row.paid_amount)
	return [{"label": k, "value": flt(v, 2)} for k, v in totals.items()]


def _largest_balances(limit: int = 5) -> list[dict]:
	rows = frappe.get_list(
		"Sales Invoice",
		filters=_in_scope({"docstatus": 1, "student": ("is", "set"), "outstanding_amount": (">", 0)}),
		fields=["student", {"SUM": "outstanding_amount", "as": "owed"}],
		group_by="student",
		order_by="owed desc",
		limit=limit,
	)
	names = dict(frappe.get_all("Student", filters={"name": ("in", [r.student for r in rows] or [""])}, fields=["name", "student_name"], as_list=True))
	return [{"student": r.student, "student_name": names.get(r.student, r.student), "owed": flt(r.owed, 2)} for r in rows]


def _safely_dict(build) -> dict | None:
	try:
		return build()
	except Exception:
		frappe.log_error(title="EduCore dashboard section")
		return None


def _staff() -> dict:
	campus = getattr(frappe.local, "educore_dashboard_campus", None)
	filters = {"status": "Active", **({"branch": campus} if campus else {})}
	rows = frappe.get_list("Employee", filters=filters, fields=["branch", {"COUNT": "*", "as": "count"}], group_by="branch", limit=0)
	return {
		"total": sum(r["count"] for r in rows),
		"by_campus": sorted(({"label": r.branch or "University-wide", "value": r["count"]} for r in rows), key=lambda r: -r["value"]),
	}


def _department() -> dict:
	"""For a Head of Department or Dean: this year's classes in their courses, who teaches them, and how they did"""
	courses = frappe.get_list("Course", pluck="name", limit=0)
	years = frappe.get_all("Student Group", filters={"course": ("in", courses or [""]), "disabled": 0}, pluck="academic_year", distinct=True)
	year = max((y for y in years if y), default=None)
	groups = frappe.get_all("Student Group", filters={"course": ("in", courses or [""]), "academic_year": year, "disabled": 0}, pluck="name") if year else []
	lecturers = set(frappe.get_all("Student Group Instructor", filters={"parent": ("in", groups or [""]), "parenttype": "Student Group"}, pluck="instructor"))
	students = set(frappe.get_all("Student Group Student", filters={"parent": ("in", groups or [""]), "active": 1}, pluck="student"))
	return {"academic_year": year, "classes": len(groups), "lecturers": len(lecturers), "students": len(students), "results": _pass_rates(courses)}


def _pass_rates(courses: list[str] | None = None, limit: int = 8) -> list[dict]:
	"""Published results per course: how many passed of those who sat (first attempt)"""
	filters = {"status": "Published"}
	if courses is not None:
		filters["course"] = ("in", courses or [""])
	sheets = frappe.get_all("Mark Sheet", filters=filters, fields=["name", "course"])
	by_course: dict[str, list[int]] = {}
	for sheet in sheets:
		for result in frappe.get_all("Mark Sheet Entry", filters={"parent": sheet.name, "parenttype": "Mark Sheet"}, pluck="result"):
			if result in ("Pass", "Supplementary", "Fail"):
				tally = by_course.setdefault(sheet.course, [0, 0])
				tally[1] += 1
				tally[0] += result == "Pass"
	codes = dict(frappe.get_all("Course", filters={"name": ("in", list(by_course) or [""])}, fields=["name", "educore_course_code"], as_list=True))
	rows = [{"label": codes.get(c) or c, "value": round(100 * p / n), "passed": p, "sat": n} for c, (p, n) in by_course.items() if n]
	return sorted(rows, key=lambda r: r["value"])[:limit]


def _teaching() -> dict:
	"""For a lecturer: their classes this year, how many students, and where each class's marks are"""
	groups = _my_groups()
	sheets = {
		s.student_group: s.status
		for s in frappe.get_all("Mark Sheet", filters={"student_group": ("in", [g.name for g in groups] or [""])}, fields=["student_group", "status"])
	}
	codes = dict(frappe.get_all("Course", filters={"name": ("in", [g.course for g in groups] or [""])}, fields=["name", "educore_course_code"], as_list=True))
	classes = [
		{
			"group": g.name,
			"code": codes.get(g.course) or g.course,
			"course": g.course,
			"students": frappe.db.count("Student Group Student", {"parent": g.name, "active": 1}),
			"marks": sheets.get(g.name) or "Not started",
		}
		for g in groups
	]
	return {
		"academic_year": groups[0].academic_year if groups else None,
		"classes": classes,
		"students": sum(c["students"] for c in classes),
		"marks_open": sum(1 for c in classes if c["marks"] in ("Not started", "Draft") and c["students"]),
	}


# --- what is waiting for you ----------------------------------------------------------------------------


def _item(
	label: str, count: int, path: str, query: dict | None = None, urgent: bool = False, since: str | None = None, due: str | None = None
) -> dict | None:
	"""One queue on the home's list. urgent: what waits is already past its date (the home puts it first); since: when
	the oldest of it came in; due: the nearest date by which some of it should be done"""
	if not count:
		return None
	item = {"label": label, "count": count, "to": {"path": path, **({"query": query} if query else {})}}
	if urgent:
		item["urgent"] = True
	if since:
		item["since"] = str(since)[:10]
	if due:
		item["due"] = str(due)[:10]
	return item


def _oldest(rows: list[dict], field: str) -> str | None:
	"""The earliest date of a field among a queue's rows"""
	return min((str(r[field])[:10] for r in rows if r.get(field)), default=None)


def _safely(build) -> list:
	"""One position's items; a queue this person may not read after all adds nothing"""
	try:
		return [i for i in build() if i]
	except (frappe.PermissionError, frappe.ValidationError):
		frappe.clear_messages()
		return []


def _work() -> list[dict]:
	"""What is waiting for the signed-in person, each with how many and where to act on it, in the order of the
	menu. Counts come from the queues themselves, so they follow the same campus and faculty scope."""
	items: list[dict] = []
	from educore.academics.lecturers import instructors_of

	if instructors_of(frappe.session.user):
		items += _safely(_lecturer_work)
	from educore.access import approvals

	items += _approval_work(approvals.mine())
	if _has(("Registrar", "Registry Officer")):
		items += _safely(_registry_work)
	if _has(("Faculty Officer", "Head of Department", "Dean", "Registrar")):
		items += _safely(_curriculum_work)
	if _has(("Quality Assurance Officer",)):
		items += _safely(_accreditation_work)
	if _has(("Registrar", "Quality Assurance Officer")):
		items += _safely(_policy_work)
	if _has(("Timetable Officer",)):
		items += _safely(_timetable_work)
	if _has(("Head of Department", "Dean")):
		items += _safely(_department_work)
	if _has(("Bursar", "Finance Officer", "Student Fees Officer", "Cashier")):
		items += _safely(_finance_work)
	if _has(("HR Manager", "HR User")):
		items += _safely(_hr_work)
	if _has(("Payroll Officer", "Bursar", "Finance Officer")):
		items += _safely(_payroll_work)
	if _has(("Student Affairs Officer",)):
		items += _safely(_discipline_work)
	if _has(("Financial Aid Officer",)):
		items += _safely(_financial_aid_work)
	if _has(("Accommodation Officer",)):
		items += _safely(_residence_work)
	if _has(("Head of Department", "Examinations Officer")):
		items += _safely(_claims_verify_work)
	if _has(("Student Fees Officer",)):
		items += _safely(_fees_office_work)
	if _has(("Examinations Officer",)):
		items += _safely(_exams_office_work)
	items += _safely(_invigilator_work)
	items += _safely(_panel_work)
	from educore.staff import leave as staff_leave

	if staff_leave.is_hr() or staff_leave.manages():
		items += _safely(_staff_leave_work)
		items += _safely(_attendance_work)
	items += _safely(_purchase_work)
	items += _safely(_facilities_work)
	from educore.academics.service_requests import offices_of

	if offices_of():
		items += _safely(_service_work)
	seen, out = set(), []
	for i in items:
		key = (i["label"], i["to"]["path"])
		if key not in seen:
			seen.add(key)
			out.append(i)
	return out


def _my_groups(year: str | None = None) -> list[dict]:
	from educore.academics.lecturers import instructors_of

	instructors = instructors_of(frappe.session.user)
	if not instructors:
		return []
	names = frappe.get_all("Student Group Instructor", filters={"instructor": ("in", instructors), "parenttype": "Student Group"}, pluck="parent")
	groups = frappe.get_all("Student Group", filters={"name": ("in", names or [""]), "disabled": 0}, fields=["name", "course", "academic_year"])
	year = year or max((g.academic_year for g in groups), default=None)
	return [g for g in groups if g.academic_year == year]


def _lecturer_work() -> list:
	from frappe.utils import add_days, get_datetime, now_datetime

	from educore.academics import attendance
	from educore.academics.exam_timetable import duties_of

	groups = _my_groups()
	names = [g.name for g in groups]
	now = now_datetime()
	# lessons of the last week (today's once over) with no register yet
	missing = 0
	for g in names:
		for back in range(0, 7):
			day = add_days(nowdate(), -back)
			for lesson in attendance.lessons(g, day):
				if lesson["taken"] or get_datetime(f"{day} {lesson['end_time']}") > now:
					continue
				missing += 1
	sheets = {
		s.student_group: s
		for s in frappe.get_all(
			"Mark Sheet", filters={"student_group": ("in", names or [""])}, fields=["name", "student_group", "status", "plan_status", "plan_note", "return_note"]
		)
	}
	planned = set(frappe.get_all("Mark Sheet Assessment", filters={"parenttype": "Mark Sheet", "parent": ("in", [s.name for s in sheets.values()] or [""])}, pluck="parent", distinct=True))
	taught = [g for g in names if frappe.db.count("Student Group Student", {"parent": g, "active": 1})]
	open_ = [g for g in taught if (sheets.get(g) is None or sheets[g].status == "Draft")]
	to_set_up = sum(1 for g in open_ if not (sheets.get(g) and sheets[g].name in planned))
	returned = sum(1 for g in open_ if sheets.get(g) and not sheets[g].plan_status and sheets[g].plan_note and sheets[g].name in planned)
	marks_returned = sum(1 for g in open_ if sheets.get(g) and sheets[g].return_note)
	duties = sum(1 for d in duties_of(frappe.session.user) if str(d.get("exam_date")) >= nowdate())
	return [
		_item(_("Registers to take this week"), missing, "/attendance", urgent=True),
		_item(_("Assessment plans returned to you"), returned, "/gradebook"),
		_item(_("Modules without an assessment plan"), to_set_up, "/gradebook"),
		_item(_("Marks returned to you"), marks_returned, "/marks"),
		_item(_("Invigilation duties ahead"), duties, "/my-timetable"),
	]


def _registry_work() -> list:
	from educore.api.v1 import transcripts

	waiting = transcripts.queue()
	items = [_item(_("Transcripts to issue"), waiting["counts"]["Requested"], "/transcripts", since=_oldest(waiting["rows"], "requested_on"))]
	if _has(ENROLMENT) and frappe.has_permission("Student Applicant", "read"):
		items.append(_item(_("First-year students to enrol"), _to_enrol(), "/registrations", {"group": "first-year"}))
	return items


def _to_enrol() -> int:
	"""Offers the registry can enrol now: Approved, and accepted where the university asks for acceptance"""
	from educore.admissions import offers

	year = _intake_year()
	rows = frappe.get_list(
		"Student Applicant",
		filters={"application_status": "Approved", **({"academic_year": year} if year else {})},
		fields=["name", "educore_offer_status", "educore_applicant_user"],
		limit=0,
	)
	needs = bool(frappe.get_cached_doc("Admission Settings").enrolment_needs_acceptance)
	return sum(1 for r in rows if not (needs and r.educore_applicant_user and r.educore_offer_status != offers.ACCEPTED))


def _timetables_to_publish() -> int:
	"""Examination sessions still in draft that already have papers scheduled"""
	from educore.academics import exam_timetable as et

	drafts = frappe.get_all("Examination Session", filters={"status": et.DRAFT}, pluck="name")
	return sum(1 for s in drafts if frappe.db.exists("Examination Paper", {"session": s}))


def _graduation_candidates() -> int:
	"""Students who meet their programme's requirements and are not yet confirmed. Worked out for every student in
	scope, so it is kept for an hour per user rather than on every visit to Home."""
	key = f"educore:graduation-candidates:{frappe.session.user}"
	cached = frappe.cache.get_value(key)
	if cached is not None:
		return int(cached)
	from educore.academics import graduation

	names = frappe.get_list("Student", filters={"enabled": 1}, pluck="name", limit=0)
	count = sum(1 for n in names if graduation.progress(n)["status"] == graduation.ELIGIBLE)
	frappe.cache.set_value(key, count, expires_in_sec=3600)
	return count


def _approval_work(mine: list[str]) -> list:
	"""What waits for the approvals this user holds (the approval matrix, educore.access.approvals). Each queue
	on its own: one this person may not read adds nothing, the others still show."""
	from educore.academics import catalogue_setup, curriculum_versions as versions
	from educore.staff import access as staff_access
	from educore.api.v1 import admissions, course_changes, curriculum, discipline, examinations, registration, studies_requests, waivers
	from educore.api.v1 import payroll as payroll_api
	from educore.registration import rules as reg_rules

	def sheets():
		return examinations.sheets()["rows"]

	def count(rows, test):
		return sum(1 for r in rows if test(r))

	def access_work():
		return [_item(_("Staff access to confirm"), staff_access.waiting(), "/staff-access")]

	builders = {
		"admission_decision": lambda: [
			_item(
				_("Applications to decide"),
				(apps := admissions.applications(status="Applied", page_length=1))["counts"]["Applied"],
				"/admissions",
				{"status": "Applied"},
				since=_oldest(apps["rows"], "application_date"),
			)
		],
		"exam_timetable": lambda: [_item(_("Examination timetables to publish"), _timetables_to_publish(), "/examination-timetable")],
		"graduation": lambda: [_item(_("Graduation candidates to confirm"), _graduation_candidates(), "/graduation", {"tab": "Eligible"})],
		"studies_request": lambda: [
			_item(_("Changes to studies to decide"), (q := studies_requests.queue())["counts"]["Submitted"], "/changes-to-studies", since=_oldest(q["rows"], "submitted_on"))
		],
		"registration": lambda: [
			_item(_("Registrations to approve"), registration.queue()["counts"][reg_rules.SUBMITTED], "/registrations", {"group": "senior"}),
			_item(_("Course changes to decide"), course_changes.queue()["counts"]["Submitted"], "/registrations", {"group": "senior", "status": "changes"}),
		],
		"curriculum_version": lambda: [_item(_("Curriculum versions to approve"), len(curriculum.to_approve()), "/curriculum")],
		"catalogue": lambda: [_item(_("Course and programme proposals to decide"), catalogue_setup.waiting(), "/catalogue")],
		# one queue for the three kinds of staff position: each holder sees the requests they may confirm
		**dict.fromkeys(("access_academic", "access_finance", "access_other"), access_work),
		"curriculum_senate": lambda: [
			_item(_("Curriculum versions for the {0}").format(versions.approving_body()), len(curriculum.for_senate()), "/curriculum")
		],
		"assessment_plan": lambda: [
			_item(_("Assessment plans to approve"), count(sheets(), lambda r: r["status"] == "Draft" and r["plan_status"] == "Proposed" and not r["teaching"]), "/approvals")
		],
		"moderation": lambda: [_item(_("Marks to moderate"), count(sheets(), lambda r: r["status"] == "Submitted" and not r["teaching"]), "/approvals")],
		"marks": lambda: [
			_item(_("Marks to approve"), count(sheets(), lambda r: r["status"] == "Moderated"), "/examinations", {"tab": "Moderated"})
		],
		"results": lambda: [
			_item(_("Results to publish"), count(rows := sheets(), lambda r: r["status"] == "Approved"), "/examinations", {"tab": "Approved"}),
			_item(_("Supplementary results to publish"), count(rows, lambda r: r["supp_status"] == "Submitted"), "/examinations", {"tab": "supplementary"}),
		],
		"fee_waiver": lambda: [
			_item(_("Fee waivers to decide"), count(waivers.waivers_list()["rows"], lambda w: w.get("status") == "Requested"), "/waivers")
		],
		"payroll": lambda: [_item(_("Payroll to approve"), payroll_api.overview()["to_decide"], "/payroll")],
		"salary_change": lambda: [_item(_("Salary changes to approve"), payroll_api.changes_to_decide(), "/payroll", {"tab": "salaries"})],
		"bursary_award": _bursary_award_work,
		"sponsorship": _sponsorship_work,
		"staff_claim": _claims_work,
		"cash_up": lambda: [_item(_("Cash-ups to sign off"), _counter().to_sign(), "/counter", {"tab": "cash-ups"})],
		"fee_correction": lambda: [_item(_("Fee corrections to approve"), _corrections().to_decide(), "/fee-corrections")],
		"post_request": lambda: [_item(_("Post requests to decide"), _recruitment().waiting("dean"), "/post-requests", {"tab": "decide"})],
		"post_request_hr": lambda: [_item(_("Post requests to approve"), _recruitment().waiting("hr"), "/post-requests", {"tab": "decide"})],
		"academic_misconduct": lambda: [_item(_("Academic misconduct cases to decide"), _integrity().to_decide(), "/academic-misconduct", {"tab": "decide"})],
		"discipline_appeal": lambda: [
			_item(_("Disciplinary appeals to decide"), count(discipline.cases()["rows"], lambda r: r["status"] == "Appealed"), "/discipline", {"tab": "Appealed"})
		],
	}
	items, done = [], set()
	for key in mine:
		if key in builders and builders[key] not in done:
			done.add(builders[key])
			items += _safely(builders[key])
	return items


def _accreditation_work() -> list:
	from educore.academics import accreditation as acc
	from educore.api.v1 import accreditation

	rows = accreditation.programmes()["rows"]
	return [
		_item(_("Programmes not accredited"), sum(1 for r in rows if r["state"] in (acc.LAPSED, acc.NONE)), "/accreditation"),
		_item(_("Accreditations ending soon"), sum(1 for r in rows if r["state"] == acc.ENDING), "/accreditation"),
	]


def _policy_work() -> list:
	from educore.institution import policies

	due = policies.due_for_review()
	return [
		_item(_("Policies overdue for review"), sum(1 for p in due if policies.review_state(p.next_review) == policies.OVERDUE), "/policies", {"review": "Overdue"}, urgent=True),
		_item(_("Policies due for review"), sum(1 for p in due if policies.review_state(p.next_review) == policies.DUE), "/policies", {"review": "Due"}),
	]


def _curriculum_work() -> list:
	from educore.api.v1 import curriculum

	return [_item(_("Curriculum versions returned"), len(curriculum.returned()), "/curriculum")]


def _timetable_work() -> list:
	from educore.api.v1 import timetable

	unplaced = 0
	for campus in timetable.page()["campuses"]:
		unplaced += sum(1 for c in timetable.page(campus=campus)["classes"] if not c["hours"])
	return [_item(_("Classes without a time this semester"), unplaced, "/timetable")]


def _department_work() -> list:
	from educore.academics import workload
	from educore.api.v1 import academic_staff, teaching_allocation

	no_lecturer = sum(1 for r in teaching_allocation.classes()["rows"] if r["state"] == "no-lecturer")
	load = academic_staff.workload()
	over = sum(1 for r in load["rows"] if r.get("status") == workload.OVER)
	return [
		_item(_("Classes without a lecturer"), no_lecturer, "/teaching"),
		_item(_("Lecturers over the workload"), over, "/workload"),
	]


def _finance_work() -> list:
	from educore.api.v1 import student_payments

	return [_item(_("Payments to assign"), len(student_payments._waiting()), "/student-payments")]


def _residence_work() -> list:
	from educore.facilities import residences

	allocated = frappe.db.count("Residence Application", {"status": residences.ALLOCATED, "academic_year": residences._current_year()})
	return [
		_item(_("Residence applications to allocate"), len(residences.queue()), "/residences"),
		_item(_("Allocated students to check in"), allocated, "/residences", {"tab": "residents"}),
	]


def _financial_aid_work() -> list:
	from educore.finance import sponsor_portal

	return [
		_item(_("Sponsors asking to end a sponsorship"), sponsor_portal.end_requests(), "/sponsors"),
		_item(_("Bursary applications to consider"), len(frappe.get_list("Bursary Application", filters={"status": "Applied"}, pluck="name", limit=0)), "/bursaries"),
	]


def _claims_work() -> list:
	from educore.staff import claims

	q = claims.queue()
	return [
		_item(_("Claims to approve"), len(q["approve"]), "/claims", {"tab": "approve"}),
		_item(_("Examiners' claims to pay"), len(q["pay"]), "/claims", {"tab": "pay"}),
	]


def _counter():
	from educore.finance import counter

	return counter


def _corrections():
	from educore.finance import corrections

	return corrections


def _integrity():
	from educore.academics import integrity

	return integrity


def _exams_office_work() -> list:
	return [
		_item(_("Academic sanctions to apply to results"), _integrity().to_apply(), "/academic-misconduct", {"tab": "apply"}),
		_item(_("Sitting registers overdue"), _integrity().overdue(), "/exam-registers", {"tab": "campus"}, urgent=True),
	]


def _recruitment():
	from educore.staff import recruitment

	return recruitment


def _panel_work() -> list:
	return [_item(_("Shortlisted applicants to score"), _recruitment().to_score(), "/post-requests", {"tab": "panel"})]


def _invigilator_work() -> list:
	return [_item(_("Sitting registers to file"), _integrity().to_file(), "/exam-registers")]


def _fees_office_work() -> list:
	return [_item(_("Students behind on a payment arrangement"), _corrections().behind(), "/fee-corrections", {"tab": "arrangements"})]


def _claims_verify_work() -> list:
	from educore.staff import claims

	return [_item(_("Claims to verify"), len(claims.queue()["verify"]), "/claims", {"tab": "verify"})]


def _sponsorship_work() -> list:
	from educore.finance import sponsors

	return [_item(_("Sponsorships to approve"), len(sponsors.to_approve()), "/sponsors")]


def _bursary_award_work() -> list:
	from educore.finance import bursaries

	return [_item(_("Bursaries to award"), len(bursaries.to_award()), "/bursaries", {"tab": "award"})]


def _staff_leave_work() -> list:
	from educore.api.v1 import staff_leave

	data = staff_leave.queue()
	return [
		_item(_("Leave applications to decide"), data["to_decide"], "/staff-leave"),
		_item(_("Staff detail changes to verify"), data["changes_waiting"], "/staff-leave", {"tab": "changes"}),
	]


def _facilities_work() -> list:
	"""Bookings to approve, vehicles and equipment to hand out or overdue, faults to assign or fix"""
	from frappe.utils import add_days, now_datetime

	from educore.access import approvals
	from educore.facilities import bookings, maintenance

	user = frappe.session.user
	items = []
	if approvals.can(bookings.APPROVAL):
		waiting = frappe.get_all("Facility Booking", filters={"status": bookings.WAITING}, fields=["name", "status", "booked_by", "campus"])
		items.append(_item(_("Bookings to approve"), sum(1 for b in waiting if bookings.can_decide(b, user)), "/bookings", {"tab": "decide"}))
	if _has(("Facilities Manager",)):
		mine = list(bookings.campuses_of(user))
		items.append(
			_item(
				_("Vehicles and equipment to hand out today"),
				frappe.db.count("Facility Booking", {"campus": ("in", mine), "kind": ("!=", bookings.ROOM), "status": bookings.CONFIRMED, "starts_on": ("<=", add_days(now_datetime(), 1))}),
				"/bookings",
				{"tab": "campus"},
			)
		)
		items.append(_item(_("Vehicles and equipment not returned"), len(bookings.overdue(mine)), "/bookings", {"tab": "campus"}, urgent=True))
		items.append(_item(_("Faults to assign"), frappe.db.count("Maintenance Request", {"campus": ("in", mine), "status": maintenance.REPORTED}), "/maintenance", {"tab": "campus"}))
		items.append(
			_item(
				_("Faults overdue"),
				frappe.db.count("Maintenance Request", {"campus": ("in", mine), "status": ("in", maintenance.OPEN), "due_by": ("<", frappe.utils.now_datetime())}),
				"/maintenance",
				{"tab": "campus"},
			)
		)
	items.append(_item(_("Faults to fix"), frappe.db.count("Maintenance Request", {"technician_user": user, "status": maintenance.ASSIGNED}), "/maintenance", {"tab": "jobs"}))
	return items


def _purchase_work() -> list:
	"""Purchase requests and asset disposals to decide; assets to acknowledge"""
	from educore.access import approvals
	from educore.procurement import assets, requests
	from educore.staff import leave as staff_leave

	items = [_item(_("Purchase requests to approve"), len(requests.queue()), "/purchase-requests", {"tab": "decide"})]
	if approvals.can(assets.APPROVAL):
		items.append(_item(_("Asset disposals to approve"), len(assets.disposals_waiting()), "/purchase-requests", {"tab": "disposals"}))
	employee = staff_leave.employee_of()
	if employee:
		items.append(_item(_("Assets to acknowledge"), assets.unacknowledged(employee), "/my-hr", {"tab": "assets"}))
	return items


def _attendance_work() -> list:
	from educore.staff import attendance

	return [_item(_("Staff attendance to review"), len(attendance.to_review()), "/staff-attendance")]


def _payroll_work() -> list:
	from educore.staff import payroll

	items = []
	if _has(payroll.PREPARE_ROLES):
		returned = frappe.db.count("Payroll Run", {"status": payroll.RETURNED})
		items.append(_item(_("Payroll returned for correction"), returned, "/payroll"))
	if _has(("Bursar", "Finance Officer")) and not payroll.confirmed():
		items.append(_item(_("Tax tables to confirm"), 1, "/payroll", {"tab": "tables"}))
	return items


def _hr_work() -> list:
	from educore.api.v1 import academic_staff

	rows = academic_staff.staff()["rows"]
	return [_item(_("Lecturers without an HR staff record"), sum(1 for r in rows if r["state"] != "Left" and "HR staff record" in r["missing"]), "/academic-staff", {"tab": "Incomplete"})]


def _lessons_today() -> list[dict]:
	"""The signed-in lecturer's lessons today, in order, each with its module and whether its register is taken"""
	from educore.academics import attendance

	out = []
	for g in _my_groups():
		code = frappe.db.get_value("Course", g.course, "educore_course_code")
		for lesson in attendance.lessons(g.name, nowdate()):
			out.append({**lesson, "group": g.name, "code": code or g.course, "course": frappe.db.get_value("Course", g.course, "course_name")})
	return sorted(out, key=lambda l: l["start_time"])


def _service_work() -> list:
	from educore.api.v1 import service_requests

	from educore.academics.service_requests import offices

	rows = [r for r in service_requests.queue()["rows"] if r["status"] in ("Submitted", "In progress")]
	late = [r for r in rows if r["overdue"]]
	overdue = _item(_("Student enquiries overdue"), len(late), "/enquiries", {"tab": "overdue"}, urgent=True, since=_oldest(late, "submitted_on"))
	# the Registrar oversees the offices: only what is late; those who answer see everything waiting
	if not set(frappe.get_roles()) & set(offices().values()):
		return [overdue]
	on_time = [r for r in rows if not r["overdue"]]
	return [overdue, _item(_("Student enquiries to answer"), len(rows), "/enquiries", since=_oldest(rows, "submitted_on"), due=_oldest(on_time, "due_on"))]


def _discipline_work() -> list:
	from educore.api.v1 import discipline

	rows = discipline.cases()["rows"]
	items = []
	if _has(("Student Affairs Officer",)):
		week_end = str(frappe.utils.add_days(nowdate(), 7))
		items += [
			_item(_("Misconduct reports to look into"), sum(1 for r in rows if r["status"] == "Reported"), "/discipline"),
			_item(_("Disciplinary hearings this week"), sum(1 for r in rows if r["status"] == "Hearing" and r["hearing_on"] and r["hearing_on"][:10] <= week_end), "/discipline", {"tab": "Hearing"}),
		]
	return items
