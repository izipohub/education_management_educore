"""Management dashboards: enrolment and admissions, results, fees and staff, the campuses side by side with this
year against the same date last year.

- Who sees what: Executive Management sees every section across the university; the Registrar enrolment and results,
  the Bursar and Finance fees, HR staff (staff costs for the HR Manager only); a Campus Director every section for
  their campus; a Dean the faculty's enrolment and results, a Head of Department the department's results. Campus
  scope comes from the user's campuses (educore.access.scope), faculty and department scope from the courses and
  programmes they may read.
- Each measure is counted per campus, with the university's total, last year's total at the same date (the whole
  year for a past year) and the change. Rates are worked out from their parts, never summed.
- Last year is "the same date a year earlier": applications submitted, offers made, fees invoiced and collected,
  staff in post by then. Results compare the whole academic year with the one before.
"""

import frappe
from frappe import _
from frappe.utils import add_years, cint, flt, formatdate, getdate, nowdate

from educore.finance import financial_year

EXECUTIVE = ("Executive Management",)
SECTIONS = {
	"enrolment": (*EXECUTIVE, "Registrar", "Campus Director", "Dean"),
	"results": (*EXECUTIVE, "Registrar", "Campus Director", "Dean", "Head of Department"),
	"fees": (*EXECUTIVE, "Bursar", "Finance Officer", "Campus Director"),
	"staff": (*EXECUTIVE, "Campus Director", "HR Manager", "HR User"),
}
#: who sees what the staff cost
STAFF_COST = (*EXECUTIVE, "Campus Director", "HR Manager")
#: academic positions (the rest are administrative and support staff)
ACADEMIC = ("Lecturer", "Senior Lecturer", "Associate Professor", "Professor", "Head of Department", "Dean")
#: employees on no campus: the university's central offices
CENTRAL = "Central offices"


def _roles() -> set[str]:
	return set(frappe.get_roles())


def sections() -> list[str]:
	mine = _roles()
	return [s for s, roles in SECTIONS.items() if mine & set(roles)]


def _require(section: str):
	if section not in sections():
		frappe.throw(_("Not permitted"), frappe.PermissionError)


def _campuses() -> list[str]:
	from educore.access.scope import campuses

	return sorted(campuses())


def _all_campuses() -> bool:
	return len(_campuses()) == frappe.db.count("Campus")


# --- a measure ------------------------------------------------------------------------------------------


def _measure(label: str, kind: str, values: dict, last: dict | None, campuses: list[str], total=None, last_total=None, note: str | None = None) -> dict:
	"""One row: the value per campus, the total, last year's total and the change"""
	this_total = total if total is not None else sum(flt(values.get(c)) for c in campuses)
	if last is None and last_total is None:
		before = None
	else:
		before = last_total if last_total is not None else sum(flt((last or {}).get(c)) for c in campuses)
	change = None
	if before is not None:
		if kind == "percent":
			change = round(flt(this_total) - flt(before), 1)  # points
		elif before:
			change = round(100 * (flt(this_total) - flt(before)) / abs(flt(before)), 1)
	return {
		"label": label,
		"kind": kind,
		"values": {c: values.get(c, 0 if kind != "percent" else None) for c in campuses},
		"last_values": {c: (last or {}).get(c) for c in campuses} if last is not None else None,
		"total": this_total,
		"last": before,
		"change": change,
		"note": note,
	}


def _rate(part: dict, whole: dict, campuses: list[str]) -> tuple[dict, float | None]:
	values = {c: (round(100 * flt(part.get(c)) / flt(whole[c]), 1) if flt(whole.get(c)) else None) for c in campuses}
	p, w = sum(flt(part.get(c)) for c in campuses), sum(flt(whole.get(c)) for c in campuses)
	return values, (round(100 * p / w, 1) if w else None)


def _count_by(rows, key="campus") -> dict:
	out: dict = {}
	for r in rows:
		out[r[key]] = out.get(r[key], 0) + 1
	return out


def _dates(year: int) -> tuple[str, str]:
	"""The date this financial year's figures run to (today, or the year's end for a past year) and the same date last year"""
	today = getdate(nowdate())
	as_of = today if year >= financial_year.year_of(today) else financial_year.bounds(year)[1]
	return str(as_of), str(add_years(as_of, -1))


