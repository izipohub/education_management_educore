"""OneRoster 1.1 CSV: EduCore's rosters out to any learning platform, and marks back in.

Out (a bulk export, one academic year): orgs.csv (the university and its campuses), academicSessions.csv (the year
and its terms), courses.csv, classes.csv (the classes, Student Groups by course), users.csv (students and the
lecturers who teach the classes), enrollments.csv, and the gradebook files for published results only:
categories.csv, lineItems.csv (each class's final mark) and results.csv. Provisional marks never leave EduCore.
Identifiers are EduCore's own and match what Moodle is given (educore.learning.moodle): a student is their student
number, a lecturer their staff number (or the Instructor where there is no staff record), a class its name.

In: a learning platform's results.csv (with its lineItems.csv for titles and maximum scores) becomes External
Results from a connected system, as evidence for the lecturer to bring into the gradebook, check and save
(educore.learning.events.scores_for); a later file updates the marks already taken.
"""

import csv
import io
import zipfile

import frappe
from frappe import _
from frappe.utils import now_datetime


VERSION = "1.1"
UNIVERSITY = "university"
COLUMNS = {
	"orgs": ["sourcedId", "status", "dateLastModified", "name", "type", "identifier", "parentSourcedId"],
	"academicSessions": ["sourcedId", "status", "dateLastModified", "title", "type", "startDate", "endDate", "parentSourcedId", "schoolYear"],
	"courses": ["sourcedId", "status", "dateLastModified", "schoolYearSourcedId", "title", "courseCode", "grades", "orgSourcedId", "subjects", "subjectCodes"],
	"classes": [
		"sourcedId", "status", "dateLastModified", "title", "grades", "courseSourcedId", "classCode", "classType", "location", "schoolSourcedId",
		"termSourcedIds", "subjects", "subjectCodes", "periods",
	],
	"users": [
		"sourcedId", "status", "dateLastModified", "enabledUser", "orgSourcedIds", "role", "username", "userIds", "givenName", "familyName",
		"middleName", "identifier", "email", "sms", "phone", "agentSourcedIds", "grades", "password",
	],
	"enrollments": ["sourcedId", "status", "dateLastModified", "classSourcedId", "schoolSourcedId", "userSourcedId", "role", "primary", "beginDate", "endDate"],
	"categories": ["sourcedId", "status", "dateLastModified", "title"],
	"lineItems": [
		"sourcedId", "status", "dateLastModified", "title", "description", "assignDate", "dueDate", "classSourcedId", "categorySourcedId",
		"gradingPeriodSourcedId", "resultValueMin", "resultValueMax",
	],
	"results": ["sourcedId", "status", "dateLastModified", "lineItemSourcedId", "studentSourcedId", "scoreStatus", "score", "scoreDate", "comment"],
}
FINAL = "final-mark"


def _d(value) -> str:
	return str(value)[:10] if value else ""


def _university() -> str:
	from educore_theme.branding import get_branding

	return get_branding().get("institution_name") or frappe.db.get_single_value("Global Defaults", "default_company") or "University"


