"""The university calendar: one per university, kept by the Registrar, read by everyone.

It brings together what other records already hold, so a date is kept in one place only:
- the academic year and its semesters (Education's Academic Year and Academic Term, set here by the Registrar),
- registration (Registration Period: opens, closes, late registration, course changes),
- examinations (Examination Session; students see a session once it is published),
- committee meetings (staff only),
- and the Registrar's own dates (Calendar Event): holidays, orientation, graduation, recess. A date marked
  "no classes" stops class attendance that day (educore.academics.attendance).
"""

import frappe
from frappe import _
from frappe.utils import add_days, getdate

KEEP_ROLES = ("Registrar",)
HOLIDAY, TEACHING, REGISTRATION, EXAMINATIONS, GRADUATION, MEETING, OTHER = (
	"Holiday", "Teaching", "Registration", "Examinations", "Graduation", "Meeting", "Other",
)
CATEGORIES = (HOLIDAY, TEACHING, REGISTRATION, EXAMINATIONS, GRADUATION, MEETING, OTHER)


def can_keep() -> bool:
	return bool(set(frappe.get_roles()) & set(KEEP_ROLES))


def is_staff() -> bool:
	return bool(set(frappe.get_roles()) & {"University Staff"})


def validate_event(doc):
	doc.title = (doc.title or "").strip()
	if doc.ends_on and getdate(doc.ends_on) < getdate(doc.starts_on):
		frappe.throw(_("The end date is before the start date"))
	if doc.category not in CATEGORIES:
		frappe.throw(_("Choose the category from the list"))
	if doc.category == HOLIDAY and not doc.cancelled:
		doc.no_classes = 1


def applies(e, campus: str | None = None, mode: str | None = None) -> bool:
	"""A calendar date for everyone, or for this campus and mode of study (blank on the date: everyone)"""
	return (not e.get("campus") or e.campus == campus) and (not e.get("mode_of_study") or e.mode_of_study == mode)


def no_classes_on(day, campus: str | None = None, mode: str | None = None) -> str | None:
	"""The calendar date on which no classes are held on this day, if any, for the campus and mode of study"""
	day = getdate(day)
	for e in frappe.get_all(
		"Calendar Event",
		filters={"no_classes": 1, "cancelled": 0, "starts_on": ("<=", day)},
		fields=["title", "starts_on", "ends_on", "campus", "mode_of_study"],
	):
		if getdate(e.ends_on or e.starts_on) >= day and applies(e, campus, mode):
			return e.title
	return None


def import_holidays(year: int, country: str, subdivision: str | None = None) -> int:
	"""The country's public holidays for a calendar year onto the calendar (no classes), each once: the holiday
	library ERPNext uses for its holiday lists"""
	try:
		from holidays import country_holidays
	except ImportError:
		frappe.throw(_("The holiday list for countries is not installed on this site"))
	try:
		found = country_holidays(country, subdiv=subdivision or None, years=int(year))
	except NotImplementedError:
		frappe.throw(_("No public holidays are known for {0}").format(country))
	added = 0
	for day, title in sorted(found.items()):
		if frappe.db.exists("Calendar Event", {"category": HOLIDAY, "starts_on": day, "cancelled": 0}):
			continue
		frappe.get_doc(
			{"doctype": "Calendar Event", "title": title, "category": HOLIDAY, "starts_on": day, "no_classes": 1, "for_students": 1}
		).insert(ignore_permissions=True)
		added += 1
	return added


def years() -> list[dict]:
	return [
		{"name": y.name, "starts_on": str(y.year_start_date), "ends_on": str(y.year_end_date)}
		for y in frappe.get_all("Academic Year", fields=["name", "year_start_date", "year_end_date"], order_by="year_start_date asc")
	]


def terms(year: str) -> list[dict]:
	return [
		{"name": t.name, "term_name": t.term_name, "starts_on": str(t.term_start_date), "ends_on": str(t.term_end_date)}
		for t in frappe.get_all(
			"Academic Term",
			filters={"academic_year": year},
			fields=["name", "term_name", "term_start_date", "term_end_date"],
			order_by="term_start_date asc",
		)
	]