def _financial_years(first_day) -> tuple[list[int], dict]:
	"""The financial years from the one holding the first record to this one, newest first, and how each is written"""
	now = financial_year.year_of()
	first = financial_year.year_of(first_day) if first_day else now
	years = list(range(now, min(first, now) - 1, -1))
	return years, {str(y): financial_year.label(y) for y in years}


def _page(section: str, year, years: list, campuses: list[str], as_of: str, last_as_of: str, measures: list, tables: list, year_labels: dict | None = None) -> dict:
	return {
		"section": section,
		"year": year,
		"years": years,
		"year_labels": year_labels or {},
		"campuses": campuses,
		"as_of": as_of,
		"last_as_of": last_as_of,
		"measures": [m for m in measures if m],
		"tables": tables,
	}


@frappe.whitelist(methods=["GET"])
def overview() -> dict:
	mine = sections()
	if not mine:
		frappe.throw(_("The management dashboards are for the university's leaders"), frappe.PermissionError)
	return {"sections": mine, "campuses": _campuses(), "all_campuses": _all_campuses()}


# --- enrolment and admissions ---------------------------------------------------------------------------


def _programmes() -> list[str]:
	return frappe.get_list("Program", pluck="name", limit=0)


def _applicants(year: str, programmes: list[str], campuses: list[str]) -> list:
	return frappe.get_all(
		"Student Applicant",
		filters={"academic_year": year, "campus": ("in", campuses or [""]), "program": ("in", programmes or [""]), "application_status": ("!=", "Draft")},
		fields=["campus", "program", "application_status as status", "application_date", "educore_decided_on as decided_on", "educore_offer_responded_on as responded_on"],
		limit=0,
	)


def _enrolment_counts(year: str, as_of: str, programmes: list[str], campuses: list[str]) -> dict:
	rows = _applicants(year, programmes, campuses)
	end = f"{as_of} 23:59:59"
	applied = [r for r in rows if r.application_date and str(r.application_date) <= as_of]
	offered = [r for r in rows if r.status in ("Approved", "Admitted", "Declined", "Lapsed") and (not r.decided_on or str(r.decided_on) <= end)]
	admitted = [r for r in rows if r.status == "Admitted" and (not r.responded_on or str(r.responded_on) <= end)]
	registered = frappe.get_all(
		"Program Enrollment",
		filters={"academic_year": year, "docstatus": 1, "campus": ("in", campuses or [""]), "program": ("in", programmes or [""]), "enrollment_date": ("<=", as_of)},
		fields=["campus", "program", "student"],
		limit=0,
	)
	return {"applied": applied, "offered": offered, "admitted": admitted, "registered": registered}


@frappe.whitelist(methods=["GET"])
def enrolment(year: str | None = None) -> dict:
	_require("enrolment")
	campuses = _campuses()
	programmes = _programmes()
	years = sorted({y for y in frappe.get_all("Student Applicant", filters={"academic_year": ("is", "set")}, pluck="academic_year", distinct=True)}, reverse=True)
	year = year or (years[0] if years else str(getdate().year))
	previous = str(cint(year) - 1)
	# an intake's applications come in the year before it: the same date a year earlier is the same point
	today = getdate(nowdate())
	as_of = str(today) if cint(year) >= today.year else f"{cint(year)}-12-31"
	last_as_of = str(add_years(getdate(as_of), -1))
	now = _enrolment_counts(year, as_of, programmes, campuses)
	before = _enrolment_counts(previous, last_as_of, programmes, campuses)
	had_last = bool(frappe.db.exists("Student Applicant", {"academic_year": previous}))

	def m(label, key, note=None):
		return _measure(label, "count", _count_by(now[key]), _count_by(before[key]) if had_last else None, campuses, note=note)

	conversion, total_conv = _rate(_count_by(now["admitted"]), _count_by(now["applied"]), campuses)
	last_conv, last_total_conv = _rate(_count_by(before["admitted"]), _count_by(before["applied"]), campuses)
	measures = [
		m(_("Applications"), "applied"),
		m(_("Offers made"), "offered"),
		m(_("Offers accepted"), "admitted"),
		_measure(_("Applications admitted"), "percent", conversion, last_conv if had_last else None, campuses, total_conv, last_total_conv if had_last else None),
		m(_("Students registered"), "registered", _("The intake year's registrations approved")),
	]
	by_programme: dict = {}
	for key in ("applied", "offered", "admitted", "registered"):
		for r in now[key]:
			by_programme.setdefault(r.program, {"applied": 0, "offered": 0, "admitted": 0, "registered": 0, "last": 0})[key] += 1
	for r in before["applied"]:
		if r.program in by_programme:
			by_programme[r.program]["last"] += 1
	rows = [{"programme": p, **v} for p, v in sorted(by_programme.items(), key=lambda kv: -kv[1]["applied"])]
	tables = [
		{
			"title": _("By programme"),
			"columns": [
				{"key": "programme", "label": _("Programme")},
				{"key": "applied", "label": _("Applications"), "kind": "count"},
				{"key": "offered", "label": _("Offers"), "kind": "count"},
				{"key": "admitted", "label": _("Accepted"), "kind": "count"},
				{"key": "registered", "label": _("Registered"), "kind": "count"},
				{"key": "last", "label": _("Applications last year"), "kind": "count"},
			],
			"rows": rows,
		}
	]
	return _page("enrolment", year, years, campuses, as_of, last_as_of, measures, tables)


