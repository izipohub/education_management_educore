"""Demo calendar, committees and policies (development only): Namibia's public holidays and the university's own
dates for 2026 and 2027; Council, Senate, the appeals committee, a faculty board and the examination board with
members, meetings and resolutions; and a policy register with one policy overdue for review and one due soon.

    bench --site educore.localhost execute educore.setup.demo_institution.create

Run after the demo users (educore.access.demo_users, educore.access.test_users); adds what is missing.
"""

import frappe
from frappe.utils.pdf import get_pdf

from educore.institution import committees

D = "@educore.localhost"
FST = "Faculty of Science and Technology"

#: Namibia's public holidays (Public Holidays Act: a holiday on a Sunday is kept on the Monday)
HOLIDAYS = (
	("2026-01-01", "New Year's Day"), ("2026-03-21", "Independence Day"), ("2026-04-03", "Good Friday"),
	("2026-04-06", "Easter Monday"), ("2026-05-01", "Workers' Day"), ("2026-05-04", "Cassinga Day"),
	("2026-05-14", "Ascension Day"), ("2026-05-25", "Africa Day"), ("2026-05-28", "Genocide Remembrance Day"),
	("2026-08-26", "Heroes' Day"), ("2026-12-10", "Human Rights Day"), ("2026-12-25", "Christmas Day"),
	("2026-12-26", "Family Day"),
	("2027-01-01", "New Year's Day"), ("2027-03-22", "Independence Day (observed)"), ("2027-03-26", "Good Friday"),
	("2027-03-29", "Easter Monday"), ("2027-05-01", "Workers' Day"), ("2027-05-04", "Cassinga Day"),
	("2027-05-06", "Ascension Day"), ("2027-05-25", "Africa Day"), ("2027-05-28", "Genocide Remembrance Day"),
	("2027-08-26", "Heroes' Day"), ("2027-12-10", "Human Rights Day"), ("2027-12-25", "Christmas Day"),
	("2027-12-27", "Family Day (observed)"),
)
#: (title, category, starts, ends, for students, notes)
DATES = (
	("Graduation ceremony", "Graduation", "2026-04-24", None, 1, "Windhoek Campus, main hall"),
	("Orientation week for first-year students", "Other", "2027-01-25", "2027-01-29", 1, None),
	("Staff development day", "Other", "2027-02-01", None, 0, "No student services in the morning"),
	("Graduation ceremony", "Graduation", "2027-04-23", None, 1, "Windhoek Campus, main hall"),
	("University closes for the year", "Other", "2026-12-18", "2027-01-08", 1, "Offices closed; online services open"),
)


def _member(name, role, user=None, since="2025-01-01", until="2028-12-31"):
	return {"member_name": name, "user": user, "role": role, "from_date": since, "until": until}


def _user(login: str) -> str | None:
	email = login + D
	return email if frappe.db.exists("User", email) else None


def _name(login: str, fallback: str) -> str:
	user = _user(login)
	return (frappe.db.get_value("User", user, "full_name") if user else None) or fallback


