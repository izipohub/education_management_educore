"""Demo staff records (development only): a staff record for every staff demo user, with their department,
position, campus and line manager, lecturers' qualifications, some leave and a bank change for the queues, and last week's check-ins.

    bench --site educore.localhost execute educore.setup.demo_staff.create

Run after the demo users (educore.access.demo_users, educore.access.test_users); adds what is missing.

Line managers: a lecturer reports to the Head of Department, a Head to the Dean, a faculty officer to the Dean, a
Dean or the Registrar's and quality offices to the Pro-Vice-Chancellor; a campus officer to the Campus Director;
the university-wide officers to the head of their office (Registrar, Bursar, HR Manager, Procurement Manager); the
heads of office and campus directors to the Vice-Chancellor, who reports to Council (HR decides their leave).
"""

import frappe
from frappe.utils import add_days, getdate
from frappe.utils.pdf import get_pdf

D = "@educore.localhost"
COMPANY = "EduCore Demo University"
OUTSIDE = ("Student", "Applicant", "Guardian", "Sponsor", "External Examiner")

#: position: department (an academic position's is its own unit)
DEPARTMENTS = {
	"Registrar": "Registry", "Registry Officer": "Registry", "Admissions Officer": "Registry",
	"Examinations Officer": "Examinations", "Timetable Officer": "Examinations",
	"Quality Assurance Officer": "Academic Affairs", "Student Affairs Officer": "Academic Affairs", "Accommodation Officer": "Academic Affairs",
	"Librarian": "Academic Affairs",
	"Bursar": "Finance", "Finance Officer": "Finance", "Student Fees Officer": "Finance", "Cashier": "Finance",
	"Financial Aid Officer": "Finance", "Internal Auditor": "Finance and Administration",
	"HR Manager": "Human Resources", "HR Officer": "Human Resources", "Payroll Officer": "Human Resources",
	"Procurement Manager": "Procurement", "Procurement Officer": "Procurement", "Stores Officer": "Procurement",
	"Facilities Manager": "Facilities", "ICT Administrator": "Information and Communication Technology",
	"Vice-Chancellor": "Academic Affairs", "Pro-Vice-Chancellor": "Academic Affairs", "Campus Director": "Academic Affairs",
}
#: university-wide position: the position it reports to (campus officers report to their campus's director)
REPORTS_TO = {
	"Pro-Vice-Chancellor": "vice-chancellor", "Campus Director": "vice-chancellor", "Bursar": "vice-chancellor",
	"HR Manager": "vice-chancellor", "ICT Administrator": "vice-chancellor", "Internal Auditor": "vice-chancellor",
	"Facilities Manager": "vice-chancellor", "Registrar": "pro-vice-chancellor", "Dean": "pro-vice-chancellor",
	"Quality Assurance Officer": "pro-vice-chancellor", "Procurement Manager": "bursar",
	"Registry Officer": "registrar", "Admissions Officer": "registrar", "Examinations Officer": "registrar",
	"Timetable Officer": "registrar", "Student Affairs Officer": "registrar", "Accommodation Officer": "registrar",
	"Librarian": "registrar",
	"Finance Officer": "bursar", "Student Fees Officer": "bursar", "Cashier": "bursar", "Financial Aid Officer": "bursar",
	"HR Officer": "hr-manager", "Payroll Officer": "hr-manager", "Procurement Officer": "procurement-manager",
	"Stores Officer": "procurement-manager", "Head of Department": "dean", "Faculty Officer": "dean", "Lecturer": "head-of-department",
}
#: position: basic salary a month (N$), for the demo payroll
SALARIES = {
	"Vice-Chancellor": 125_000, "Pro-Vice-Chancellor": 98_000, "Campus Director": 78_000, "Dean": 72_000, "Registrar": 68_000,
	"Bursar": 68_000, "HR Manager": 58_000, "Procurement Manager": 52_000, "Head of Department": 54_000, "Internal Auditor": 48_000,
	"ICT Administrator": 45_000, "Lecturer": 38_500, "Quality Assurance Officer": 36_000, "Facilities Manager": 34_000,
	"Examinations Officer": 30_000, "Faculty Officer": 27_500, "Finance Officer": 30_000, "Payroll Officer": 29_000,
	"HR Officer": 26_000, "Registry Officer": 24_000, "Admissions Officer": 24_000, "Timetable Officer": 24_000,
	"Student Affairs Officer": 24_000, "Accommodation Officer": 22_000, "Librarian": 26_000, "Student Fees Officer": 22_000,
	"Financial Aid Officer": 22_000, "Procurement Officer": 23_000, "Stores Officer": 18_000, "Cashier": 15_500,
}
BANKS = ("Bank Windhoek", "First National Bank Namibia", "Standard Bank Namibia", "Nedbank Namibia")
QUALIFICATIONS = {
	"Lecturer": [("Master of Science", "University of Namibia", "Post Graduate", 2016), ("Bachelor of Science", "Namibia University of Science and Technology", "Graduate", 2012)],
	"Head of Department": [("Doctor of Philosophy", "University of Cape Town", "Post Graduate", 2014), ("Master of Science", "University of Namibia", "Post Graduate", 2009)],
}


