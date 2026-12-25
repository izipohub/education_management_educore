"""Curriculum versions: a change to a programme's curriculum applies to new intakes, not to students already on it.

A Curriculum Version holds the programme's courses (year of study, semester, required, the courses to pass first)
for the students of an intake onwards (first_intake, an Academic Year; empty on the first version: every earlier
intake). The faculty drafts a new version (copied from the newest), submits it, and the Dean of the faculty approves
it (never their own draft) or returns it with the reason. Where the university's approving body (Senate, an Academic
Board) approves curricula (Curriculum Settings), the Dean's approval is a recommendation and the version takes effect
when the Registrar records the body's resolution (or returns it, referred back). Taking effect is refused once students
of that intake are registered: they already follow the earlier version.

Each student follows the version of their first intake into the programme (their earliest registration in it); the
Registrar may put one student on a newer version, with the reason (Curriculum Version Move), shown in their status
history. Registration, course changes, graduation and the documents read the student's own version
(educore.registration.rules.curriculum).

The newest approved version is also written to Education's Program Course table, which the rest of Education and the
teaching allocation read. Prerequisites stay on the course (they hold wherever it is taught): a draft keeps the ones it
wants and approving sets them on each course.
"""

import frappe
from frappe import _
from frappe.utils import cint, getdate, now_datetime, nowdate

DRAFT, SUBMITTED, RETURNED, RECOMMENDED, APPROVED, SUPERSEDED = (
	"Draft", "Submitted", "Returned", "Recommended", "Approved", "Superseded"
)
#: a draft the faculty dropped: kept, out of the picker
DISCARDED = "Discarded"
#: a new version being prepared or approved: one at a time per programme
OPEN = (DRAFT, SUBMITTED, RETURNED, RECOMMENDED)

SETTINGS_DEFAULTS = {"needs_senate_approval": 1, "approving_body": "Senate"}


def ensure_defaults():
	stored = set(frappe.db.sql_list("select field from `tabSingles` where doctype = 'Curriculum Settings'"))
	for field, value in SETTINGS_DEFAULTS.items():
		if field not in stored:
			frappe.db.set_single_value("Curriculum Settings", field, value)


def needs_senate() -> bool:
	return bool(cint(frappe.db.get_single_value("Curriculum Settings", "needs_senate_approval")))


def approving_body() -> str:
	return frappe.db.get_single_value("Curriculum Settings", "approving_body") or "Senate"
SEMESTERS = ("Semester 1", "Semester 2", "Year")


# --- which version ---------------------------------------------------------------------------------------


def approved(program: str) -> list:
	"""The programme's approved versions, oldest intake first"""
	rows = frappe.get_all(
		"Curriculum Version",
		filters={"programme": program, "status": APPROVED},
		fields=["name", "version_no", "first_intake"],
		order_by="version_no asc",
	)
	return sorted(rows, key=lambda v: (str(v.first_intake or ""), v.version_no))


def current(program: str) -> str | None:
	"""The version for new intakes: the newest approved"""
	rows = approved(program)
	return rows[-1].name if rows else None


def intake(student: str, program: str) -> str | None:
	"""The academic year the student first registered in the programme"""
	years = frappe.get_all(
		"Program Enrollment", filters={"student": student, "program": program, "docstatus": 1}, pluck="academic_year"
	)
	return min((str(y) for y in years if y), default=None)


def for_intake(program: str, year: str | None) -> str | None:
	rows = approved(program)
	if not rows:
		return None
	if not year:
		return rows[-1].name
	fits = [v for v in rows if str(v.first_intake or "") <= str(year)]
	return (fits[-1] if fits else rows[0]).name


def moved_to(student: str, program: str) -> str | None:
	"""The version the Registrar put the student on, if any (the latest move)"""
	return frappe.db.get_value(
		"Curriculum Version Move", {"student": student, "programme": program}, "curriculum_version", order_by="moved_on desc"
	)


def for_student(student: str, program: str) -> str | None:
	"""The version this student follows in the programme"""
	return moved_to(student, program) or for_intake(program, intake(student, program))