COMMITTEES = (
	("Council", "Council", None, lambda: [
		_member("Ms T. Shilongo", "Chair"),
		_member(_name("vice-chancellor", "Vice-Chancellor"), "Ex officio member", _user("vice-chancellor")),
		_member(_name("registrar", "Registrar"), "Secretary", _user("registrar")),
		_member("Mr J. van Wyk", "External member"),
		_member("SRC President", "Student representative", since="2026-01-01", until="2026-12-31"),
	]),
	("Senate", "Senate", None, lambda: [
		_member(_name("vice-chancellor", "Vice-Chancellor"), "Chair", _user("vice-chancellor")),
		_member(_name("pro-vice-chancellor", "Pro-Vice-Chancellor"), "Deputy chair", _user("pro-vice-chancellor")),
		_member(_name("registrar", "Registrar"), "Secretary", _user("registrar")),
		*[_member(_name(f"dean.{c}", f"Dean {c.upper()}"), "Ex officio member", _user(f"dean.{c}")) for c in ("fst", "fcm", "fed", "fhs")],
		_member(_name("quality-assurance-officer", "Quality Assurance"), "Member", _user("quality-assurance-officer")),
	]),
	("Senate Disciplinary Appeals Committee", "Appeals", None, lambda: [
		_member(_name("pro-vice-chancellor", "Pro-Vice-Chancellor"), "Chair", _user("pro-vice-chancellor")),
		_member(_name("registrar", "Registrar"), "Secretary", _user("registrar")),
		_member(_name("dean.fcm", "Dean FCM"), "Member", _user("dean.fcm")),
		_member("SRC Secretary for Academic Affairs", "Student representative", since="2026-01-01", until="2026-12-31"),
	]),
	("Faculty Board of Science and Technology", "Faculty board", FST, lambda: [
		_member(_name("dean.fst", "Dean FST"), "Chair", _user("dean.fst")),
		_member(_name("faculty-officer.fst.whk", "Faculty Officer FST Windhoek"), "Secretary", _user("faculty-officer.fst.whk")),
		_member(_name("hod-lecturer.comp", "Head of Computing"), "Member", _user("hod-lecturer.comp")),
		_member(_name("lecturer.comp.whk", "Lecturer"), "Member", _user("lecturer.comp.whk")),
	]),
	("Examination Board", "Examination board", None, lambda: [
		_member(_name("pro-vice-chancellor", "Pro-Vice-Chancellor"), "Chair", _user("pro-vice-chancellor")),
		_member(_name("examinations-officer", "Examinations Officer"), "Secretary", _user("examinations-officer")),
		*[_member(_name(f"dean.{c}", f"Dean {c.upper()}"), "Member", _user(f"dean.{c}")) for c in ("fst", "fcm", "fed", "fhs")],
	]),
)

#: (committee, date, status, venue)
MEETINGS = (
	("Council", "2026-10-15", "Held", "Council Chamber, Windhoek"),
	("Senate", "2026-11-20", "Held", "Senate Room, Windhoek"),
	("Senate", "2027-03-04", "Scheduled", "Senate Room, Windhoek"),
	("Faculty Board of Science and Technology", "2027-02-10", "Scheduled", "FST Boardroom"),
	("Examination Board", "2026-12-03", "Held", "Senate Room, Windhoek"),
)
#: (committee, reference, date, title)
RESOLUTIONS = (
	("Council", "COU/2026/08", "2026-10-15", "Student Fee Policy for 2027 approved"),
	("Senate", "SEN/2026/11", "2026-11-20", "Assessment Policy version 3.0 approved"),
	("Examination Board", "EB/2026/05", "2026-12-03", "Semester 2 results of 2026 approved for publication"),
)
#: (code, title, category, office, committee, for students, next review, summary, [(version, approved, effective, resolution)])
POLICIES = (
	("ACA-001", "Assessment Policy", "Assessment and examinations", "Office of the Registrar (Examinations)", "Senate", 1, "2029-11-30",
	 "How students are assessed: continuous assessment, examinations, admission to examinations, supplementary and special examinations, and the publication of results.",
	 [("2.0", "2023-06-15", "2024-01-01", None), ("3.0", "2026-11-20", "2027-01-01", "SEN/2026/11")]),
	("STA-002", "Student Disciplinary Code", "Student affairs", "Student Affairs", "Senate", 1, "2027-01-31",
	 "Misconduct, how a case is reported, investigated and heard, the sanctions, and the right of appeal.",
	 [("1.0", "2024-02-01", "2024-03-01", None)]),
	("ADM-001", "Admission Policy", "Admissions", "Office of the Registrar (Admissions)", "Senate", 1, "2026-10-31",
	 "Entry requirements, admission pathways (including recognition of prior learning and credit transfer) and how applications are decided.",
	 [("2.1", "2022-09-10", "2023-01-01", None)]),
	("FIN-004", "Student Fee Policy", "Finance", "Finance", "Council", 1, "2027-09-30",
	 "Tuition and other fees, the registration deposit, instalments, sponsors, waivers and the financial clearance students need.",
	 [("2027", "2026-10-15", "2027-01-01", "COU/2026/08")]),
	("HR-003", "Staff Leave Policy", "Human resources", "Human Resources", "Council", 0, "2028-06-30",
	 "Annual, sick, maternity, study and compassionate leave for staff, and how leave is applied for and approved.",
	 [("1.2", "2025-05-20", "2025-07-01", None)]),
	("QA-001", "Quality Assurance Policy", "Quality assurance", "Quality Assurance", "Senate", 0, "2028-03-31",
	 "How programmes are designed, approved, reviewed and accredited, and how the university monitors teaching quality.",
	 [("1.0", "2024-08-01", "2024-09-01", None)]),
)


