"""People's names for the demo users (fictional), so a demonstration reads like a real university: the top bar, lists
and letters show "Selma Shipanga", with the position under the name, not "Bursar (demo)".

The login stays what it is (`bursar`, `lecturer.comp.whk`): it says what the user should see. rename() gives the users
of an existing demo site these names, and the copies of them on staff and teaching records.
"""

import frappe

DOMAIN = "educore.localhost"

#: login (before the @): (first name, last name)
NAMES = {
	# university-wide
	"vice-chancellor": ("Hilma", "Nashandi"),
	"pro-vice-chancellor": ("Gerhard", "Tjiueza"),
	"registrar": ("Loide", "Shaanika"),
	"bursar": ("Selma", "Shipanga"),
	"finance-officer": ("Jacobus", "van Wyk"),
	"internal-auditor": ("Ruth", "Gaingob"),
	"quality-assurance-officer": ("Matheus", "Ekandjo"),
	"hr-manager": ("Ottilie", "Kambonde"),
	"payroll-officer": ("Erastus", "Mutumbulua"),
	"procurement-manager": ("Penda", "Ithindi"),
	"procurement-officer": ("Charmaine", "Diergaardt"),
	"ict-administrator": ("Kaarina", "Uushona"),
	# Windhoek
	"campus-director.whk": ("Bernadette", "Kruger"),
	"registry-officer.whk": ("Ester", "Nekongo"),
	"admissions-officer.whk": ("Sackey", "Kavari"),
	"examinations-officer.whk": ("Aune", "Amupolo"),
	"timetable-officer.whk": ("Wilhelm", "Hoveka"),
	"student-fees-officer.whk": ("Rachel", "Kauaria"),
	"cashier.whk": ("Victoria", "Tjipura"),
	"financial-aid-officer.whk": ("Jonas", "Ndeitwa"),
	"student-affairs-officer.whk": ("Monika", "Gurirab"),
	"accommodation-officer.whk": ("Paulus", "Kalenga"),
	"hr-officer.whk": ("Clara", "Muundjua"),
	"stores-officer.whk": ("Abraham", "Coetzee"),
	"facilities-manager.whk": ("Immanuel", "Kapuire"),
	# Oshakati
	"campus-director.osh": ("Teopolina", "Nekwaya"),
	"registry-officer.osh": ("Ndahafa", "Kaukungua"),
	"admissions-officer.osh": ("Lahja", "Nambahu"),
	"examinations-officer.osh": ("Kristofina", "Ndjaba"),
	"timetable-officer.osh": ("Petrus", "Angula"),
	"student-fees-officer.osh": ("Ndilimeke", "Hamutenya"),
	"cashier.osh": ("Saima", "Nghipondoka"),
	"financial-aid-officer.osh": ("Vilho", "Shivute"),
	"student-affairs-officer.osh": ("Rauha", "Nghidinwa"),
	"accommodation-officer.osh": ("Andreas", "Haindongo"),
	"hr-officer.osh": ("Josephine", "Ankama"),
	"stores-officer.osh": ("Timoteus", "Uugwanga"),
	"facilities-manager.osh": ("Fillipus", "Nakwafila"),
	# Keetmanshoop
	"campus-director.kmp": ("Magdalena", "Witbooi"),
	"registry-officer.kmp": ("Gert", "Esterhuizen"),
	"admissions-officer.kmp": ("Dorothea", "Hendricks"),
	"examinations-officer.kmp": ("Sylvia", "Gertze"),
	"timetable-officer.kmp": ("Johannes", "Rooi"),
	"student-fees-officer.kmp": ("Chrisna", "Louw"),
	"cashier.kmp": ("Regina", "Jantjies"),
	"financial-aid-officer.kmp": ("Hendrik", "Visagie"),
	"student-affairs-officer.kmp": ("Bertha", "Cloete"),
	"accommodation-officer.kmp": ("Willem", "Pieters"),
	"hr-officer.kmp": ("Agnes", "Afrikaner"),
	"stores-officer.kmp": ("Daniel", "Boois"),
	"facilities-manager.kmp": ("Moses", "Klaasen"),
	# faculties and departments
	"dean.fst": ("Elizabeth", "Kandjeke"),
	"dean.fcm": ("Martin", "Shalumbu"),
	"dean.fed": ("Hileni", "Amakali"),
	"dean.fhs": ("Fransina", "Kahungu"),
	"faculty-officer.fst.whk": ("Nelao", "Hamunyela"),
	"faculty-officer.fst.osh": ("Twapewa", "Kalimbo"),
	"faculty-officer.fcm.whk": ("Laura", "Mostert"),
	"faculty-officer.fcm.osh": ("Sakaria", "Nuuyoma"),
	"faculty-officer.fcm.kmp": ("Ingrid", "Bock"),
	"faculty-officer.fed.whk": ("Uerikua", "Tjikuua"),
	"faculty-officer.fed.osh": ("Hambeleleni", "Ndakolo"),
	"faculty-officer.fhs.whk": ("Mercy", "Sikongo"),
	"head-of-department.comp": ("Samuel", "Haikali"),
	"head-of-department.math": ("Benjamin", "Mouton"),
	"head-of-department.accf": ("Esther", "Kamati"),
	"head-of-department.mgmt": ("Stefanus", "Kanguatjivi"),
	"head-of-department.edfn": ("Albertina", "Shivolo"),
	"head-of-department.nurs": ("Priscilla", "Mukwame"),
	"lecturer.comp.whk": ("Tuhafeni", "Nghaamwa"),
	"lecturer.comp.osh": ("Ndeshi", "Amutenya"),
	"lecturer.math.whk": ("Riaan", "Steenkamp"),
	"lecturer.accf.whk": ("Wendy", "Kaura"),
	"lecturer.accf.osh": ("Lineekela", "Kapolo"),
	"lecturer.accf.kmp": ("Jan", "Fredriksen"),
	"lecturer.mgmt.whk": ("Kandali", "Mwiya"),
	"lecturer.mgmt.kmp": ("Ronel", "Snyman"),
	"lecturer.edfn.whk": ("Hertha", "Kazombiaze"),
	"lecturer.edfn.osh": ("Efraim", "Mbandeka"),
	"lecturer.nurs.whk": ("Anneli", "Haingura"),
	# two positions or two campuses
	"hod-lecturer.comp": ("Petronella", "Masule"),
	"lecturer.accf.whk-osh": ("Theophilus", "Erastus"),
	"registry-officer.whk-osh": ("Anastasia", "Lungameni"),
	# one per position, no limits
	"campus-director": ("Frederick", "Mubita"),
	"dean": ("Kenneth", "Simataa"),
	"head-of-department": ("Rosa", "Goagoses"),
	"registry-officer": ("Linda", "Simasiku"),
	"admissions-officer": ("Beata", "Kandume"),
	"faculty-officer": ("Gabriel", "Mukete"),
	"examinations-officer": ("Ottilie", "Shindume"),
	"timetable-officer": ("Erich", "Kahuure"),
	"lecturer": ("Patience", "Lisho"),
	"student-affairs-officer": ("Junias", "Shimbode"),
	"accommodation-officer": ("Helena", "Muyunda"),
	"student-fees-officer": ("Christiaan", "Botha"),
	"cashier": ("Gloria", "Siyambango"),
	"financial-aid-officer": ("Simeon", "Iitula"),
	"hr-officer": ("Paulina", "Mweshipandeka"),
	"stores-officer": ("Ignatius", "Sibeya"),
	"facilities-manager": ("Michael", "Tjombe"),
	"student": ("Tuyeni", "Amadhila"),
	"applicant": ("Nelago", "Shinedima"),
	"guardian": ("Aina", "Shinedima"),
	"sponsor": ("Hans", "Garises"),
	"external-examiner": ("Johanna", "Pretorius"),
}