def roster(academic_year: str) -> dict[str, list[dict]]:
	"""The year's roster and published results, as OneRoster rows"""
	if not frappe.db.exists("Academic Year", academic_year):
		frappe.throw(_("No academic year {0}").format(academic_year))
	out: dict[str, list[dict]] = {k: [] for k in COLUMNS}
	campuses = frappe.get_all("Campus", filters={"disabled": 0}, fields=["name", "campus_code"])
	out["orgs"].append({"sourcedId": UNIVERSITY, "name": _university(), "type": "district", "identifier": UNIVERSITY})
	for c in campuses:
		out["orgs"].append({"sourcedId": c.name, "name": c.name, "type": "school", "identifier": c.campus_code or c.name, "parentSourcedId": UNIVERSITY})
	campus_ids = {c.name for c in campuses}

	y = frappe.db.get_value("Academic Year", academic_year, ["name", "year_start_date", "year_end_date"], as_dict=True)
	year_label = _d(y.year_end_date)[:4]
	out["academicSessions"].append(
		{"sourcedId": y.name, "title": y.name, "type": "schoolYear", "startDate": _d(y.year_start_date), "endDate": _d(y.year_end_date), "schoolYear": year_label}
	)
	for t in frappe.get_all("Academic Term", filters={"academic_year": academic_year}, fields=["name", "term_name", "term_start_date", "term_end_date"]):
		out["academicSessions"].append(
			{
				"sourcedId": t.name, "title": t.term_name or t.name, "type": "term", "startDate": _d(t.term_start_date), "endDate": _d(t.term_end_date),
				"parentSourcedId": y.name, "schoolYear": year_label,
			}
		)

	groups = frappe.get_all(
		"Student Group",
		filters={"group_based_on": "Course", "disabled": 0, "academic_year": academic_year},
		fields=["name", "student_group_name", "course", "campus", "academic_term"],
		order_by="name asc",
	)
	school = lambda g: g.campus if g.campus in campus_ids else UNIVERSITY  # noqa: E731
	courses = sorted({g.course for g in groups if g.course})
	names = dict(frappe.get_all("Course", filters={"name": ("in", courses or [""])}, fields=["name", "course_name"], as_list=True))
	for c in courses:
		out["courses"].append({"sourcedId": c, "schoolYearSourcedId": y.name, "title": names.get(c) or c, "courseCode": c, "orgSourcedId": UNIVERSITY})
	for g in groups:
		if not g.course:
			continue
		out["classes"].append(
			{
				"sourcedId": g.name, "title": g.student_group_name or g.name, "courseSourcedId": g.course, "classCode": g.name, "classType": "scheduled",
				"schoolSourcedId": school(g), "termSourcedIds": g.academic_term or y.name,
			}
		)

	group_names = [g.name for g in groups if g.course]
	by_group = {g.name: g for g in groups}
	members = frappe.get_all(
		"Student Group Student", filters={"parent": ("in", group_names or [""]), "active": 1}, fields=["parent", "student"], order_by="parent asc, idx asc"
	)
	teachers = frappe.get_all("Student Group Instructor", filters={"parent": ("in", group_names or [""])}, fields=["parent", "instructor"])
	students = sorted({m.student for m in members})
	for s in frappe.get_all(
		"Student", filters={"name": ("in", students or [""])}, fields=["name", "first_name", "middle_name", "last_name", "student_email_id", "user", "enabled"]
	):
		out["users"].append(
			{
				"sourcedId": s.name, "enabledUser": "true" if s.enabled else "false", "orgSourcedIds": UNIVERSITY, "role": "student",
				"username": s.user or s.student_email_id or s.name, "givenName": s.first_name or "", "familyName": s.last_name or "",
				"middleName": s.middle_name or "", "identifier": s.name, "email": s.student_email_id or "",
			}
		)
	staff = {}
	for i in sorted({t.instructor for t in teachers}):
		person = _lecturer(i)
		if person:
			staff[i] = person
			out["users"].append(person)
	for m in members:
		out["enrollments"].append(
			{
				"sourcedId": f"{m.parent}:{m.student}", "classSourcedId": m.parent, "schoolSourcedId": school(by_group[m.parent]),
				"userSourcedId": m.student, "role": "student", "primary": "false",
			}
		)
	for t in teachers:
		if t.instructor in staff:
			out["enrollments"].append(
				{
					"sourcedId": f"{t.parent}:{staff[t.instructor]['sourcedId']}", "classSourcedId": t.parent, "schoolSourcedId": school(by_group[t.parent]),
					"userSourcedId": staff[t.instructor]["sourcedId"], "role": "teacher", "primary": "true",
				}
			)
	_results(out, group_names, set(students))
	return out


def _lecturer(instructor: str) -> dict | None:
	employee, user = frappe.db.get_value("Instructor", instructor, ["employee", "educore_user"]) or (None, None)
	if employee:
		e = frappe.db.get_value("Employee", employee, ["first_name", "middle_name", "last_name", "user_id", "company_email", "status"], as_dict=True)
		if e:
			email = e.company_email or e.user_id or ""
			return {
				"sourcedId": employee, "enabledUser": "true" if e.status == "Active" else "false", "orgSourcedIds": UNIVERSITY, "role": "teacher",
				"username": e.user_id or email or employee, "givenName": e.first_name or "", "familyName": e.last_name or "",
				"middleName": e.middle_name or "", "identifier": employee, "email": email,
			}
	if user:
		u = frappe.db.get_value("User", user, ["first_name", "last_name", "email", "enabled"], as_dict=True)
		if u:
			return {
				"sourcedId": instructor, "enabledUser": "true" if u.enabled else "false", "orgSourcedIds": UNIVERSITY, "role": "teacher",
				"username": user, "givenName": u.first_name or "", "familyName": u.last_name or "", "identifier": instructor, "email": u.email or user,
			}
	return None


def _results(out: dict, groups: list[str], students: set[str]):
	"""Each class's published final marks: one line item per class, a result per student"""
	sheets = frappe.get_all(
		"Mark Sheet", filters={"student_group": ("in", groups or [""]), "status": "Published"}, fields=["name", "student_group", "published_on"]
	)
	if not sheets:
		return
	out["categories"].append({"sourcedId": FINAL, "title": _("Final mark")})
	entries = frappe.get_all(
		"Mark Sheet Entry",
		filters={"parent": ("in", [s.name for s in sheets])},
		fields=["parent", "student", "final_mark", "result", "withdrawn"],
	)
	by_sheet = {s.name: s for s in sheets}
	for s in sheets:
		out["lineItems"].append(
			{
				"sourcedId": f"{s.student_group}:{FINAL}", "title": _("Final mark"), "assignDate": _d(s.published_on), "dueDate": _d(s.published_on),
				"classSourcedId": s.student_group, "categorySourcedId": FINAL, "resultValueMin": "0", "resultValueMax": "100",
			}
		)
	for e in entries:
		if e.withdrawn or e.final_mark is None or e.student not in students:
			continue
		s = by_sheet[e.parent]
		out["results"].append(
			{
				"sourcedId": f"{s.student_group}:{FINAL}:{e.student}", "lineItemSourcedId": f"{s.student_group}:{FINAL}", "studentSourcedId": e.student,
				"scoreStatus": "fully graded", "score": str(e.final_mark), "scoreDate": _d(s.published_on), "comment": e.result or "",
			}
		)