def _staff() -> list[tuple[str, list[str], str, str]]:
	"""(login, positions, first name, last name) of every enabled staff demo user"""
	rows = frappe.db.sql(
		"""select u.name, p.role_profile, u.first_name, u.last_name from tabUser u
		join `tabUser Role Profile` p on p.parent = u.name where u.enabled = 1 and u.name like %s order by u.name, p.idx""",
		f"%{D}",
	)
	# one row per position, gathered per login (portable: no group_concat)
	people: dict[str, list] = {}
	for name, profile, first, last in rows:
		people.setdefault(name, [[], first, last or ""])[0].append(profile)
	return [(name, profiles, first, last) for name, (profiles, first, last) in people.items() if not set(profiles) & set(OUTSIDE)]


def _department(name: str) -> str | None:
	return frappe.db.get_value("Department", {"department_name": name, "company": COMPANY})


def _unit(login: str, kind: str) -> str | None:
	"""The faculty or department a scoped academic login names (dean.fst, lecturer.comp.whk)"""
	units = frappe.get_all("User Permission", filters={"user": login, "allow": "Department"}, pluck="for_value")
	if not units:
		return None
	unit = units[0]
	if kind == "faculty":
		parent = frappe.db.get_value("Department", unit, ["educore_unit_type", "parent_department"])
		return unit if parent and parent[0] == "Faculty" else (parent[1] if parent else None)
	return unit


def _campus(login: str) -> str | None:
	campuses = frappe.get_all("User Permission", filters={"user": login, "allow": "Campus"}, pluck="for_value")
	return campuses[0] if campuses else None


def _position(positions: list[str]) -> str:
	# a head of department who also lectures is managed as a head
	for p in ("Head of Department", "Dean"):
		if p in positions:
			return p
	return positions[0]


def _manager_login(login: str, position: str) -> str | None:
	if position == "Vice-Chancellor":
		return None
	local, _at, _domain = login.partition("@")
	parts = local.split(".")
	campus_code = parts[-1] if len(parts) > 1 and parts[-1] in ("whk", "osh", "kmp") else None
	if position in ("Lecturer", "Head of Department", "Faculty Officer", "Dean"):
		if len(parts) == 1:
			return REPORTS_TO[position] + D
		unit = _unit(login, "unit")
		if position == "Lecturer":
			code = frappe.db.get_value("Department", unit, "educore_unit_code") if unit else None
			return f"head-of-department.{(code or parts[1]).lower()}{D}"
		if position == "Dean":
			return "pro-vice-chancellor" + D
		faculty = _unit(login, "faculty")
		code = frappe.db.get_value("Department", faculty, "educore_unit_code") if faculty else None
		return f"dean.{code.lower()}{D}" if code else "dean" + D
	if campus_code and position != "Campus Director":
		return f"campus-director.{campus_code}{D}"
	return REPORTS_TO.get(position, "vice-chancellor") + D


def _designation(position: str) -> str:
	if not frappe.db.exists("Designation", position):
		frappe.get_doc({"doctype": "Designation", "designation_name": position}).insert(ignore_permissions=True)
	return position