# --- results --------------------------------------------------------------------------------------------


def _sheets(year: str, courses: dict, campuses: list[str]) -> list:
	return frappe.get_all(
		"Mark Sheet",
		filters={"academic_year": year, "course": ("in", list(courses) or [""]), "campus": ("in", campuses or [""])},
		fields=["name", "course", "campus", "status", "published_on"],
		limit=0,
	)


def _results(year: str, courses: dict, campuses: list[str]) -> dict:
	from educore.academics import results

	sheets = _sheets(year, courses, campuses)
	published = [s for s in sheets if s.published_on]
	entries = frappe.get_all(
		"Mark Sheet Entry",
		filters={"parent": ("in", [s.name for s in published] or [""]), "parenttype": "Mark Sheet", "result": ("is", "set")},
		fields=["parent", "result", "final_mark"],
		limit=0,
	)
	campus_of = {s.name: s.campus for s in published}
	out = {"classes": _count_by(sheets), "published": _count_by(published), "decided": {}, "passed": {}, "supplementary": {}, "marks": {}, "by_sheet": {}}
	for e in entries:
		c = campus_of[e.parent]
		out["decided"][c] = out["decided"].get(c, 0) + 1
		sheet = out["by_sheet"].setdefault(e.parent, {"decided": 0, "passed": 0, "marks": []})
		sheet["decided"] += 1
		if e.result == results.PASS:
			out["passed"][c] = out["passed"].get(c, 0) + 1
			sheet["passed"] += 1
		if e.result == results.SUPPLEMENTARY:
			out["supplementary"][c] = out["supplementary"].get(c, 0) + 1
		if e.result in (results.PASS, results.SUPPLEMENTARY, results.FAIL):
			out["marks"].setdefault(c, []).append(flt(e.final_mark))
			sheet["marks"].append(flt(e.final_mark))
	out["sheets"] = published
	return out


def _average(marks: dict, campuses: list[str]) -> tuple[dict, float | None]:
	values = {c: (round(sum(marks[c]) / len(marks[c]), 1) if marks.get(c) else None) for c in campuses}
	every = [m for c in campuses for m in marks.get(c, [])]
	return values, (round(sum(every) / len(every), 1) if every else None)