def courses(version: str) -> list[dict]:
	"""The version's courses, each with its credits and NQF level in this version (a change to them is a new version,
	so students already on the programme keep theirs); an approved version's prerequisites are the courses' own"""
	from educore.registration.rules import credits, prerequisites

	doc = frappe.get_cached_doc("Curriculum Version", version)
	settled = doc.status in (APPROVED, SUPERSEDED)
	return [
		{
			"course": row.course,
			"course_name": row.course_name or row.course,
			"code": frappe.get_cached_value("Course", row.course, "educore_course_code"),
			"credits": cint(row.credits) if row.get("credits") is not None else credits(row.course),
			"nqf_level": cint(row.nqf_level) or frappe.get_cached_value("Course", row.course, "educore_nqf_level"),
			"year": row.year or 1,
			"semester": row.semester or "Year",
			"required": bool(row.required),
			"prerequisites": prerequisites(row.course) if settled else _lines(row.prerequisites),
		}
		for row in doc.courses
	]


def _lines(text: str | None) -> list[str]:
	return [line.strip() for line in (text or "").splitlines() if line.strip()]


def label(version: str | None) -> str | None:
	if not version:
		return None
	no, first = frappe.db.get_value("Curriculum Version", version, ["version_no", "first_intake"]) or (None, None)
	return _("Version {0}, {1}").format(no, _("from the {0} intake").format(first) if first else _("earlier intakes"))


# --- who follows a version ---------------------------------------------------------------------------------


def _intakes(program: str) -> dict[str, str]:
	"""Each registered student of the programme: their first academic year in it"""
	rows = frappe.db.sql(
		"""select student, min(academic_year) from `tabProgram Enrollment`
		where program = %s and docstatus = 1 group by student""",
		program,
	)
	return {student: str(year) for student, year in rows if year}


def followers(program: str) -> dict[str, int]:
	"""How many registered students follow each version of the programme"""
	counts: dict[str, int] = {}
	moves = {
		m.student: m.curriculum_version
		for m in frappe.get_all(
			"Curriculum Version Move", filters={"programme": program}, fields=["student", "curriculum_version"], order_by="moved_on asc"
		)
	}
	for student, year in _intakes(program).items():
		version = moves.get(student) or for_intake(program, year)
		if version:
			counts[version] = counts.get(version, 0) + 1
	return counts


def registered_from(program: str, year: str) -> int:
	"""Students whose first year in the programme is this academic year or later"""
	return sum(1 for first in _intakes(program).values() if first >= str(year))


# --- drafting and approving --------------------------------------------------------------------------------


def _name(program: str, number: int) -> str:
	code = frappe.db.get_value("Program", program, "educore_programme_code") or program
	return f"{code}-V{number}"


def _next_number(program: str) -> int:
	numbers = frappe.get_all("Curriculum Version", filters={"programme": program}, pluck="version_no")
	return max((cint(n) for n in numbers), default=0) + 1


def open_draft(program: str) -> str | None:
	return frappe.db.get_value("Curriculum Version", {"programme": program, "status": ("in", OPEN)}, "name")


def new_draft(program: str, first_intake: str | None, changes: str | None = None) -> str:
	"""A draft copied from the newest approved version (empty for a programme without one)"""
	if open_draft(program):
		frappe.throw(_("A new version of this curriculum is already being prepared"))
	_check_intake(program, first_intake)
	base = current(program)
	number = _next_number(program)
	doc = frappe.get_doc(
		{
			"doctype": "Curriculum Version",
			"version_name": _name(program, number),
			"programme": program,
			"version_no": number,
			"first_intake": first_intake,
			"status": DRAFT,
			"prepared_by": frappe.session.user,
			"changes": changes,
			"courses": [
				{
					"course": c["course"],
					"course_name": c["course_name"],
					"year": c["year"],
					"semester": c["semester"],
					"required": 1 if c["required"] else 0,
					"credits": c["credits"],
					"nqf_level": c["nqf_level"],
					"prerequisites": "\n".join(c["prerequisites"]),
				}
				for c in (courses(base) if base else [])
			],
		}
	)
	doc.insert(ignore_permissions=True)
	return doc.name


def _check_intake(program: str, first_intake: str | None):
	if not first_intake:
		frappe.throw(_("Choose the first intake the new version applies to"))
	if not frappe.db.exists("Academic Year", first_intake):
		frappe.throw(_("{0} is not an academic year").format(first_intake))
	newest = approved(program)
	if newest and newest[-1].first_intake and str(first_intake) < str(newest[-1].first_intake):
		frappe.throw(_("The newest version applies from the {0} intake; a new one cannot start earlier").format(newest[-1].first_intake))
	registered = registered_from(program, first_intake)
	if registered:
		frappe.throw(
			_("{0} students of the {1} intake or later are registered already and follow the current version; choose a later intake").format(
				registered, first_intake
			)
		)


