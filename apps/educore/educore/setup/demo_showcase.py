"""Presentation-scale demo data, on top of the standard demo (opt-in, so the tests keep their small, exact demo):

	bench --site <site>.localhost execute educore.setup.demo_students.create --kwargs "{'showcase': True}"

About two hundred more 2026 students across the three campuses, captured, approved and enrolled the way the
registry does it, so invoicing, course groups, registers and mark sheets that run after them include them; their
fees paid in full, in part or not yet, by EFT through the year; and a fuller 2027 application round. Everything is
derived from a hash of the student's name, so every load gives the same people, particulars and payments, and a
second run adds nothing.
"""

import hashlib

import frappe
from education.education.api import enroll_student
from frappe.model.workflow import apply_workflow
from frappe.utils import add_days, flt, getdate

from educore.academics.calendar import term
from educore.academics.students import copy_particulars
from educore.access.demo_users import DOMAIN

#: offering: more students enrolled in 2026 (within each offering's intake capacity)
ENROL_2026 = {
	"BCS-WHK-FT": 24, "BACC-WHK-FT": 18, "BBA-WHK-FT": 16, "BEDP-WHK-FT": 14, "BNS-WHK-FT": 12,
	"DIT-WHK-PT": 10, "DAF-WHK-DL": 14, "MBA-WHK-PT": 8,
	"BCS-OSH-FT": 18, "BACC-OSH-FT": 12, "BEDP-OSH-FT": 14, "DIT-OSH-FT": 12,
	"BACC-KMP-PT": 9, "BBA-KMP-PT": 8, "DAF-KMP-FT": 10,
}