@frappe.whitelist(methods=["GET"])
def results(year: str | None = None) -> dict:
	_require("results")
	from educore.api.v1.teaching_allocation import _courses

	campuses = _campuses()
	courses = _courses()
	years = sorted(set(frappe.get_all("Mark Sheet", pluck="academic_year", distinct=True)), reverse=True)
	year = year or (years[0] if years else str(getdate().year))
	previous = str(cint(year) - 1)
	now = _results(year, courses, campuses)
	before = _results(previous, courses, campuses)
	had_last = bool(before["sheets"])
	pass_rate, pass_total = _rate(now["passed"], now["decided"], campuses)
	last_rate, last_rate_total = _rate(before["passed"], before["decided"], campuses)
	avg, avg_total = _average(now["marks"], campuses)
	last_avg, last_avg_total = _average(before["marks"], campuses)
	lb = (lambda d: d) if had_last else (lambda d: None)
	standing = frappe.get_all(
		"Student",
		filters={"enabled": 1, "campus": ("in", campuses or [""]), "educore_academic_standing": ("in", ("Probation", "Excluded"))},
		fields=["campus"],
		limit=0,
	)
	measures = [
		_measure(_("Classes"), "count", now["classes"], lb(before["classes"]), campuses),
		_measure(_("Classes with results published"), "count", now["published"], lb(before["published"]), campuses),
		_measure(_("Results"), "count", now["decided"], lb(before["decided"]), campuses, note=_("A student's result in one class")),
		_measure(_("Pass rate"), "percent", pass_rate, lb(last_rate), campuses, pass_total, last_rate_total if had_last else None),
		_measure(_("Average final mark"), "number", avg, lb(last_avg), campuses, avg_total, last_avg_total if had_last else None),
		_measure(_("Supplementary examinations"), "count", now["supplementary"], lb(before["supplementary"]), campuses),
		# a faculty or department sees its classes, not the students' standing across the university
		_measure(_("Students on probation or excluded"), "count", _count_by(standing), None, campuses, note=_("Now"))
		if _roles() & {*EXECUTIVE, "Registrar", "Campus Director"}
		else None,
	]
	last_by_course = {}
	for s in before["sheets"]:
		b = before["by_sheet"].get(s.name)
		if b and b["decided"]:
			last_by_course[(s.course, s.campus)] = round(100 * b["passed"] / b["decided"], 1)
	rows = []
	for s in now["sheets"]:
		b = now["by_sheet"].get(s.name) or {"decided": 0, "passed": 0, "marks": []}
		c = courses.get(s.course)
		rows.append(
			{
				"course": f"{c.code} {c.course_name}" if c and c.code else s.course,
				"campus": s.campus,
				"students": b["decided"],
				"pass_rate": round(100 * b["passed"] / b["decided"], 1) if b["decided"] else None,
				"average": round(sum(b["marks"]) / len(b["marks"]), 1) if b["marks"] else None,
				"last": last_by_course.get((s.course, s.campus)),
			}
		)
	rows.sort(key=lambda r: (r["pass_rate"] if r["pass_rate"] is not None else 101, r["course"]))
	tables = [
		{
			"title": _("By class, lowest pass rate first"),
			"columns": [
				{"key": "course", "label": _("Course")},
				{"key": "campus", "label": _("Campus")},
				{"key": "students", "label": _("Results"), "kind": "count"},
				{"key": "pass_rate", "label": _("Pass rate"), "kind": "percent"},
				{"key": "average", "label": _("Average"), "kind": "number"},
				{"key": "last", "label": _("Pass rate last year"), "kind": "percent"},
			],
			"rows": rows,
		}
	]
	return _page("results", year, years, campuses, None, None, measures, tables)


# --- fees -----------------------------------------------------------------------------------------------


def _invoiced(campuses: list[str], start: str, end: str) -> dict:
	rows = frappe.db.sql(
		"""select campus, sum(grand_total) from `tabSales Invoice`
		where docstatus = 1 and campus in %(campuses)s and posting_date between %(start)s and %(end)s group by campus""",
		{"campuses": campuses or [""], "start": start, "end": end},
	)
	return {c: flt(v, 2) for c, v in rows}


def _collected(campuses: list[str], start: str, end: str, by_month: bool = False):
	"""Payments against the campuses' invoices posted between the dates (any year's invoices)"""
	rows = frappe.db.sql(
		f"""select si.campus, {"month(gl.posting_date)" if by_month else "0"}, sum(gl.credit - gl.debit)
		from `tabGL Entry` gl join `tabSales Invoice` si on si.name = gl.against_voucher
		where gl.against_voucher_type = 'Sales Invoice' and gl.voucher_type != 'Sales Invoice' and gl.is_cancelled = 0
		and si.campus in %(campuses)s and gl.posting_date between %(start)s and %(end)s and gl.party_type = 'Customer'
		group by 1, 2""",
		{"campuses": campuses or [""], "start": start, "end": end},
	)
	if by_month:
		return rows
	return {c: flt(v, 2) for c, _m, v in rows}


def _owed(campuses: list[str], as_of: str, students: bool | None = None) -> dict:
	"""What the campuses' invoices still owed on the date. From ERPNext's Payment Ledger, not the GL: a payment set
	against an invoice later (Payment Reconciliation: money paid ahead, a sponsor's remittance) moves only there."""
	who = "" if students is None else ("and si.student is not null and si.student != ''" if students else "and (si.student is null or si.student = '')")
	rows = frappe.db.sql(
		f"""select si.campus, sum(ple.amount)
		from `tabPayment Ledger Entry` ple join `tabSales Invoice` si on si.name = ple.against_voucher_no
		where ple.against_voucher_type = 'Sales Invoice' and ple.delinked = 0 and ple.party_type = 'Customer'
		and si.docstatus = 1 and si.campus in %(campuses)s and ple.posting_date <= %(as_of)s {who}
		group by si.campus""",
		{"campuses": campuses or [""], "as_of": as_of},
	)
	return {c: flt(v, 2) for c, v in rows}