def create() -> int:
	if not (frappe.local.site or "").endswith(".localhost"):
		frappe.throw("Demo data is only for a *.localhost development site")
	frappe.set_user("Administrator")
	staff = _staff()
	made = {}
	for n, (login, positions, first, last) in enumerate(sorted(staff)):
		position = _position(positions)
		employee = frappe.db.get_value("Employee", {"user_id": login})
		if not employee and positions == ["Lecturer"]:
			# lecturers' records come from the teaching demo; one without is HR's to link (the Academic staff demo)
			continue
		campus = _campus(login)
		if position in ("Lecturer", "Head of Department"):
			department = _unit(login, "unit")
		elif position in ("Dean", "Faculty Officer"):
			department = _unit(login, "faculty")
		else:
			department = _department(DEPARTMENTS.get(position, "Academic Affairs"))
		doc = frappe.get_doc("Employee", employee) if employee else frappe.new_doc("Employee")
		if not employee:
			doc.update(
				{
					"first_name": first,
					"last_name": last,
					"company": COMPANY,
					"gender": "Female" if n % 2 == 0 else "Male",
					"date_of_birth": "1984-03-10",
					"date_of_joining": "2021-02-01",
					"status": "Active",
					"user_id": login,
					"employment_type": "Full-time",
				}
			)
		doc.designation = doc.designation or _designation(position)
		doc.department = doc.department or department
		if campus and not doc.branch:
			doc.branch = frappe.db.get_value("Campus", campus, "branch")
		if not doc.education and position in QUALIFICATIONS:
			for qualification, school, level, year in QUALIFICATIONS[position]:
				doc.append("education", {"qualification": qualification, "school_univ": school, "level": level, "year_of_passing": year})
		doc.flags.ignore_permissions = True
		doc.save()
		made[login] = (doc.name, position)

	# the line managers, once everyone has a record
	for login, (employee, position) in made.items():
		manager = _manager_login(login, position)
		if manager and manager in made and made[manager][0] != employee:
			if frappe.db.get_value("Employee", employee, "reports_to") != made[manager][0]:
				frappe.db.set_value("Employee", employee, "reports_to", made[manager][0])

	_leave(made)
	_payroll()
	_attendance()
	return len(made)


def _leave(made: dict):
	from educore.staff import details, leave

	def employee(login):
		return made.get(login + D, (None,))[0]

	lecturer, registry = employee("lecturer.comp.whk"), employee("registry-officer.whk")
	if registry and not frappe.db.exists("Leave Allocation", {"employee": registry, "leave_type": leave.ANNUAL}):
		# last cycle (February 2025 to January 2026): 5 of 20 days taken, so 15 carried into this one, with the
		# written warning before they lapse
		doc = leave.apply(registry, leave.ANNUAL, "2025-06-02", "2025-06-06", "Family wedding")
		if doc.leave_approver:
			frappe.set_user(doc.leave_approver)
			leave.decide(doc.name, True)
			frappe.set_user("Administrator")
	if lecturer and not frappe.db.exists("Leave Application", {"employee": lecturer}):
		# waiting for the head of department
		start = getdate("2027-01-11")
		leave.apply(lecturer, leave.ANNUAL, start, add_days(start, 2), "Family visit in Rundu")
	if registry and not frappe.db.exists("Leave Application", {"employee": registry, "from_date": "2026-11-16"}):
		doc = leave.apply(registry, leave.ANNUAL, "2026-11-16", "2026-11-17", "Moving house")
		manager = doc.leave_approver
		if manager:
			frappe.set_user(manager)
			leave.decide(doc.name, True, "Enjoy the move")
			frappe.set_user("Administrator")
	maths = employee("lecturer.math.whk")
	if maths and not frappe.db.exists("Staff Detail Change", {"employee": maths}):
		letter = get_pdf("<h2>First National Bank Namibia</h2><p>Confirmation of account: cheque account 62 1234 5678, branch 280172.</p>")
		frappe.set_user("lecturer.math.whk" + D)
		details.request(maths, details.BANK, {"bank_name": "First National Bank Namibia", "bank_ac_no": "62123456789"}, (letter, "bank-letter.pdf"))
		frappe.set_user("Administrator")


def _payroll():
	"""Salaries and bank accounts for everyone, Finance's confirmation of the tax tables, and October and November
	2026 paid (the Payroll Officer prepared them, the Bursar approved them); December is the Payroll Officer's to do"""
	from educore.staff import payroll

	frappe.set_user("Administrator")
	for n, e in enumerate(frappe.get_all("Employee", filters={"status": "Active"}, fields=["name", "designation", "bank_ac_no"], order_by="name")):
		if not e.bank_ac_no:
			frappe.db.set_value("Employee", e.name, {"bank_name": BANKS[n % len(BANKS)], "bank_ac_no": f"8{n:03d}{(n * 7919) % 1_000_000:06d}"})
		if not frappe.db.exists("Staff Salary", {"employee": e.name}):
			basic = SALARIES.get(e.designation, 24_000)
			frappe.get_doc(
				{
					"doctype": "Staff Salary", "employee": e.name, "from_date": "2026-03-01", "basic": basic,
					"housing_allowance": round(basic * 0.12, -2), "transport_allowance": 1_500, "pension_member": 1,
				}
			).insert(ignore_permissions=True)
	if not payroll.confirmed():
		frappe.set_user("bursar" + D)
		payroll.confirm_settings()
	for month in ("2026-10-01", "2026-11-01"):
		if frappe.db.exists("Payroll Run", payroll.run_name(month)):
			continue
		frappe.set_user("payroll-officer" + D)
		run = payroll.prepare(month)
		payroll.submit(run.name)
		frappe.set_user("bursar" + D)
		payroll.decide(run.name, True)
	frappe.set_user("Administrator")