def set_courses(version: str, rows: list[dict], first_intake: str | None = None, changes: str | None = None):
	"""The draft's courses, as the faculty leaves them"""
	doc = frappe.get_doc("Curriculum Version", version)
	if doc.status not in (DRAFT, RETURNED):
		frappe.throw(_("Only a draft can be changed"))
	duration = cint(frappe.db.get_value("Program", doc.programme, "educore_duration_years")) or 10
	seen, wanted = set(), {}
	doc.courses = []
	for row in rows:
		course = row.get("course")
		if not course or not frappe.db.exists("Course", course):
			frappe.throw(_("Choose each course from the course list"))
		if course in seen:
			frappe.throw(_("{0} is listed twice").format(course))
		seen.add(course)
		year = cint(row.get("year"))
		if not 1 <= year <= duration:
			frappe.throw(_("{0}: the year of study must be between 1 and {1}").format(course, duration))
		semester = row.get("semester") or "Year"
		if semester not in SEMESTERS:
			frappe.throw(_("{0}: choose Semester 1, Semester 2 or Year").format(course))
		needs = list(dict.fromkeys(p for p in (row.get("prerequisites") or []) if p))
		for p in needs:
			if p == course:
				frappe.throw(_("{0} cannot be its own prerequisite").format(course))
			if not frappe.db.exists("Course", p):
				frappe.throw(_("{0} is not a course").format(p))
		wanted[course] = needs
		catalogue = frappe.db.get_value("Course", course, ["educore_credits", "educore_nqf_level"], as_dict=True) or {}
		credits = cint(row["credits"]) if row.get("credits") is not None else cint(catalogue.get("educore_credits"))
		level = cint(row["nqf_level"]) if row.get("nqf_level") is not None else cint(catalogue.get("educore_nqf_level"))
		if credits < 0:
			frappe.throw(_("{0}: the credits cannot be negative").format(course))
		if level and not 1 <= level <= 10:
			frappe.throw(_("{0}: the NQF level is between 1 and 10").format(course))
		doc.append(
			"courses",
			{
				"course": course,
				"course_name": frappe.db.get_value("Course", course, "course_name") or course,
				"year": year,
				"semester": semester,
				"required": 1 if row.get("required") else 0,
				"credits": credits,
				"nqf_level": level or None,
				"prerequisites": "\n".join(needs),
			},
		)
	_no_circles(wanted)
	if first_intake is not None and first_intake != doc.first_intake:
		_check_intake(doc.programme, first_intake)
		doc.first_intake = first_intake
	if changes is not None:
		doc.changes = changes
	doc.save(ignore_permissions=True)


def _no_circles(wanted: dict[str, list[str]]):
	"""No two courses may need each other, directly or further back (the draft's prerequisites replacing the
	courses' own)"""
	from educore.registration.rules import prerequisites

	def needs(course):
		return wanted[course] if course in wanted else prerequisites(course)

	for course, direct in wanted.items():
		for p in direct:
			if course in _reach(p, needs):
				frappe.throw(_("{0} already needs {1}: they cannot need each other").format(p, course))


def _reach(course: str, needs) -> set:
	"""Every course to pass before this one, further back included"""
	seen, todo = set(), list(needs(course))
	while todo:
		p = todo.pop()
		if p not in seen:
			seen.add(p)
			todo += needs(p)
	return seen


def submit(version: str):
	doc = frappe.get_doc("Curriculum Version", version)
	if doc.status not in (DRAFT, RETURNED):
		frappe.throw(_("This version is not a draft"))
	if not doc.courses:
		frappe.throw(_("Add the courses first"))
	if not doc.first_intake and approved(doc.programme):
		frappe.throw(_("Choose the first intake the new version applies to"))
	doc.status = SUBMITTED
	doc.submitted_on = now_datetime()
	doc.review_note = None
	doc.save(ignore_permissions=True)