def _ageing(campuses: list[str]) -> dict:
	"""What is owed now by how long it is overdue. An invoice paid in instalments is aged by each instalment's due
	date (its Payment Schedule), the earliest paid first: its own due date is the last instalment's, so a student who
	missed every instalment but the last would otherwise show as not yet due."""
	today = getdate(nowdate())
	buckets = {"current": {}, "30": {}, "90": {}, "over": {}, "credit": {}}

	def add(campus, due, amount):
		days = (today - getdate(due)).days if due else 0
		key = "current" if days <= 0 else "30" if days <= 30 else "90" if days <= 90 else "over"
		buckets[key][campus] = flt(buckets[key].get(campus)) + flt(amount)

	invoices = frappe.get_all(
		"Sales Invoice",
		filters={"docstatus": 1, "campus": ("in", campuses or [""]), "outstanding_amount": ("!=", 0)},
		fields=["name", "campus", "due_date", "outstanding_amount", "grand_total", "rounded_total"],
		limit=0,
	)
	owing = [r.name for r in invoices if flt(r.outstanding_amount) > 0]
	schedules: dict[str, list] = {}
	if owing:
		for row in frappe.get_all(
			"Payment Schedule",
			filters={"parenttype": "Sales Invoice", "parent": ("in", owing)},
			fields=["parent", "due_date", "payment_amount"],
			order_by="parent asc, due_date asc, idx asc",
			limit=0,
		):
			schedules.setdefault(row.parent, []).append(row)
	for r in invoices:
		if flt(r.outstanding_amount) < 0:
			# credit notes and payments in advance: owed back, so the buckets add up to what is owed
			buckets["credit"][r.campus] = flt(buckets["credit"].get(r.campus)) + flt(r.outstanding_amount)
			continue
		rows = schedules.get(r.name) or []
		if len(rows) < 2:
			add(r.campus, r.due_date, r.outstanding_amount)
			continue
		# what was paid settles the earliest instalments first; the rest is aged by each instalment's date
		paid = flt(sum(flt(x.payment_amount) for x in rows) - flt(r.outstanding_amount), 2)
		left = flt(r.outstanding_amount)
		for x in rows:
			unpaid = max(flt(x.payment_amount) - max(paid, 0), 0)
			paid -= flt(x.payment_amount)
			unpaid = min(unpaid, left)
			if unpaid > 0:
				add(r.campus, x.due_date, unpaid)
				left = flt(left - unpaid, 2)
		if left > 0:  # rounding, or a schedule that does not add up to the invoice
			add(r.campus, r.due_date, left)
	return buckets


#: invoices with no student: the sponsors'; a student's invoice not for a year's fees: charges (residence, transcripts)
SPONSORS, OTHER = "Sponsors", "Other charges"


def _by_programme(campuses: list[str], start: str, end: str, as_of: str) -> list[dict]:
	"""Invoiced, collected and owed in the year, by the programme each invoice is for"""
	args = {"campuses": campuses or [""], "start": start, "end": end, "as_of": as_of}
	has = "case when coalesce(si.student, '') = '' then 0 else 1 end"
	join = "left join `tabProgram Enrollment` pe on pe.name = si.educore_program_enrollment"
	out: dict[str, dict] = {}

	def add(rows, key):
		for program, student, value in rows:
			row = out.setdefault(program or (OTHER if student else SPONSORS), {"invoiced": 0.0, "collected": 0.0, "owed": 0.0})
			row[key] += flt(value)

	add(
		frappe.db.sql(
			f"""select pe.program, {has}, sum(si.grand_total) from `tabSales Invoice` si {join}
			where si.docstatus = 1 and si.campus in %(campuses)s and si.posting_date between %(start)s and %(end)s
			group by pe.program, {has}""",
			args,
		),
		"invoiced",
	)
	add(
		frappe.db.sql(
			f"""select pe.program, {has}, sum(gl.credit - gl.debit)
			from `tabGL Entry` gl join `tabSales Invoice` si on si.name = gl.against_voucher {join}
			where gl.against_voucher_type = 'Sales Invoice' and gl.voucher_type != 'Sales Invoice' and gl.is_cancelled = 0
			and gl.party_type = 'Customer' and si.campus in %(campuses)s and gl.posting_date between %(start)s and %(end)s
			group by pe.program, {has}""",
			args,
		),
		"collected",
	)
	add(
		frappe.db.sql(
			f"""select pe.program, {has}, sum(ple.amount)
			from `tabPayment Ledger Entry` ple join `tabSales Invoice` si on si.name = ple.against_voucher_no {join}
			where ple.against_voucher_type = 'Sales Invoice' and ple.delinked = 0 and ple.party_type = 'Customer'
			and si.docstatus = 1 and si.campus in %(campuses)s and ple.posting_date <= %(as_of)s
			group by pe.program, {has}""",
			args,
		),
		"owed",
	)
	rows = []
	for name, r in out.items():
		if not any(abs(v) >= 0.005 for v in r.values()):
			continue
		rate = round(100 * r["collected"] / r["invoiced"], 1) if r["invoiced"] > 0 else None
		rows.append({"programme": name, **{k: round(v, 2) for k, v in r.items()}, "rate": rate})
	# the programmes by what they invoiced, sponsors and other charges after them
	rows.sort(key=lambda r: (r["programme"] in (SPONSORS, OTHER), -r["invoiced"], r["programme"]))
	for r in rows:
		if r["programme"] in (SPONSORS, OTHER):
			r["programme"] = _(r["programme"])
	return rows