def save_year(year: str, starts_on: str, ends_on: str, semesters: list[dict]) -> str:
	"""The academic year and its semesters (new, or their dates changed)"""
	year = str(year or "").strip()
	if not year:
		frappe.throw(_("Name the academic year, e.g. 2027"))
	start, end = getdate(starts_on), getdate(ends_on)
	if not start or not end or end <= start:
		frappe.throw(_("The year ends after it starts"))
	if not semesters:
		frappe.throw(_("Give the semesters' dates"))
	previous = None
	for s in semesters:
		name = (s.get("term_name") or "").strip()
		s_start, s_end = getdate(s.get("starts_on")), getdate(s.get("ends_on"))
		if not name or not s_start or not s_end or s_end < s_start:
			frappe.throw(_("Give each semester's name, start and end"))
		if s_start < start or s_end > end:
			frappe.throw(_("{0} falls outside the academic year").format(name))
		if previous and s_start <= previous:
			frappe.throw(_("{0} starts before the semester before it ends").format(name))
		previous = s_end
	if frappe.db.exists("Academic Year", year):
		doc = frappe.get_doc("Academic Year", year)
		doc.year_start_date, doc.year_end_date = start, end
		doc.save(ignore_permissions=True)
	else:
		frappe.get_doc({"doctype": "Academic Year", "academic_year_name": year, "year_start_date": start, "year_end_date": end}).insert(
			ignore_permissions=True
		)
	for s in semesters:
		name = s["term_name"].strip()
		existing = frappe.db.get_value("Academic Term", {"academic_year": year, "term_name": name})
		doc = frappe.get_doc("Academic Term", existing) if existing else frappe.new_doc("Academic Term")
		doc.update({"academic_year": year, "term_name": name, "term_start_date": s["starts_on"], "term_end_date": s["ends_on"]})
		doc.save(ignore_permissions=True)
	return year


def _row(title, category, starts_on, ends_on=None, source=None, name=None, **extra) -> dict:
	return {
		"title": title,
		"category": category,
		"starts_on": str(getdate(starts_on)),
		"ends_on": str(getdate(ends_on)) if ends_on and getdate(ends_on) != getdate(starts_on) else None,
		"source": source,
		"name": name,
		**extra,
	}


def dates(year: str) -> list[dict]:
	"""Everything on the calendar in the academic year (and the months around it the year's own dates reach),
	for the signed-in person: students see what is marked for them"""
	y = frappe.db.get_value("Academic Year", year, ["year_start_date", "year_end_date"], as_dict=True)
	if not y:
		return []
	staff = is_staff()
	# the calendar year the academic year sits in: a holiday in December belongs to it too
	start, end = getdate(f"{getdate(y.year_start_date).year}-01-01"), getdate(f"{getdate(y.year_end_date).year}-12-31")
	rows = []
	for t in terms(year):
		rows.append(_row(t["term_name"], TEACHING, t["starts_on"], t["ends_on"], "term", t["name"]))
	period = frappe.db.get_value("Registration Period", {"academic_year": year}, ["name", "opens_on", "closes_on", "late_until", "changes_until"], as_dict=True)
	if period and period.opens_on:
		rows.append(_row(_("Registration"), REGISTRATION, period.opens_on, period.closes_on, "registration", period.name))
		if period.late_until and period.closes_on and getdate(period.late_until) > getdate(period.closes_on):
			rows.append(_row(_("Late registration"), REGISTRATION, add_days(period.closes_on, 1), period.late_until, "registration", period.name))
		if period.changes_until:
			rows.append(_row(_("Last day for course changes"), REGISTRATION, period.changes_until, None, "registration", period.name))
	for s in frappe.get_all(
		"Examination Session",
		filters={"academic_year": year, **({} if staff else {"status": "Published"})},
		fields=["name", "session_name", "starts_on", "ends_on", "status"],
	):
		if s.starts_on:
			rows.append(_row(s.session_name, EXAMINATIONS, s.starts_on, s.ends_on, "examinations", s.name, draft=s.status != "Published"))
	for e in frappe.get_all(
		"Calendar Event",
		filters={"starts_on": ("between", [start, end]), "cancelled": 0, **({} if staff else {"for_students": 1})},
		fields=["name", "title", "category", "starts_on", "ends_on", "no_classes", "for_students", "notes", "campus", "mode_of_study"],
	):
		rows.append(
			_row(
				e.title, e.category, e.starts_on, e.ends_on, "event", e.name, no_classes=bool(e.no_classes), for_students=bool(e.for_students), notes=e.notes,
				campus=e.campus, mode_of_study=e.mode_of_study,
			)
		)
	if staff:
		for m in frappe.get_all(
			"Committee Meeting",
			filters={"meeting_date": ("between", [start, end]), "status": ("!=", "Cancelled")},
			fields=["name", "committee", "meeting_date", "venue"],
		):
			rows.append(_row(_("{0} meeting").format(m.committee), MEETING, m.meeting_date, None, "meeting", m.name, committee=m.committee, notes=m.venue))
	rows.sort(key=lambda r: (r["starts_on"], r["ends_on"] or r["starts_on"], r["title"]))
	return rows