def zip_of(data: dict[str, list[dict]]) -> bytes:
	"""The OneRoster 1.1 bulk CSV files and their manifest, zipped"""
	buf = io.BytesIO()
	with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
		manifest = [["propertyName", "value"], ["manifest.version", "1.0"], ["oneroster.version", VERSION]]
		files = {
			"orgs": "orgs", "academicSessions": "academicSessions", "courses": "courses", "classes": "classes", "users": "users",
			"enrollments": "enrollments", "categories": "categories", "lineItems": "lineItems", "results": "results",
		}
		manifest += [[f"file.{name}", "bulk"] for name in files]
		manifest += [[f"file.{name}", "absent"] for name in ("demographics", "resources", "classResources", "courseResources")]
		manifest += [["source.systemName", "EduCore"], ["source.systemCode", "educore"]]
		z.writestr("manifest.csv", _csv(manifest))
		for key in files:
			rows = [COLUMNS[key]] + [[_safe(r.get(c, "")) for c in COLUMNS[key]] for r in data[key]]
			z.writestr(f"{key}.csv", _csv(rows))
	return buf.getvalue()


def _safe(value) -> str:
	from educore.api.v1.export import safe_text

	return str(safe_text("" if value is None else str(value)))


def _csv(rows: list[list]) -> str:
	out = io.StringIO()
	csv.writer(out, lineterminator="\r\n").writerows(rows)
	return out.getvalue()


# --- in -----------------------------------------------------------------------------------------------

MAX_ZIP = 20 * 1024 * 1024


def _read(z: zipfile.ZipFile, name: str) -> list[dict]:
	found = next((n for n in z.namelist() if n.rsplit("/", 1)[-1].lower() == f"{name.lower()}.csv"), None)
	if not found:
		return []
	info = z.getinfo(found)
	if info.file_size > MAX_ZIP:
		frappe.throw(_("{0} is too large").format(found))
	text = z.read(found).decode("utf-8-sig", errors="replace")
	return list(csv.DictReader(io.StringIO(text)))


def take_results(endpoint: str, content: bytes) -> dict:
	"""A learning platform's OneRoster results kept as External Results from that connected system"""
	if not frappe.db.exists("Integration Endpoint", endpoint):
		frappe.throw(_("No connected system {0}").format(endpoint))
	try:
		z = zipfile.ZipFile(io.BytesIO(content))
	except zipfile.BadZipFile:
		frappe.throw(_("Choose the OneRoster export: a .zip with results.csv"))
	results, items = _read(z, "results"), {r.get("sourcedId"): r for r in _read(z, "lineItems")}
	if not results:
		frappe.throw(_("The file has no results.csv"))
	classes = {}
	new = changed = skipped = 0
	for r in results:
		if (r.get("status") or "").lower() == "tobedeleted":
			skipped += 1
			continue
		item = items.get(r.get("lineItemSourcedId")) or {}
		group = item.get("classSourcedId")
		if group not in classes:
			classes[group] = frappe.db.get_value("Student Group", group, "course") if group else None
		course, student = classes[group], r.get("studentSourcedId")
		try:
			score = float(r.get("score"))
			maximum = float(item.get("resultValueMax") or 100)
		except (TypeError, ValueError):
			skipped += 1
			continue
		if not course or not student or not frappe.db.exists("Student", student) or maximum <= 0 or not 0 <= score <= maximum:
			skipped += 1
			continue
		event_id = f"oneroster:{endpoint}:{r.get('sourcedId') or r.get('lineItemSourcedId') + ':' + student}"[:140]
		existing = frappe.db.get_value("External Result", {"event_id": event_id}, ["name", "score", "maximum_score"], as_dict=True)
		if existing:
			if (float(existing.score), float(existing.maximum_score)) != (score, maximum):
				frappe.db.set_value("External Result", existing.name, {"score": score, "maximum_score": maximum, "received_on": now_datetime()})
				changed += 1
			continue
		frappe.get_doc(
			{
				"doctype": "External Result",
				"event_id": event_id,
				"endpoint": endpoint,
				"student": student,
				"course": course,
				"activity": str(r.get("lineItemSourcedId"))[:140],
				"activity_title": (item.get("title") or "")[:140] or None,
				"score": score,
				"maximum_score": maximum,
				"received_on": now_datetime(),
			}
		).insert(ignore_permissions=True)
		new += 1
	return {"new": new, "changed": changed, "skipped": skipped}