#: who sees the students owing most by name: the fees office, not every dashboard reader
OWING_ROLES = ("Bursar", "Finance Officer")
#: how many students the list of those owing most shows
OWING_MOST = 25


def _owing_most(campuses: list[str]) -> list[dict]:
	"""The students who owe most now, with what is overdue and the last reminder (educore.finance.reminders)"""
	from educore.finance import instalments

	top = frappe.db.sql(
		"""select si.student, sum(si.outstanding_amount) as owed from `tabSales Invoice` si
		where si.docstatus = 1 and si.campus in %(campuses)s and si.student is not null and si.student != ''
		group by si.student having sum(si.outstanding_amount) > 0 order by owed desc limit %(limit)s""",
		{"campuses": campuses or [""], "limit": OWING_MOST},
		as_dict=True,
	)
	rows = []
	for t in top:
		name = frappe.db.get_value("Student", t.student, "student_name")
		program = frappe.db.get_value("Program Enrollment", {"student": t.student, "docstatus": 1}, "program", order_by="enrollment_date desc")
		last = frappe.db.get_value("Fee Reminder", {"student": t.student}, "sent_on", order_by="sent_on desc")
		rows.append(
			{
				"student": f"{name} ({t.student})" if name else t.student,
				"programme": program or "",
				"owed": round(flt(t.owed), 2),
				"overdue": round(flt(instalments.due(t.student)["overdue"]), 2),
				"reminded": formatdate(last) if last else "",
			}
		)
	return rows


