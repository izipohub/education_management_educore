"""Keeping Moodle in step with EduCore's classes (AGENT.md 6.3 to 6.5).

EduCore is the system of record for who studies and teaches what; Moodle holds the learning. For each class (a
course Student Group, educore.api.v1.teaching_allocation) the sync makes sure that, in Moodle:

- the class's course exists (found by its idnumber, the class's name; made in the campus's category);
- each active student and each lecturer has a Moodle user (found by idnumber: the student number, or the
  lecturer's Employee ID; made with their email as username);
- students are enrolled as students and lecturers as teachers (manual enrolment); students no longer on the class
  list are unenrolled.

Every step looks before it makes, so running it again changes nothing (idempotent); a class that fails keeps its
error and is tried again on the next run. It runs hourly on the long queue, and on demand from the Integrations
screen; it does nothing until ICT connects Moodle (Learning Platform Settings).

At scale (thousands of students in many classes): each person's Moodle user id is kept on the Student or Instructor
once found, and new people are looked up many at a time; the hourly run syncs only classes whose students or
lecturers changed since their last sync (with everything again once a week, and every class on demand); each class
is committed on its own, and any error stays on that class without stopping the others.

Leavers: lecturers no longer on a class are unenrolled like students, and once a day a student whose record is
disabled or a member of staff who has left has their Moodle account suspended (and unsuspended if they come back),
unless ICT turns this off (Learning Platform Settings, keep_leavers_active).
"""

import hashlib

import frappe
import requests
from frappe import _
from frappe.utils import add_days, cint, getdate, now_datetime, nowdate

TIMEOUT = 30
#: idnumbers looked up in one call, and users suspended in one call
BATCH = 100
#: every class is synced again after this many days, whether or not its lists changed
FULL_SYNC_DAYS = 7
#: the Moodle web service functions EduCore calls: the token's service must allow each one
#: (docs/integrations/moodle.md; set up with docs/integrations/moodle-setup.php)
FUNCTIONS = (
	"core_webservice_get_site_info",
	"core_user_get_users_by_field",
	"core_user_create_users",
	# with single sign-on: accounts made earlier with a Moodle password sign in with EduCore
	"core_user_update_users",
	"core_course_get_categories",
	"core_course_create_categories",
	"core_course_get_courses_by_field",
	"core_course_create_courses",
	"core_enrol_get_enrolled_users",
	"enrol_manual_enrol_users",
	"enrol_manual_unenrol_users",
	# leavers' accounts suspended: core_user_update_users (above)
	# online assessments: the class's activities, and their grades (educore.learning.moodle_grades)
	"core_course_get_contents",
	"gradereport_user_get_grade_items",
)


class MoodleError(Exception):
	pass


def settings():
	return frappe.get_single("Learning Platform Settings")


def _flatten(params: dict, prefix: str = "") -> dict:
	"""Moodle's REST format: users[0][username]=..."""
	out = {}
	for key, value in params.items():
		name = f"{prefix}[{key}]" if prefix else str(key)
		if isinstance(value, dict):
			out.update(_flatten(value, name))
		elif isinstance(value, (list, tuple)):
			out.update(_flatten(dict(enumerate(value)), name))
		elif value is not None:
			out[name] = value
	return out


class MoodleClient:
	"""Moodle's web services (REST, JSON), with the site's token"""

	def __init__(self, url: str, token: str):
		self.endpoint = url.rstrip("/") + "/webservice/rest/server.php"
		self.token = token

	@classmethod
	def from_settings(cls) -> "MoodleClient":
		s = settings()
		if not s.moodle_url or not s.get_password("moodle_token", raise_exception=False):
			raise MoodleError(_("Moodle is not connected: give its address and web service token"))
		return cls(s.moodle_url, s.get_password("moodle_token"))

	def call(self, function: str, **params):
		data = {"wstoken": self.token, "wsfunction": function, "moodlewsrestformat": "json", **_flatten(params)}
		response = requests.post(self.endpoint, data=data, timeout=TIMEOUT)
		response.raise_for_status()
		result = response.json() if response.content else None
		if isinstance(result, dict) and result.get("exception"):
			raise MoodleError(f"{function}: {result.get('message') or result.get('errorcode')}")
		return result


# --- users --------------------------------------------------------------------------------------------


def _signs_in_with_educore(client: MoodleClient, user: dict) -> int:
	"""With single sign-on, an account the sync found signs in with EduCore: made earlier with a Moodle password (before
	single sign-on was chosen), it would otherwise ask the person to change a password they never use"""
	if settings().sign_in == "Single sign-on" and user.get("auth") != "oauth2":
		client.call(
			"core_user_update_users",
			users=[{"id": user["id"], "auth": "oauth2", "preferences": [{"type": "auth_forcepasswordchange", "value": 0}]}],
		)
	return user["id"]