def name_for(login: str, first: str, last: str) -> tuple[str, str]:
	"""The person's name for this login (before or with the @), else the one given"""
	return NAMES.get(login.split("@")[0], (first, last))


def rename() -> int:
	"""Gives an existing demo site's users these names, with their staff and teaching records and the copies of
	their names on other records. Development sites only."""
	from educore.access.demo_users import _assert_development_site

	_assert_development_site()
	changed = 0
	previous = {}  # login: the name a person had before this run (a name may change more than once)
	for login, (first, last) in NAMES.items():
		user = f"{login}@{DOMAIN}"
		if not frappe.db.exists("User", user):
			continue
		doc = frappe.get_doc("User", user)
		if (doc.first_name, doc.last_name) != (first, last):
			previous[login] = doc.full_name
			doc.first_name, doc.last_name = first, last
			doc.flags.ignore_permissions = True
			doc.save()
			changed += 1
		full = f"{first} {last}"
		employees = frappe.get_all("Employee", filters={"user_id": user}, pluck="name")
		for employee in employees:
			frappe.db.set_value("Employee", employee, {"first_name": first, "middle_name": None, "last_name": last, "employee_name": full})
			_copies("employee", employee, "employee_name", full)
			for instructor in frappe.get_all("Instructor", filters={"employee": employee}, pluck="name"):
				frappe.db.set_value("Instructor", instructor, "instructor_name", full)
				_copies("instructor", instructor, "instructor_name", full)
	_replace_old_names(previous)
	frappe.db.commit()
	frappe.clear_cache()
	return changed