@frappe.whitelist(methods=["GET"])
def fees(year: str | int | None = None) -> dict:
	_require("fees")
	campuses = _campuses()
	first_day = frappe.db.sql("select min(posting_date) from `tabSales Invoice` where docstatus = 1")[0][0]
	years, labels = _financial_years(first_day)
	year = cint(year) or years[0]
	as_of, last_as_of = _dates(year)
	start, last_start = str(financial_year.bounds(year)[0]), str(financial_year.bounds(year - 1)[0])
	had_last = years[-1] <= year - 1
	invoiced, last_invoiced = _invoiced(campuses, start, as_of), _invoiced(campuses, last_start, last_as_of)
	collected, last_collected = _collected(campuses, start, as_of), _collected(campuses, last_start, last_as_of)
	owed, last_owed = _owed(campuses, as_of), _owed(campuses, last_as_of)
	rate, rate_total = _rate(collected, invoiced, campuses)
	last_rate, last_rate_total = _rate(last_collected, last_invoiced, campuses)
	lb = (lambda d: d) if had_last else (lambda d: None)
	current = year == years[0]
	ageing = _ageing(campuses) if current else None
	measures = [
		_measure(_("Invoiced"), "money", invoiced, lb(last_invoiced), campuses, note=_("Fees invoiced in the year, less credit notes")),
		_measure(_("Collected"), "money", collected, lb(last_collected), campuses, note=_("Payments received in the year")),
		_measure(_("Collected of invoiced"), "percent", rate, lb(last_rate), campuses, rate_total, last_rate_total if had_last else None),
		_measure(_("Owed"), "money", owed, lb(last_owed), campuses, note=_("All years' invoices, on the date")),
		_measure(_("Owed by sponsors"), "money", _owed(campuses, as_of, students=False), lb(_owed(campuses, last_as_of, students=False)), campuses),
		*(
			[
				_measure(_("Not yet due"), "money", ageing["current"], None, campuses),
				_measure(_("Overdue up to 30 days"), "money", ageing["30"], None, campuses),
				_measure(_("Overdue 31 to 90 days"), "money", ageing["90"], None, campuses),
				_measure(_("Overdue more than 90 days"), "money", ageing["over"], None, campuses),
				_measure(_("In credit"), "money", ageing["credit"], None, campuses, note=_("Credit notes and payments in advance")),
			]
			if ageing
			else []
		),
	]
	first_month = financial_year.start_month()  # the months in the order of the financial year
	months: dict = {(first_month - 1 + i) % 12 + 1: {"collected": 0.0, "last": 0.0} for i in range(12)}
	for _c, m, v in _collected(campuses, start, as_of, by_month=True):
		months[cint(m)]["collected"] += flt(v)
	for _c, m, v in _collected(campuses, last_start, str(financial_year.bounds(year - 1)[1]), by_month=True):
		months[cint(m)]["last"] += flt(v)
	names = financial_year.MONTHS
	rows = [{"month": _(names[m - 1]), "collected": round(r["collected"], 2), "last": round(r["last"], 2)} for m, r in months.items()]
	tables = [
		{
			"title": _("Collected by month"),
			"columns": [
				{"key": "month", "label": _("Month")},
				{"key": "collected", "label": financial_year.label(year), "kind": "money"},
				{"key": "last", "label": financial_year.label(year - 1), "kind": "money"},
			],
			"rows": rows,
		},
		{
			"title": _("By programme"),
			"columns": [
				{"key": "programme", "label": _("Programme")},
				{"key": "invoiced", "label": _("Invoiced"), "kind": "money"},
				{"key": "collected", "label": _("Collected"), "kind": "money"},
				{"key": "rate", "label": _("Collected of invoiced"), "kind": "percent"},
				{"key": "owed", "label": _("Owed"), "kind": "money"},
			],
			"rows": _by_programme(campuses, start, as_of, as_of),
		},
	]
	if current and _roles() & set(OWING_ROLES):
		tables.append(
			{
				"title": _("Students owing most"),
				"columns": [
					{"key": "student", "label": _("Student")},
					{"key": "programme", "label": _("Programme")},
					{"key": "owed", "label": _("Owed"), "kind": "money"},
					{"key": "overdue", "label": _("Overdue"), "kind": "money"},
					{"key": "reminded", "label": _("Last reminded")},
				],
				"rows": _owing_most(campuses),
			}
		)
	return _page("fees", year, years, campuses, as_of, last_as_of, measures, tables, labels)


# --- staff ----------------------------------------------------------------------------------------------


def _staff_campuses() -> list[str]:
	"""The campuses, and the central offices for those who see the whole university"""
	campuses = _campuses()
	return [*campuses, CENTRAL] if _all_campuses() else campuses


def _employees(as_of: str, columns: list[str]) -> list:
	branch_to_campus = {c.branch: c.name for c in frappe.get_all("Campus", fields=["name", "branch"]) if c.branch}
	out = []
	for e in frappe.get_all(
		"Employee",
		filters={"date_of_joining": ("<=", as_of)},
		fields=["name", "branch", "designation", "date_of_joining", "relieving_date", "status"],
		limit=0,
	):
		if e.relieving_date and str(e.relieving_date) <= as_of:
			continue
		if not e.relieving_date and e.status == "Left":
			continue
		e.campus = branch_to_campus.get(e.branch) or (CENTRAL if not e.branch else e.branch)
		if e.campus in columns:
			out.append(e)
	return out


def _leave(employees: dict, start: str, end: str, leave_type: str | None = None) -> dict:
	filters = {"status": "Approved", "docstatus": 1, "from_date": ("between", (start, end)), "employee": ("in", list(employees) or [""])}
	if leave_type:
		filters["leave_type"] = leave_type
	out: dict = {}
	for r in frappe.get_all("Leave Application", filters=filters, fields=["employee", "total_leave_days"], limit=0):
		c = employees[r.employee]
		out[c] = flt(out.get(c)) + flt(r.total_leave_days)
	return out