def _ensure_user(client: MoodleClient, idnumber: str, first: str, last: str, email: str) -> int:
	found = client.call("core_user_get_users_by_field", field="idnumber", values=[idnumber])
	if found:
		return _signs_in_with_educore(client, found[0])
	username = (email or idnumber).strip().lower()
	found = client.call("core_user_get_users_by_field", field="username", values=[username])
	if found:
		return _signs_in_with_educore(client, found[0])
	sso = settings().sign_in == "Single sign-on"
	user = {
		"username": username,
		"firstname": first or idnumber,
		"lastname": last or "-",
		"email": email,
		"idnumber": idnumber,
		"auth": "oauth2" if sso else "manual",
	}
	if not sso:
		user["createpassword"] = 1
	return client.call("core_user_create_users", users=[user])[0]["id"]


def _student_user(client: MoodleClient, student: str) -> int | None:
	cached = cint(frappe.db.get_value("Student", student, "educore_moodle_user_id"))
	if cached:
		return cached
	s = frappe.db.get_value("Student", student, ["first_name", "last_name", "student_email_id", "user"], as_dict=True)
	if not s:
		return None
	user = _ensure_user(client, student, s.first_name, s.last_name, s.user or s.student_email_id)
	_remember("Student", student, user)
	return user


def _remember(doctype: str, name: str, user_id: int | None):
	if user_id:
		frappe.db.set_value(doctype, name, "educore_moodle_user_id", user_id, update_modified=False)


def _student_users(client: MoodleClient, students: list[str]) -> dict[str, int]:
	"""Moodle user ids of these students: kept ids first, then many looked up at a time by student number, then the
	rest one by one (by username, or made)"""
	if not students:
		return {}
	out = {r.name: cint(r.educore_moodle_user_id) for r in frappe.get_all("Student", filters={"name": ("in", students)}, fields=["name", "educore_moodle_user_id"]) if cint(r.educore_moodle_user_id)}
	missing = [s for s in students if s not in out]
	for i in range(0, len(missing), BATCH):
		for user in client.call("core_user_get_users_by_field", field="idnumber", values=missing[i : i + BATCH]) or []:
			if user.get("idnumber") in missing and user["idnumber"] not in out:
				out[user["idnumber"]] = _signs_in_with_educore(client, user)
				_remember("Student", user["idnumber"], user["id"])
	for student in [s for s in missing if s not in out]:
		user = _student_user(client, student)
		if user:
			out[student] = user
	return out


def _check_kept_ids():
	"""Kept user ids were found under one sign-in choice; under another the accounts need checking again (with
	single sign-on, an account made with a Moodle password is switched to sign in with EduCore when it is found)"""
	s = settings()
	if (s.get("kept_ids_sign_in") or "") != (s.sign_in or ""):
		forget_user_ids()
		frappe.db.set_single_value("Learning Platform Settings", "kept_ids_sign_in", s.sign_in or "")


def forget_user_ids():
	"""Another Moodle site: the user ids kept from the old one mean nothing there"""
	for doctype in ("Student", "Instructor"):
		frappe.db.sql(f"update `tab{doctype}` set educore_moodle_user_id = 0, educore_moodle_suspended = 0")
	frappe.db.sql("update `tabStudent Group` set educore_moodle_signature = null")


def _lecturer_user(client: MoodleClient, instructor: str) -> int | None:
	cached = cint(frappe.db.get_value("Instructor", instructor, "educore_moodle_user_id"))
	if cached:
		return cached
	user = _find_lecturer(client, instructor)
	_remember("Instructor", instructor, user)
	return user


def _find_lecturer(client: MoodleClient, instructor: str) -> int | None:
	employee = frappe.db.get_value("Instructor", instructor, "employee")
	if employee:
		e = frappe.db.get_value("Employee", employee, ["first_name", "last_name", "user_id", "company_email", "personal_email"], as_dict=True)
		email = e.user_id or e.company_email or e.personal_email
		if email:
			return _ensure_user(client, employee, e.first_name, e.last_name, email)
	# no HR staff record yet: the lecturer's own login
	user = frappe.db.get_value("Instructor", instructor, "educore_user")
	if not user:
		return None
	u = frappe.db.get_value("User", user, ["first_name", "last_name", "email"], as_dict=True)
	return _ensure_user(client, instructor, u.first_name, u.last_name or "", u.email or user)


# --- courses ------------------------------------------------------------------------------------------


def _category(client: MoodleClient, campus: str | None) -> int:
	"""The campus's course category (made once), or Moodle's default category"""
	if not campus or not settings().campus_categories:
		return 1
	idnumber = f"campus-{frappe.db.get_value('Campus', campus, 'campus_code') or campus}"
	found = client.call("core_course_get_categories", criteria=[{"key": "idnumber", "value": idnumber}])
	if found:
		return found[0]["id"]
	return client.call("core_course_create_categories", categories=[{"name": campus, "idnumber": idnumber, "parent": 0}])[0]["id"]