#: (doctype, field): a copy of a person's name; "text" fields hold it within a sentence
COPIES = (
	("Facility Booking", "booker_name", "exact"),
	("Facility Booking", "driver_name", "exact"),
	("Maintenance Request", "reporter_name", "exact"),
	("Examination Invigilator", "full_name", "exact"),
	("Leave Application", "leave_approver_name", "exact"),
	("Committee Member", "member_name", "exact"),
	("Purchase Request", "budget_holder_name", "exact"),
	("EduCore Notification", "subject", "text"),
	("EduCore Notification", "message", "text"),
)


def _old_names() -> dict[str, str]:
	"""login: the name the demo scripts gave before (the position, and the place or unit)"""
	from educore.access import test_users
	from educore.access.demo_users import all_positions, email_for

	old = {email_for(p).split("@")[0]: f"{p} (demo)" for p in all_positions()}
	kept, NAMES_ = dict(NAMES), NAMES
	NAMES_.clear()
	try:
		for spec in test_users.plan():
			old[spec["email"].split("@")[0]] = f"{spec['first_name']} {spec['last_name']}"
	finally:
		NAMES_.update(kept)
	return old


def _replace_old_names(previous: dict[str, str] | None = None):
	old = _old_names()
	pairs = [(login, before) for login, before in old.items() if login in NAMES]
	pairs += [(login, before) for login, before in (previous or {}).items() if before and before != old.get(login)]
	# longest first: "Lecturer ACCF Windhoek and Oshakati" before "Lecturer ACCF Windhoek"
	for login, before in sorted(pairs, key=lambda p: -len(p[1])):
		first, last = NAMES[login]
		full = f"{first} {last}"
		if before == full:
			continue
		for doctype, field, kind in COPIES:
			if not frappe.db.table_exists(doctype) or not frappe.db.has_column(doctype, field):
				continue
			if kind == "exact":
				frappe.db.sql(f"update `tab{doctype}` set `{field}` = %s where `{field}` = %s", (full, before))
			else:
				frappe.db.sql(f"update `tab{doctype}` set `{field}` = replace(`{field}`, %s, %s) where `{field}` like %s", (before, full, f"%{before}%"))
		user = f"{login}@{DOMAIN}"
		for contact in frappe.get_all("Contact", filters={"user": user}, pluck="name"):
			frappe.db.set_value("Contact", contact, {"first_name": first, "last_name": last, "full_name": full})
		# an Instructor is named after the person: renamed with everything that links to it
		if frappe.db.exists("Instructor", before) and not frappe.db.exists("Instructor", full):
			frappe.rename_doc("Instructor", before, full, force=True)
		if frappe.db.exists("Instructor", full):
			frappe.db.set_value("Instructor", full, "instructor_name", full)
			_copies("instructor", full, "instructor_name", full)
		# the generic applicant's own application
		for applicant in frappe.get_all("Student Applicant", filters={"educore_applicant_user": user}, pluck="name"):
			frappe.db.set_value("Student Applicant", applicant, {"first_name": first, "last_name": last, "title": full})


def _copies(link_field: str, value: str, name_field: str, full: str):
	"""Where a record keeps a copy of the name beside its link (employee_name beside employee, ...)"""
	for table in frappe.db.sql(
		"""select c1.table_name from information_schema.columns c1
		join information_schema.columns c2 on c2.table_schema = c1.table_schema and c2.table_name = c1.table_name
		where c1.table_schema = database() and c1.column_name = %s and c2.column_name = %s""",
		(link_field, name_field),
		pluck=True,
	):
		frappe.db.sql(f"update `{table}` set `{name_field}` = %s where `{link_field}` = %s", (full, value))