def _absences(employees: dict, start: str, end: str) -> dict:
	out: dict = {}
	for r in frappe.get_all(
		"Staff Attendance Note",
		filters={"date": ("between", (start, end)), "outcome": ("in", ("Not excused", "Unpaid leave")), "employee": ("in", list(employees) or [""])},
		fields=["employee"],
		limit=0,
	):
		c = employees[r.employee]
		out[c] = out.get(c, 0) + 1
	return out


def _cost(columns: list[str], start: str, end: str) -> dict:
	"""Approved payroll: gross pay and the employer's pension and Social Security, per campus"""
	branch_to_campus = {c.branch: c.name for c in frappe.get_all("Campus", fields=["name", "branch"]) if c.branch}
	out: dict = {}
	for r in frappe.db.sql(
		"""select l.branch, sum(l.gross + l.pension_employer + l.ssc_employer) from `tabPayroll Run Line` l
		join `tabPayroll Run` r on r.name = l.parent where r.status = 'Approved' and r.period between %s and %s group by l.branch""",
		(start, end),
	):
		campus = branch_to_campus.get(r[0]) or (CENTRAL if not r[0] else r[0])
		if campus in columns:
			out[campus] = flt(out.get(campus)) + flt(r[1], 2)
	return out


@frappe.whitelist(methods=["GET"])
def staff(year: str | int | None = None) -> dict:
	_require("staff")
	columns = _staff_campuses()
	first_day = frappe.db.sql("select min(date_of_joining) from tabEmployee")[0][0]
	years, labels = _financial_years(first_day)
	year = cint(year) or years[0]
	as_of, last_as_of = _dates(year)
	start, last_start = str(financial_year.bounds(year)[0]), str(financial_year.bounds(year - 1)[0])
	now, before = _employees(as_of, columns), _employees(last_as_of, columns)
	had_last = bool(before)
	lb = (lambda d: d) if had_last else (lambda d: None)
	of = {e.name: e.campus for e in now}
	of_before = {e.name: e.campus for e in before}
	academic = lambda rows: _count_by([e for e in rows if e.designation in ACADEMIC])  # noqa: E731
	admin = lambda rows: _count_by([e for e in rows if e.designation not in ACADEMIC])  # noqa: E731
	joined = _count_by([e for e in now if str(e.date_of_joining) >= start])
	joined_before = _count_by([e for e in before if str(e.date_of_joining) >= last_start])
	left = _count_by([e for e in _employees(start, columns) if e.name not in of])
	measures = [
		_measure(_("Staff"), "count", _count_by(now), lb(_count_by(before)), columns, note=_("In post on the date")),
		_measure(_("Academic staff"), "count", academic(now), lb(academic(before)), columns),
		_measure(_("Administrative and support staff"), "count", admin(now), lb(admin(before)), columns),
		_measure(_("Joined this year"), "count", joined, lb(joined_before), columns),
		_measure(_("Left this year"), "count", left, None, columns),
		_measure(_("Leave days taken"), "number", _leave(of, start, as_of), lb(_leave(of_before, last_start, last_as_of)), columns),
		_measure(_("Sick leave days"), "number", _leave(of, start, as_of, "Sick Leave"), lb(_leave(of_before, last_start, last_as_of, "Sick Leave")), columns),
		_measure(_("Absences not excused"), "count", _absences(of, start, as_of), lb(_absences(of_before, last_start, last_as_of)), columns, note=_("From check-in")),
		_measure(
			_("Staff cost"),
			"money",
			_cost(columns, start, as_of),
			# payroll began in EduCore later than that: no figure, rather than nothing paid
			_cost(columns, last_start, last_as_of) if frappe.db.exists("Payroll Run", {"status": "Approved", "period": ("<=", last_as_of)}) else None,
			columns,
			note=_("Approved payroll: pay, and the employer's pension and Social Security"),
		)
		if _roles() & set(STAFF_COST)
		else None,
	]
	positions: dict = {}
	for e in now:
		row = positions.setdefault(e.designation or _("Not set"), {c: 0 for c in columns})
		row[e.campus] += 1
	rows = [{"position": p, **v, "total": sum(v.values())} for p, v in sorted(positions.items(), key=lambda kv: -sum(kv[1].values()))]
	tables = [
		{
			"title": _("By position"),
			"columns": [{"key": "position", "label": _("Position")}, *({"key": c, "label": c, "kind": "count"} for c in columns), {"key": "total", "label": _("Total"), "kind": "count"}],
			"rows": rows,
		}
	]
	return _page("staff", year, years, columns, as_of, last_as_of, measures, tables, labels)