def return_draft(version: str, reason: str):
	"""Back to the faculty: by the Dean, or after the approving body referred it back"""
	doc = frappe.get_doc("Curriculum Version", version)
	if doc.status not in (SUBMITTED, RECOMMENDED):
		frappe.throw(_("Only a version waiting for approval can be returned"))
	if not (reason or "").strip():
		frappe.throw(_("Say what should change"))
	doc.status = RETURNED
	doc.review_note = reason.strip()
	doc.save(ignore_permissions=True)
	if doc.prepared_by and doc.prepared_by != frappe.session.user:
		from educore import notifications

		notifications.email(
			doc.prepared_by,
			_("Curriculum version returned: {0}").format(doc.name),
			[_("{0} has returned curriculum version {1} to change it: {2}").format(frappe.utils.get_fullname(frappe.session.user), doc.name, doc.review_note)],
			"curriculum",
			doc,
		)


def approve(version: str):
	"""The Dean's approval (never of their own draft). Where the approving body (Senate) approves curricula, it is the
	Dean's recommendation, and the version waits for the Registrar to record the resolution; else it takes effect."""
	doc = frappe.get_doc("Curriculum Version", version)
	if doc.status != SUBMITTED:
		frappe.throw(_("Only a submitted version can be approved"))
	if doc.prepared_by == frappe.session.user:
		frappe.throw(_("A version is approved by someone other than the person who prepared it"), frappe.PermissionError)
	if doc.first_intake:
		_check_intake(doc.programme, doc.first_intake)
	doc.recommended_by = frappe.session.user
	doc.recommended_on = now_datetime()
	if needs_senate():
		doc.status = RECOMMENDED
		doc.save(ignore_permissions=True)
		_tell_preparer(doc, _("Curriculum version recommended: {0}").format(doc.name), _("{0} is recommended to the {1}.").format(doc.name, approving_body()))
		return
	_take_effect(doc)
	_tell_preparer(doc, _("Curriculum version approved: {0}").format(doc.name), _("{0} is approved and takes effect.").format(doc.name))


def _tell_preparer(doc, subject: str, line: str):
	from educore import notifications

	if doc.prepared_by and doc.prepared_by != frappe.session.user:
		notifications.post(doc.prepared_by, subject, line, "/curriculum", doc)


def record_senate(version: str, reference: str, on: str):
	"""The Registrar records the approving body's resolution: the version takes effect"""
	doc = frappe.get_doc("Curriculum Version", version)
	if doc.status != RECOMMENDED:
		frappe.throw(_("Only a version the Dean recommended waits for the {0}").format(approving_body()))
	if not (reference or "").strip():
		frappe.throw(_("Give the {0}'s resolution").format(approving_body()))
	if not on or getdate(on) > getdate(nowdate()):
		frappe.throw(_("Give the date of the resolution (not in the future)"))
	if doc.first_intake:
		_check_intake(doc.programme, doc.first_intake)
	from educore.institution import committees

	# the resolution in the approving committee's register (the one its secretary recorded already, if so)
	body = committees.ensure(approving_body(), "Senate")
	programme_code = frappe.db.get_value("Program", doc.programme, "educore_programme_code") or doc.programme
	committees.resolution(
		body, reference, on, _("{0}: curriculum version {1} approved").format(programme_code, doc.version_no), "Curriculum Version", doc.name
	)
	doc.senate_reference = reference.strip()
	doc.senate_date = on
	_take_effect(doc)


def _take_effect(doc):
	"""From its first intake, new students follow it"""
	# a version from the same intake that nobody follows yet is replaced
	for older in approved(doc.programme):
		if str(older.first_intake or "") >= str(doc.first_intake or ""):
			frappe.db.set_value("Curriculum Version", older.name, "status", SUPERSEDED)
	wanted = {row.course: _lines(row.prerequisites) for row in doc.courses}
	_no_circles(wanted)
	for course, needs in wanted.items():
		_set_prerequisites(course, needs)
	for row in doc.courses:
		# the catalogue shows the newest approved credits and level (lists, the teaching allocation); students read
		# their own version's
		frappe.db.set_value("Course", row.course, {"educore_credits": cint(row.credits), "educore_nqf_level": cint(row.nqf_level) or None}, update_modified=False)
		frappe.clear_document_cache("Course", row.course)
	doc.status = APPROVED
	doc.approved_by = frappe.session.user
	doc.approved_on = now_datetime()
	doc.save(ignore_permissions=True)
	_mirror(doc.programme)


def _set_prerequisites(course: str, needs: list[str]):
	"""On the course itself, so they hold wherever it is taught"""
	doc = frappe.get_doc("Course", course)
	if [r.prerequisite for r in doc.get("educore_prerequisites") or []] == needs:
		return
	doc.set("educore_prerequisites", [{"prerequisite": p} for p in needs])
	doc.flags.ignore_permissions = True
	doc.save()