def _ensure_course(client: MoodleClient, group) -> int:
	found = client.call("core_course_get_courses_by_field", field="idnumber", value=group.name)
	courses = (found or {}).get("courses") or []
	if courses:
		return courses[0]["id"]
	course_name = frappe.db.get_value("Course", group.course, "course_name") or group.course
	return client.call(
		"core_course_create_courses",
		courses=[
			{
				"fullname": f"{course_name} ({group.get('campus') or ''} {group.academic_year})".replace("( ", "("),
				"shortname": group.name,
				"idnumber": group.name,
				"categoryid": _category(client, group.get("campus")),
			}
		],
	)[0]["id"]


# --- a class ------------------------------------------------------------------------------------------


def sync_class(group_name: str, client: MoodleClient | None = None) -> dict:
	"""One class in Moodle: its course, its users, their enrolments. Records the outcome on the class."""
	client = client or MoodleClient.from_settings()
	_check_kept_ids()
	group = frappe.get_doc("Student Group", group_name)
	s = settings()
	try:
		course_id = _ensure_course(client, group)
		enrolled = client.call("core_enrol_get_enrolled_users", courseid=course_id) or []
		present = {u["id"] for u in enrolled}

		student_role, teacher_role = s.student_role_id or 5, s.teacher_role_id or 3
		wanted_students, wanted_teachers, enrol = set(), set(), []
		ids = _student_users(client, [row.student for row in group.students if row.active])
		for row in group.students:
			user = ids.get(row.student) if row.active else None
			if user:
				wanted_students.add(user)
				if user not in present:
					enrol.append({"roleid": student_role, "userid": user, "courseid": course_id})
		for row in group.instructors:
			user = _lecturer_user(client, row.instructor)
			if user:
				wanted_teachers.add(user)
				if user not in present:
					enrol.append({"roleid": teacher_role, "userid": user, "courseid": course_id})
		if enrol:
			client.call("enrol_manual_enrol_users", enrolments=enrol)

		# students and lecturers no longer on the class: unenrolled (a lecturer moved to another class loses
		# teacher rights here); anyone Moodle enrolled with another role is left to Moodle
		def gone(u) -> bool:
			roles = {r.get("roleid") for r in u.get("roles") or []}
			return (student_role in roles and u["id"] not in wanted_students) or (teacher_role in roles and u["id"] not in wanted_teachers)

		leaving = [{"userid": u["id"], "courseid": course_id} for u in enrolled if u["id"] not in wanted_students | wanted_teachers and gone(u)]
		if leaving:
			client.call("enrol_manual_unenrol_users", enrolments=leaving)

		frappe.db.set_value(
			"Student Group",
			group.name,
			{"educore_moodle_course_id": course_id, "educore_moodle_synced_on": now_datetime(), "educore_moodle_error": None, "educore_moodle_signature": _signature(group)},
			update_modified=False,
		)
		return {"class": group.name, "course_id": course_id, "enrolled": len(enrol), "unenrolled": len(leaving)}
	except Exception as e:
		# anything at all: kept on this class, tried again next run; the other classes go on
		if not isinstance(e, (MoodleError, requests.RequestException)):
			frappe.log_error(title=f"Moodle sync of {group.name}")
		frappe.db.set_value("Student Group", group.name, "educore_moodle_error", str(e)[:1000] or type(e).__name__, update_modified=False)
		return {"class": group.name, "error": str(e) or type(e).__name__}


def _signature(group) -> str:
	"""Who is on the class: when it is the same as at the last sync, the class need not be synced again"""
	people = sorted(f"s:{r.student}" for r in group.students if r.active) + sorted(f"i:{r.instructor}" for r in group.instructors)
	return hashlib.sha1("|".join(people).encode()).hexdigest()


def _signatures(names: list[str]) -> dict[str, str]:
	"""_signature for many classes, read in two queries"""
	people: dict[str, list[str]] = {n: [] for n in names}
	if not names:
		return {}
	for parent, student in frappe.get_all("Student Group Student", filters={"parent": ("in", names), "active": 1}, fields=["parent", "student"], as_list=True):
		people[parent].append(f"s:{student}")
	teachers: dict[str, list[str]] = {n: [] for n in names}
	for parent, instructor in frappe.get_all("Student Group Instructor", filters={"parent": ("in", names)}, fields=["parent", "instructor"], as_list=True):
		teachers[parent].append(f"i:{instructor}")
	return {n: hashlib.sha1("|".join(sorted(people[n]) + sorted(teachers[n])).encode()).hexdigest() for n in names}