def _pdf(title: str, version: str, summary: str) -> bytes:
	html = f"<h1>{title}</h1><p><b>Version {version}</b> (demo)</p><p>{summary}</p><p>This is a demonstration document of the EduCore Demo University.</p>"
	return get_pdf(html)


def create() -> int:
	if not (frappe.local.site or "").endswith(".localhost"):
		frappe.throw("Demo data is only for a *.localhost development site")
	frappe.set_user("Administrator")
	# the staff holiday list is rebuilt once, below, not after every date
	frappe.flags.educore_defer_holidays = True
	for date, what in HOLIDAYS:
		if not frappe.db.exists("Calendar Event", {"title": what, "starts_on": date}):
			frappe.get_doc({"doctype": "Calendar Event", "title": what, "category": "Holiday", "starts_on": date, "for_students": 1}).insert(ignore_permissions=True)
	for title, category, starts, ends, students, notes in DATES:
		if not frappe.db.exists("Calendar Event", {"title": title, "starts_on": starts}):
			frappe.get_doc(
				{"doctype": "Calendar Event", "title": title, "category": category, "starts_on": starts, "ends_on": ends, "for_students": students, "notes": notes}
			).insert(ignore_permissions=True)
	frappe.flags.educore_defer_holidays = False
	from educore.staff import leave

	leave.sync_holidays()

	faculty = frappe.db.get_value("Department", {"educore_unit_type": "Faculty", "department_name": FST})
	for name, kind, fac, members in COMMITTEES:
		committees.ensure(name, kind)
		doc = frappe.get_doc("Committee", name)
		if not doc.members:
			doc.kind = kind
			doc.faculty = faculty if fac else None
			for m in members():
				doc.append("members", m)
			doc.save(ignore_permissions=True)
	for committee, date, status, venue in MEETINGS:
		if not frappe.db.exists("Committee Meeting", {"committee": committee, "meeting_date": date}):
			frappe.get_doc({"doctype": "Committee Meeting", "committee": committee, "meeting_date": date, "status": status, "venue": venue}).insert(
				ignore_permissions=True
			)
	for committee, reference, date, title in RESOLUTIONS:
		committees.resolution(committee, reference, date, title)

	made = 0
	for code, title, category, office, committee, students, review, summary, versions in POLICIES:
		if frappe.db.exists("Institutional Policy", {"code": code}):
			continue
		doc = frappe.get_doc(
			{
				"doctype": "Institutional Policy", "code": code, "title": title, "category": category, "owner_office": office,
				"approving_committee": committee, "for_students": students, "next_review": review, "summary": summary, "status": "Active",
			}
		)
		doc.insert(ignore_permissions=True)
		for version, approved, effective, reference in versions:
			file = frappe.get_doc(
				{
					"doctype": "File", "file_name": f"{doc.name}-{version}.pdf", "attached_to_doctype": "Institutional Policy",
					"attached_to_name": doc.name, "is_private": 1, "content": _pdf(title, version, summary),
				}
			).insert(ignore_permissions=True)
			doc.append(
				"versions",
				{
					"version": version, "approved_on": approved, "effective_from": effective, "document": file.file_url,
					"resolution": frappe.db.get_value("Committee Resolution", {"reference": reference}) if reference else None,
				},
			)
		doc.save(ignore_permissions=True)
		made += 1
	frappe.db.commit()
	return made