#: offering: 2027 applications (still to decide, offered, rejected), a little up on 2026 at the same point of the
#: year, so the management dashboards compare like with like. BSAMS-WHK-FT is left to the standard demo, where its
#: two places are taken on purpose
APPLY_2027 = {
	offering: (total - round(total * 0.4) - round(total * 0.1), round(total * 0.4), round(total * 0.1))
	for offering, total in ((o, n + n // 10 + 1) for o, n in ENROL_2026.items())
}

REASONS = (
	"Does not meet the minimum entry requirement in Mathematics.",
	"Does not meet the minimum entry requirement in English.",
	"Application received after the closing date.",
	"Not enough admission points for this programme.",
)

#: where students come from: (weight per campus WHK, OSH, KMP), home language, regions and towns, names
AREAS = {
	"north": (
		(40, 85, 0), "Oshiwambo",
		{"Oshana": ("Oshakati", "Ondangwa", "Ongwediva"), "Ohangwena": ("Eenhana", "Helao Nafidi", "Okongo"),
		 "Omusati": ("Outapi", "Okahao", "Ruacana"), "Oshikoto": ("Tsumeb", "Omuthiya", "Onayena")},
		("Ndeshipanda", "Hilma", "Taimi", "Loide", "Saara", "Aina", "Rauna", "Hileni", "Ndinelao", "Magano", "Ruusa", "Emilia", "Ester", "Selma"),
		("Tuhafeni", "Tomas", "Paulus", "Matheus", "Josef", "Erastus", "Festus", "Natangwe", "Kaarlo", "Simeon", "Abisai", "Moses", "Elago", "Junias"),
		("Amutenya", "Shaanika", "Nghipandulwa", "Nghiwete", "Iipumbu", "Kambonde", "Amupolo", "Hamunyela", "Kapolo", "Ndeitunga",
		 "Nakanyala", "Shipanga", "Mwandingi", "Uushona", "Ekandjo", "Amadhila", "Nghishidi", "Kalimbo"),
	),
	"central": (
		(20, 0, 0), "Otjiherero",
		{"Otjozondjupa": ("Otjiwarongo", "Okahandja", "Okakarara"), "Omaheke": ("Gobabis", "Otjinene"), "Khomas": ("Windhoek",)},
		("Uaundja", "Kaera", "Vemuii", "Rosalia", "Beatrice", "Justine", "Ellen", "Kandjeke"),
		("Kaembi", "Vetaruhe", "Uazuva", "Jeremia", "Ripuree", "Tjikuua", "Kazembire", "Mbaha"),
		("Tjiriange", "Kahuure", "Tjiposa", "Hoveka", "Kazondu", "Muharukua", "Tjozongoro", "Kavari", "Mbinge", "Katjivena"),
	),
	"west": (
		(15, 0, 20), "Damara/Nama",
		{"Erongo": ("Swakopmund", "Walvis Bay", "Omaruru", "Uis"), "Kunene": ("Khorixas", "Outjo", "Opuwo"), "Khomas": ("Windhoek",)},
		("Gloria", "Wilhelmina", "Hendrina", "Theresia", "Paulina", "Bertha", "Albertina"),
		("Lazarus", "Gottlieb", "Benjamin", "Immanuel", "Hosea", "Elifas", "Gabriel"),
		("Gaseb", "Haoses", "Gowases", "Ganeb", "Uirab", "Tsamaseb", "Hoaeb", "Nanus", "Goagoses", "Somaeb"),
	),
	"south": (
		(15, 0, 80), "Afrikaans",
		{"Karas": ("Keetmanshoop", "Lüderitz", "Karasburg", "Bethanie"), "Hardap": ("Mariental", "Rehoboth", "Gibeon")},
		("Elizabeth", "Magdalena", "Chantelle", "Monique", "Jolene", "Bernadette", "Sophia", "Leonie", "Charlene"),
		("Jacobus", "Willem", "Ricardo", "Dennis", "Gerhard", "Hendrik", "Ruben", "Christo", "Marco"),
		("Cloete", "van Wyk", "Witbooi", "Booys", "Jacobs", "Strauss", "Pieterse", "Coetzee", "Rooi", "Gertze", "Diergaardt", "Kotze"),
	),
	"east": (
		(10, 15, 0), "Rukwangali",
		{"Kavango East": ("Rundu", "Divundu", "Ndiyona"), "Kavango West": ("Nkurenkuru",), "Zambezi": ("Katima Mulilo", "Bukalo")},
		("Agnes", "Rosina", "Veronika", "Namasiku", "Mukela", "Sibeso"),
		("Fidelis", "Cletus", "Mubita", "Lubinda", "Romanus", "Hausiku"),
		("Mukuve", "Sitentu", "Kambinda", "Siyamba", "Haingura", "Mushabati", "Simasiku", "Muyunda", "Sikongo"),
	),
}

EMPLOYERS = ("Ministry of Education, Arts and Culture", "Etosha Retail Group", "Kalahari Logistics (Pty) Ltd", "Coastal Fisheries Group")
BURSARIES = ("Desert Minerals Bursary Trust", "Northern Development Bursary")
FUNDS = {"NSFAF": "NSFAF", "NTA": "NTA"}


def _h(*parts) -> int:
	return int(hashlib.sha256("|".join(str(p) for p in parts).encode()).hexdigest()[:12], 16)


def _pick(seq, *parts):
	return seq[_h(*parts) % len(seq)]


def _area(campus: str, *parts) -> str:
	column = {"WHK": 0, "OSH": 1, "KMP": 2}[campus]
	areas = [(name, spec[0][column]) for name, spec in AREAS.items() if spec[0][column]]
	n = _h(*parts) % sum(w for _, w in areas)
	for name, weight in areas:
		if n < weight:
			return name
		n -= weight
	return areas[-1][0]


#: surnames of the standard demo's applicants are kept out of AREAS, so no showcase name meets one of theirs
def _people() -> dict[int, list[tuple[str, str, str, str, str]]]:
	"""{year: [(first, last, gender, offering, area)]}: the same people on every run, no name used twice"""
	if hasattr(frappe.local, "educore_showcase_people"):
		return frappe.local.educore_showcase_people
	taken, out = set(), {}
	for year, plan in ((2026, ENROL_2026), (2027, {o: sum(c) for o, c in APPLY_2027.items()})):
		out[year] = []
		for offering, count in plan.items():
			campus = offering.split("-")[1]
			for i in range(count):
				seed = (year, offering, i)
				area = _area(campus, *seed, "area")
				women, men, surnames = AREAS[area][3:]
				gender = "Female" if _h(*seed, "gender") % 100 < 56 else "Male"
				for attempt in range(100):
					first = _pick(women if gender == "Female" else men, *seed, "first", attempt)
					last = _pick(surnames, *seed, "last", attempt)
					if (first, last) not in taken:
						break
				taken.add((first, last))
				out[year].append((first, last, gender, offering, area))
	frappe.local.educore_showcase_people = out
	return out


def _particulars(first: str, last: str, gender: str, offering: str, area: str, year: int) -> dict:
	mode = offering.split("-")[2]
	seed = (first, last)
	language, regions = AREAS[area][1], AREAS[area][2]
	region = _pick(sorted(regions), *seed, "region")
	town = _pick(regions[region], *seed, "town")
	age = 18 + _h(*seed, "age") % (12 if mode in ("PT", "DL") or offering.startswith("MBA") else 4)
	if mode in ("PT", "DL") or offering.startswith("MBA"):
		age += 6
	born = getdate(add_days(f"{year - age}-01-01", _h(*seed, "born") % 365))
	number = f"{born.strftime('%y%m%d')}{_h(*seed, 'id') % 100000:05d}"
	roll = _h(*seed, "payer") % 100
	if mode in ("PT", "DL") or offering.startswith("MBA"):
		payer = "Employer" if roll < 45 else "Self" if roll < 85 else "NSFAF" if roll < 92 else "Parent or guardian"
	else:
		payer = (
			"NSFAF" if roll < 42 else "Parent or guardian" if roll < 72 else "Self" if roll < 78
			else "Employer" if roll < 86 else "NTA" if roll < 91 else "Other bursary or scholarship"
		)
	payer_name = FUNDS.get(payer) or (
		_pick(EMPLOYERS, *seed, "employer") if payer == "Employer"
		else _pick(BURSARIES, *seed, "bursary") if payer == "Other bursary or scholarship" else None
	)
	adult = age >= 24
	relationship = _pick(("Spouse or partner", "Mother", "Other") if adult else ("Mother", "Father", "Guardian", "Mother"), *seed, "kin")
	kin_is_woman = relationship == "Mother" or (relationship == "Spouse or partner" and gender == "Male") or (
		relationship in ("Guardian", "Other") and _h(*seed, "kinwoman") % 2
	)
	kin_first = _pick(AREAS[area][3] if kin_is_woman else AREAS[area][4], *seed, "kinname")
	digits = number[-4:]
	return {
		"gender": gender,
		"educore_title": "Ms" if gender == "Female" else "Mr",
		"date_of_birth": str(born),
		"educore_national_id": number,
		"educore_home_language": language,
		"educore_region_of_origin": region,
		"educore_home_town": town,
		"student_mobile_number": f"+2648{1 + _h(*seed, 'net') % 5}{_h(*seed, 'mobile') % 1000:03d}{digits}",
		"educore_kin_relationship": relationship,
		"educore_kin_name": f"{kin_first} {last}",
		"educore_kin_phone": f"+26481{_h(*seed, 'kinphone') % 1000:03d}{digits}",
		"educore_fee_payer": payer if frappe.db.exists("Funding Route", payer) else None,
		"educore_fee_payer_name": payer_name,
	}


def _email(first: str, last: str) -> str:
	return f"{first}.{last}@{DOMAIN}".lower().replace(" ", "")


def _apply(first, last, gender, offering, area, year, decision=None, reason=None) -> str:
	"""Captured by the registry as a Draft and submitted; decision 'Approve' or 'Reject' takes that workflow action"""
	existing = frappe.db.get_value("Student Applicant", {"first_name": first, "last_name": last})
	if not existing:
		day = getdate(add_days(f"{year - 1}-08-01", _h(first, last, "applied") % 120))
		existing = (
			frappe.get_doc(
				{
					"doctype": "Student Applicant",
					"first_name": first,
					"last_name": last,
					"educore_programme_offering": offering,
					"academic_year": str(year),
					"academic_term": term(year, "Semester 1"),
					"application_date": str(min(day, getdate())),
					"student_email_id": _email(first, last),
					"nationality": "Namibia",
					**_particulars(first, last, gender, offering, area, year),
				}
			)
			.insert(ignore_permissions=True)
			.name
		)
	if frappe.db.get_value("Student Applicant", existing, "application_status") == "Draft":
		apply_workflow(frappe.get_doc("Student Applicant", existing), "Submit")
	if decision and frappe.db.get_value("Student Applicant", existing, "application_status") == "Applied":
		if reason:
			frappe.db.set_value("Student Applicant", existing, "educore_decision_reason", reason)
		apply_workflow(frappe.get_doc("Student Applicant", existing), decision)
	return existing


def enrol() -> int:
	"""The 2026 students: approved and enrolled at the start of the year. They keep their email on record but get no
	login, as the standard demo's students are the ones to sign in as"""
	settings = frappe.get_single("Education Settings")
	skip = settings.user_creation_skip
	frappe.db.set_single_value("Education Settings", "user_creation_skip", 1)
	enrolled = 0
	try:
		for first, last, gender, offering, area in _people()[2026]:
			applicant = _apply(first, last, gender, offering, area, 2026, decision="Approve")
			if frappe.db.exists("Student", {"student_applicant": applicant}):
				continue
			enrollment = enroll_student(applicant)
			enrollment.enrollment_date = str(add_days("2026-02-02", _h(first, last, "enrolled") % 10))
			enrollment.save(ignore_permissions=True)
			enrollment.submit()
			_decided(applicant, enrollment.enrollment_date)
			if not frappe.db.get_value("Student", enrollment.student, "educore_national_id"):
				copy_particulars(enrollment.student)
			enrolled += 1
	finally:
		frappe.db.set_single_value("Education Settings", "user_creation_skip", skip)
	# the standard demo's students too, so last year's offers accepted are counted on the day they enrolled
	for applicant, student in frappe.get_all(
		"Student", filters={"student_applicant": ("is", "set")}, fields=["student_applicant", "name"], as_list=True, limit=0
	):
		if frappe.db.get_value("Student Applicant", applicant, "academic_year") == "2026":
			enrolled_on = frappe.db.get_value("Program Enrollment", {"student": student, "docstatus": 1}, "enrollment_date")
			responded = frappe.db.get_value("Student Applicant", applicant, "educore_offer_responded_on")
			if enrolled_on and (not responded or str(responded) > f"{enrolled_on} 23:59:59"):
				_decided(applicant, enrolled_on)
	return enrolled


def students() -> list[str]:
	"""The showcase's 2026 students"""
	names = {(f, l) for f, l, *_ in _people()[2026]}
	return [s.name for s in frappe.get_all("Student", fields=["name", "first_name", "last_name"], limit=0) if (s.first_name, s.last_name) in names]


def _decided(applicant: str, enrolled=None):
	"""Dates as they would have been: decided some weeks after applying, and (for a student) the offer taken up on
	enrolment, so the dashboards' same-date-last-year comparisons are fair"""
	doc = frappe.db.get_value("Student Applicant", applicant, ["application_date", "educore_decided_on"], as_dict=True)
	if not doc.application_date or not doc.educore_decided_on:
		return
	decided = min(getdate(add_days(doc.application_date, 20 + _h(applicant, "decided") % 80)), getdate(add_days(getdate(), -1)))
	values = {"educore_decided_on": f"{decided} {9 + _h(applicant, 'hour') % 7:02d}:{_h(applicant, 'minute') % 60:02d}:00"}
	if enrolled:
		values["educore_offer_responded_on"] = f"{enrolled} 10:00:00"
	frappe.db.set_value("Student Applicant", applicant, values, update_modified=False)


def applications() -> dict:
	"""The 2027 round: applications still to decide, offers made and rejections with the reason"""
	counts = {"applied": 0, "offered": 0, "rejected": 0}
	people = iter(_people()[2027])
	for offering, (pending, offered, rejected) in APPLY_2027.items():
		for kind, n in (("applied", pending), ("offered", offered), ("rejected", rejected)):
			for _ in range(n):
				first, last, gender, chosen, area = next(people)
				decision = {"offered": "Approve", "rejected": "Reject"}.get(kind)
				reason = _pick(REASONS, first, last, "reason") if kind == "rejected" else None
				applicant = _apply(first, last, gender, chosen, area, 2027, decision=decision, reason=reason)
				if decision:
					_decided(applicant)
				counts[kind] += 1
	return counts


def pay() -> dict:
	"""The showcase students' 2026 fees: most paid in full early in the year, some in part, some not yet, by EFT"""
	from erpnext.accounts.doctype.payment_entry.payment_entry import get_payment_entry

	from educore.setup.demo_finance import CENTRAL_BANK

	company = frappe.db.get_value("Campus", {"is_main_campus": 1}, "company")
	bank = f"{CENTRAL_BANK} - {frappe.get_cached_value('Company', company, 'abbr')}"
	full = part = none = 0
	today = getdate()
	for student in students():
		invoice = frappe.db.get_value(
			"Sales Invoice", {"student": student, "docstatus": 1}, ["name", "outstanding_amount", "grand_total"], as_dict=True
		)
		if not invoice or flt(invoice.outstanding_amount) < flt(invoice.grand_total):
			continue  # no invoice, or paid before: leave it
		roll = _h(student, "pays") % 100
		if roll >= 85:
			none += 1
			continue
		if roll < 58:
			parts = [(1.0, add_days("2026-01-20", _h(student, "day") % 60))]
			full += 1
		else:
			share = (30 + _h(student, "share") % 40) / 100
			parts = [(share * 0.6, add_days("2026-02-01", _h(student, "day") % 45)), (share * 0.4, add_days("2026-05-01", _h(student, "later") % 150))]
			part += 1
		for n, (share, day) in enumerate(parts, 1):
			day = min(getdate(day), today)
			payment = get_payment_entry("Sales Invoice", invoice.name, bank_account=bank)
			amount = flt(invoice.grand_total * share, 2) if share < 1 else flt(payment.paid_amount)
			payment.paid_amount = payment.received_amount = amount
			payment.references[0].allocated_amount = amount
			payment.reference_no = f"EFT-{invoice.name}-{n}"
			payment.reference_date = payment.posting_date = str(day)
			payment.insert(ignore_permissions=True)
			payment.submit()
	return {"paid in full": full, "paid in part": part, "not yet paid": none}