def sync_all(force: bool = False) -> dict:
	"""Scheduled hourly (long queue), and on demand: the active classes of the current years, if Moodle is connected.
	The hourly run takes only classes whose students or lecturers changed, that failed, or that have not been synced
	for a week; force (the Integrations screen) takes every class. Each class is committed on its own."""
	s = settings()
	if not s.moodle_enabled:
		return {"skipped": True}
	client = MoodleClient.from_settings()
	years = sorted(set(frappe.get_all("Student Group", filters={"group_based_on": "Course", "disabled": 0}, pluck="academic_year")), reverse=True)[:2]
	classes = frappe.get_all(
		"Student Group",
		filters={"group_based_on": "Course", "disabled": 0, "academic_year": ("in", years or [""])},
		fields=["name", "educore_moodle_signature", "educore_moodle_synced_on", "educore_moodle_error"],
	)
	now = _signatures([c.name for c in classes])
	stale = add_days(nowdate(), -FULL_SYNC_DAYS)
	due = [
		c.name
		for c in classes
		if force
		or c.educore_moodle_error
		or not c.educore_moodle_synced_on
		or getdate(c.educore_moodle_synced_on) < getdate(stale)
		or c.educore_moodle_signature != now[c.name]
	]
	results = []
	for name in due:
		results.append(sync_class(name, client))
		if not frappe.flags.in_test:
			frappe.db.commit()  # each class on its own: a timeout later keeps what was done
	failed = [r for r in results if r.get("error")]
	summary = _("{0} classes synced, {1} failed, {2} unchanged").format(len(results) - len(failed), len(failed), len(classes) - len(due))
	frappe.db.set_single_value("Learning Platform Settings", {"last_sync_on": now_datetime(), "last_sync_result": summary})
	return {"synced": len(results) - len(failed), "failed": len(failed), "unchanged": len(classes) - len(due), "results": results}


# --- leavers ------------------------------------------------------------------------------------------


def _left_staff() -> set[str]:
	return set(
		frappe.get_all("Employee", filters={"status": ("in", ("Left", "Inactive", "Suspended"))}, pluck="name")
		+ frappe.get_all("Employee", filters={"relieving_date": ("<", nowdate())}, pluck="name")
	)


def suspend_leavers() -> dict:
	"""Scheduled daily: a student whose record is disabled, or a member of staff who has left, has their Moodle account
	suspended; one who comes back is unsuspended. Only accounts EduCore found or made (with a kept user id)."""
	s = settings()
	if not s.moodle_enabled or cint(s.get("keep_leavers_active")):
		return {"skipped": True}
	client = MoodleClient.from_settings()
	changes: list[tuple[str, str, int, int]] = []  # doctype, name, moodle id, suspended
	for r in frappe.get_all("Student", filters={"educore_moodle_user_id": (">", 0)}, fields=["name", "enabled", "educore_moodle_user_id", "educore_moodle_suspended"]):
		want = 0 if cint(r.enabled) else 1
		if want != cint(r.educore_moodle_suspended):
			changes.append(("Student", r.name, cint(r.educore_moodle_user_id), want))
	left = _left_staff()
	for r in frappe.get_all("Instructor", filters={"educore_moodle_user_id": (">", 0)}, fields=["name", "employee", "status", "educore_moodle_user_id", "educore_moodle_suspended"]):
		want = 1 if (r.employee and r.employee in left) or r.status == "Left" else 0
		if want != cint(r.educore_moodle_suspended):
			changes.append(("Instructor", r.name, cint(r.educore_moodle_user_id), want))
	done = failed = 0
	for i in range(0, len(changes), BATCH):
		chunk = changes[i : i + BATCH]
		try:
			client.call("core_user_update_users", users=[{"id": uid, "suspended": want} for _d, _n, uid, want in chunk])
		except Exception:
			frappe.log_error(title="Moodle: suspending leavers")
			failed += len(chunk)
			continue
		for doctype, name, _uid, want in chunk:
			frappe.db.set_value(doctype, name, "educore_moodle_suspended", want, update_modified=False)
		if not frappe.flags.in_test:
			frappe.db.commit()
		done += len(chunk)
	return {"changed": done, "failed": failed}


def test_connection(url: str | None = None, token: str | None = None) -> dict:
	"""Moodle's site information, to confirm the address and token work"""
	client = MoodleClient(url, token) if url and token else MoodleClient.from_settings()
	info = client.call("core_webservice_get_site_info")
	allowed = {f.get("name") for f in info.get("functions") or []}
	return {
		"site": info.get("sitename"),
		"release": info.get("release"),
		"user": info.get("username"),
		# functions the token's service does not allow: the sync or the grades would fail on them
		"missing": [f for f in FUNCTIONS if f not in allowed],
	}