def discard(version: str):
	doc = frappe.get_doc("Curriculum Version", version)
	if doc.status not in (DRAFT, RETURNED):
		frappe.throw(_("Only a draft can be discarded"))
	# kept, as Discarded (records are retired, not deleted): out of the picker, its number not used again
	doc.db_set({"status": DISCARDED, "review_note": doc.review_note})


def _mirror(program: str):
	"""The newest approved version, written to Education's Program Course table"""
	forget_rows()
	version = current(program)
	if not version:
		return
	doc = frappe.get_doc("Program", program)
	doc.courses = []
	for c in courses(version):
		doc.append(
			"courses",
			{
				"course": c["course"],
				"course_name": c["course_name"],
				"educore_year": c["year"],
				"educore_semester": c["semester"],
				"required": 1 if c["required"] else 0,
			},
		)
	doc.flags.ignore_permissions = True
	doc.save()
	frappe.clear_document_cache("Program", program)


# --- the Registrar moves one student -----------------------------------------------------------------------


def forget_rows():
	"""Which version each student follows changed: drop what educore.registration.rules remembered in this request"""
	frappe.local.educore_version_rows = None


def move(student: str, program: str, version: str, reason: str) -> str:
	forget_rows()
	if not (reason or "").strip():
		frappe.throw(_("Give the reason for the move"))
	target = frappe.db.get_value("Curriculum Version", version, ["programme", "status", "first_intake"], as_dict=True)
	if not target or target.programme != program or target.status != APPROVED:
		frappe.throw(_("Choose an approved version of the student's programme"))
	if not intake(student, program):
		frappe.throw(_("The student is not registered in {0}").format(program))
	now = for_student(student, program)
	if now == version:
		frappe.throw(_("The student follows this version already"))
	if now and str(target.first_intake or "") <= str(frappe.db.get_value("Curriculum Version", now, "first_intake") or ""):
		frappe.throw(_("A student moves to a newer version only"))
	doc = frappe.get_doc(
		{
			"doctype": "Curriculum Version Move",
			"student": student,
			"programme": program,
			"from_version": now,
			"curriculum_version": version,
			"reason": reason.strip(),
			"moved_by": frappe.session.user,
			"moved_on": now_datetime(),
		}
	)
	doc.insert(ignore_permissions=True)
	return doc.name


# --- from every migrate ------------------------------------------------------------------------------------


def ensure_versions():
	"""Every programme with a curriculum and no version yet: its curriculum as version 1, for every intake; versions
	kept before credits were part of them take the courses' credits and NQF levels"""
	if not frappe.db.table_exists("Curriculum Version"):
		return
	if frappe.db.has_column("Curriculum Version Course", "credits"):
		frappe.db.sql(
			"""update `tabCurriculum Version Course` r join `tabCourse` c on c.name = r.course
			set r.credits = c.educore_credits, r.nqf_level = c.educore_nqf_level
			where coalesce(r.credits, 0) = 0 and coalesce(r.nqf_level, 0) = 0"""
		)
		for name in frappe.get_all("Curriculum Version", pluck="name"):
			frappe.clear_document_cache("Curriculum Version", name)
	for program in frappe.get_all("Program", pluck="name"):
		if frappe.db.exists("Curriculum Version", {"programme": program}):
			continue
		doc = frappe.get_doc("Program", program)
		if not doc.courses:
			continue
		from educore.registration.rules import prerequisites

		frappe.get_doc(
			{
				"doctype": "Curriculum Version",
				"version_name": _name(program, 1),
				"programme": program,
				"version_no": 1,
				"status": APPROVED,
				"approved_on": now_datetime(),
				"changes": _("The curriculum as it stood before versions were kept"),
				"courses": [
					{
						"course": row.course,
						"course_name": row.course_name or row.course,
						"year": row.get("educore_year") or 1,
						"semester": row.get("educore_semester") or "Year",
						"required": row.required,
						"credits": cint(frappe.db.get_value("Course", row.course, "educore_credits")),
						"nqf_level": frappe.db.get_value("Course", row.course, "educore_nqf_level"),
						"prerequisites": "\n".join(prerequisites(row.course)),
					}
					for row in doc.courses
				],
			}
		).insert(ignore_permissions=True)