#: the campuses' points for check-in (approximate)
CAMPUS_POINTS = {"Windhoek Campus": (-22.5609, 17.0658), "Oshakati Campus": (-17.7883, 15.7044), "Keetmanshoop Campus": (-26.5733, 18.1356)}


def _attendance():
	"""Campus points; checking in since last Monday; everyone who checks in arrived and left on time every working
	day since, except the Windhoek registry officer last week: late on the second working day (explained), early on the
	third, absent on the fourth and at the Ministry on the fifth. A public holiday (say Human Rights Day) is skipped, so
	the absence always falls on a day that is judged"""
	from frappe.utils import get_datetime, now_datetime

	from educore.staff import attendance

	for campus, (lat, lon) in CAMPUS_POINTS.items():
		if frappe.db.exists("Campus", campus) and not frappe.db.get_value("Campus", campus, "latitude"):
			frappe.db.set_value("Campus", campus, {"latitude": lat, "longitude": lon, "check_in_radius": 300})
	monday = add_days(getdate(), -getdate().weekday() - 7)
	settings = frappe.get_single(attendance.SETTINGS)
	if getdate(settings.checking_from) <= monday:
		return  # done before
	settings.checking_from = monday
	settings.flags.ignore_permissions = True
	settings.save()
	registry = frappe.db.get_value("Employee", {"user_id": "registry-officer.whk" + D})
	staff = attendance.checking(frappe.get_all("Employee", filters={"status": "Active"}, pluck="name", limit=0))
	leave_days = attendance._leave(list(staff), monday, getdate())
	holidays = attendance._holidays(monday, add_days(monday, 4))
	workdays = [offset for offset in range(5) if getdate(add_days(monday, offset)) not in holidays]
	cases = (("08:41", "17:10", None), ("07:58", "15:20", None), None, ("07:55", "17:00", "Meeting at the Ministry of Higher Education"))
	special = dict(zip(workdays[1:], cases))

	def log(employee, day, at, kind, away=None):
		campus = frappe.db.get_value("Employee", employee, "branch")
		campus = campus if campus in CAMPUS_POINTS else "Windhoek Campus"
		lat, lon = CAMPUS_POINTS[campus]
		doc = frappe.get_doc(
			{
				"doctype": "Employee Checkin", "employee": employee, "log_type": kind, "time": get_datetime(f"{day} {at}:00"),
				"device_id": attendance.DEVICE, "latitude": lat + (0.05 if away else 0.0004), "longitude": lon,
				"educore_campus": campus, "educore_distance": 5560 if away else 45, "educore_accuracy": 20,
				"educore_off_campus": 1 if away else 0, "educore_reason": away,
			}
		)
		doc.flags.ignore_permissions = True
		doc.insert()

	for n, employee in enumerate(sorted(staff)):
		# every working day up to yesterday, so a demo loaded mid-week has no one absent on this week's first days
		for offset in range((getdate() - monday).days):
			day = add_days(monday, offset)
			if getdate(day).weekday() >= 5 or (employee, day) in leave_days:
				continue
			times = (f"07:{40 + (n + offset) % 15:02d}", f"17:{(n * 3 + offset) % 25:02d}", None)
			if employee == registry and offset in special:
				times = special[offset]
				if times is None:
					continue
			log(employee, day, times[0], attendance.IN, times[2])
			log(employee, day, times[1], attendance.OUT, times[2])
		if getdate().weekday() < 5 and now_datetime().hour >= 9:
			log(employee, getdate(), f"07:{40 + n % 15:02d}", attendance.IN)
	if registry:
		frappe.set_user("registry-officer.whk" + D)
		attendance.explain(registry, add_days(monday, workdays[1]), "The taxi broke down on the way in.")
		frappe.set_user("Administrator")
