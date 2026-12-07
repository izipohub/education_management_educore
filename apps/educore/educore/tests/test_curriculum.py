"""The curriculum in versions: drafted by the faculty, recommended by the Dean, approved by the Senate (its resolution
recorded by the Registrar), followed by each intake, with each course's credits and NQF level in the version
(educore.api.v1.curriculum, educore.academics.curriculum_versions)"""

import frappe
from frappe.tests import IntegrationTestCase

from educore.academics import curriculum_versions as versions
from educore.academics.history import of_student
from educore.api.v1 import curriculum
from educore.registration import rules

PROGRAMME = "Bachelor of Computer Science"
OFFICER = "faculty-officer.fst.osh@educore.localhost"
DEAN = "dean.fst@educore.localhost"
REGISTRAR = "registrar@educore.localhost"
NEW_INTAKE = "2027"


class TestCurriculum(IntegrationTestCase):
	def setUp(self):
		if not frappe.db.exists("Program", PROGRAMME) or not frappe.db.exists("User", DEAN) or not versions.current(PROGRAMME):
			self.skipTest("run the demo setup first")
		frappe.set_user("Administrator")
		frappe.db.savepoint("curriculum_test")
		# start without the demo's draft
		for name in frappe.get_all("Curriculum Version", filters={"programme": PROGRAMME, "status": ("in", versions.OPEN)}, pluck="name"):
			frappe.delete_doc("Curriculum Version", name, ignore_permissions=True, force=True)
		self.student = frappe.db.get_value("Student", {"user": "student1.whk@educore.localhost"}, "name")
		# the faculty lays out the curriculum (an officer of the programme's own faculty)
		frappe.set_user(OFFICER)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="curriculum_test")
		for name in frappe.get_all("Curriculum Version", pluck="name"):
			frappe.clear_document_cache("Curriculum Version", name)
		frappe.clear_document_cache("Program", PROGRAMME)
		frappe.clear_document_cache("Course", "Calculus I")
		frappe.clear_document_cache("Curriculum Settings", "Curriculum Settings")
		versions.forget_rows()

	def _draft(self, change=None) -> dict:
		"""A new version from the 2027 intake, with a change to its courses, submitted"""
		data = curriculum.new_version(PROGRAMME, NEW_INTAKE, "Calculus I moved to semester 2")
		rows = [change(c) if change else c for c in data["courses"]]
		data = curriculum.save(data["version"]["name"], rows)
		return curriculum.submit(data["version"]["name"])

	def _approve(self, version: str) -> dict:
		"""The Dean recommends it, the Senate approves it"""
		frappe.set_user(DEAN)
		curriculum.approve(version)
		frappe.set_user(REGISTRAR)
		return curriculum.record_senate(version, "SEN/2026/14", "2026-11-20")

	def test_the_registrar_reads_the_curriculum_but_does_not_change_it(self):
		frappe.set_user(REGISTRAR)
		data = curriculum.programme(PROGRAMME)
		self.assertTrue(data["courses"])
		self.assertFalse(data["can_edit"] or data["can_draft"] or data["can_approve"])
		self.assertRaises(frappe.PermissionError, curriculum.new_version, PROGRAMME, NEW_INTAKE)
		self.assertRaises(frappe.PermissionError, curriculum.save, data["version"]["name"], data["courses"])

	def test_a_new_version_applies_to_new_intakes_only(self):
		before = rules.semesters(PROGRAMME, self.student)["Calculus I"]
		self.assertNotEqual(before, "Semester 2")
		data = self._draft(lambda c: {**c, "semester": "Semester 2" if c["course"] == "Calculus I" else c["semester"]})
		self.assertEqual(data["version"]["status"], versions.SUBMITTED)
		# not in force until the Dean approves it
		self.assertEqual(rules.semesters(PROGRAMME)["Calculus I"], before)
		frappe.set_user(DEAN)
		self.assertIn(data["version"]["name"], [v["name"] for v in curriculum.to_approve()])
		data = curriculum.approve(data["version"]["name"])
		# recommended to the Senate: still not in force
		self.assertEqual(data["version"]["status"], versions.RECOMMENDED)
		self.assertEqual(rules.semesters(PROGRAMME)["Calculus I"], before)
		self.assertRaises(frappe.PermissionError, curriculum.record_senate, data["version"]["name"], "SEN/2026/14", "2026-11-20")
		frappe.set_user(REGISTRAR)
		self.assertIn(data["version"]["name"], [v["name"] for v in curriculum.for_senate()])
		self.assertTrue(curriculum.programme(PROGRAMME, data["version"]["name"])["can_record_senate"])
		self.assertRaises(frappe.ValidationError, curriculum.record_senate, data["version"]["name"], " ", "2026-11-20")
		self.assertRaises(frappe.ValidationError, curriculum.record_senate, data["version"]["name"], "SEN/2026/14", "2099-01-01")
		data = curriculum.record_senate(data["version"]["name"], "SEN/2026/14", "2026-11-20")
		self.assertEqual(data["version"]["status"], versions.APPROVED)
		self.assertEqual(data["version"]["senate_reference"], "SEN/2026/14")
		# in the Senate's register of resolutions
		self.assertEqual(frappe.db.get_value("Committee Resolution", {"reference": "SEN/2026/14"}, "reference_name"), data["version"]["name"])
		# new intakes follow it, and Education's own Program Course table with them
		self.assertEqual(rules.semesters(PROGRAMME)["Calculus I"], "Semester 2")
		program_course = next(r for r in frappe.get_doc("Program", PROGRAMME).courses if r.course == "Calculus I")
		self.assertEqual(program_course.educore_semester, "Semester 2")
		# a 2026 student keeps the curriculum of their intake
		self.assertEqual(rules.semesters(PROGRAMME, self.student)["Calculus I"], before)

	def test_the_dean_does_not_approve_their_own_draft(self):
		frappe.set_user(DEAN)
		data = self._draft()
		self.assertFalse(data["can_approve"])
		self.assertRaises(frappe.PermissionError, curriculum.approve, data["version"]["name"])

	def test_the_faculty_does_not_approve(self):
		data = self._draft()
		self.assertRaises(frappe.PermissionError, curriculum.approve, data["version"]["name"])

	def test_an_intake_already_registered_keeps_its_version(self):
		# 2026 students are registered on the current version: a new one cannot start from 2026
		self.assertRaises(frappe.ValidationError, curriculum.new_version, PROGRAMME, "2026")

	def test_the_dean_returns_a_draft_with_the_reason(self):
		data = self._draft()
		frappe.set_user(DEAN)
		self.assertRaises(frappe.ValidationError, curriculum.return_version, data["version"]["name"], " ")
		data = curriculum.return_version(data["version"]["name"], "Keep Calculus I in semester 1 until the timetable is agreed")
		self.assertEqual(data["version"]["status"], versions.RETURNED)
		frappe.set_user(OFFICER)
		self.assertIn(data["version"]["name"], [v["name"] for v in curriculum.returned()])
		data = curriculum.programme(PROGRAMME, data["version"]["name"])
		self.assertTrue(data["can_edit"])
		curriculum.submit(data["version"]["name"])

	def test_one_draft_at_a_time(self):
		self._draft()
		self.assertRaises(frappe.ValidationError, curriculum.new_version, PROGRAMME, NEW_INTAKE)

	def test_a_discarded_draft_is_kept_out_of_the_picker(self):
		data = curriculum.new_version(PROGRAMME, NEW_INTAKE, "Tried an elective")
		draft = data["version"]["name"]
		data = curriculum.discard(draft)
		self.assertEqual(frappe.db.get_value("Curriculum Version", draft, "status"), versions.DISCARDED)
		self.assertNotIn(draft, [v["name"] for v in data["versions"]])
		# a new draft takes the next number
		number = frappe.db.get_value("Curriculum Version", draft, "version_no")
		self.assertEqual(curriculum.new_version(PROGRAMME, NEW_INTAKE)["version"]["number"], number + 1)

	def test_a_year_or_semester_that_does_not_exist_is_refused(self):
		data = curriculum.new_version(PROGRAMME, NEW_INTAKE)
		version = data["version"]["name"]
		rows = [{"course": c["course"], "year": c["year"], "semester": c["semester"], "required": True} for c in data["courses"]]
		rows[0]["semester"] = "Semester 3"
		self.assertRaises(frappe.ValidationError, curriculum.save, version, rows)
		rows[0]["semester"], rows[0]["year"] = "Year", 9
		self.assertRaises(frappe.ValidationError, curriculum.save, version, rows)
		rows[0]["year"] = 1
		self.assertRaises(frappe.ValidationError, curriculum.save, version, rows + [rows[0]])

	def test_an_approved_version_is_not_changed(self):
		current = versions.current(PROGRAMME)
		self.assertRaises(frappe.ValidationError, curriculum.save, current, rules.curriculum(PROGRAMME))

	def test_prerequisites_without_circles(self):
		data = curriculum.new_version(PROGRAMME, NEW_INTAKE)
		version = data["version"]["name"]
		needs = {c["course"]: c["prerequisites"] for c in data["courses"]}
		self.assertIn("Programming Fundamentals", needs["Databases"])
		rows = [{**c, "prerequisites": ["Databases"] if c["course"] == "Programming Fundamentals" else c["prerequisites"]} for c in data["courses"]]
		self.assertRaises(frappe.ValidationError, curriculum.save, version, rows)  # Databases already needs it
		rows = [{**c, "prerequisites": [c["course"]] if c["course"] == "Computer Systems" else c["prerequisites"]} for c in data["courses"]]
		self.assertRaises(frappe.ValidationError, curriculum.save, version, rows)  # its own prerequisite

	def test_prerequisites_are_set_on_the_course_when_approved(self):
		data = self._draft(lambda c: {**c, "prerequisites": ["Programming Fundamentals"] if c["course"] == "Computer Systems" else c["prerequisites"]})
		self.assertEqual(rules.prerequisites("Computer Systems"), [])
		self._approve(data["version"]["name"])
		self.assertEqual(rules.prerequisites("Computer Systems"), ["Programming Fundamentals"])

	def test_the_registrar_moves_one_student_to_a_newer_version(self):
		old = versions.for_student(self.student, PROGRAMME)
		data = self._draft(lambda c: {**c, "semester": "Semester 2" if c["course"] == "Calculus I" else c["semester"]})
		new = data["version"]["name"]
		self._approve(new)
		self.assertEqual(versions.for_student(self.student, PROGRAMME), old)
		frappe.set_user(OFFICER)
		self.assertRaises(frappe.PermissionError, curriculum.move_student, self.student, new, "Returned after an interruption")
		frappe.set_user(REGISTRAR)
		state = curriculum.student_version(self.student)
		self.assertEqual(state["version"], old)
		self.assertEqual([v["name"] for v in state["newer"]], [new])
		self.assertRaises(frappe.ValidationError, curriculum.move_student, self.student, new, "")
		state = curriculum.move_student(self.student, new, "Returned after an interruption")
		self.assertEqual(state["version"], new)
		self.assertEqual(rules.semesters(PROGRAMME, self.student)["Calculus I"], "Semester 2")
		self.assertTrue(any(e["event"].startswith("Moved to curriculum") for e in of_student(self.student)))
		# never back to an older one
		self.assertRaises(frappe.ValidationError, curriculum.move_student, self.student, old, "By mistake")

	def test_students_do_not_read_or_change_the_curriculum(self):
		frappe.set_user("student1.whk@educore.localhost")
		self.assertRaises(frappe.PermissionError, curriculum.programmes)
		self.assertRaises(frappe.PermissionError, curriculum.new_version, PROGRAMME, NEW_INTAKE)

	def test_examinations_and_timetabling_read_it_only(self):
		for login in ("examinations-officer", "timetable-officer"):
			if not frappe.db.exists("User", f"{login}@educore.localhost"):
				continue
			frappe.set_user(f"{login}@educore.localhost")
			data = curriculum.programme(PROGRAMME)
			self.assertFalse(data["can_edit"] or data["can_draft"])
			self.assertRaises(frappe.PermissionError, curriculum.new_version, PROGRAMME, NEW_INTAKE)

	def test_without_the_senate_the_deans_approval_is_final(self):
		frappe.set_user(OFFICER)
		self.assertRaises(frappe.PermissionError, curriculum.save_settings, False, "Senate")
		frappe.set_user(REGISTRAR)
		self.assertRaises(frappe.ValidationError, curriculum.save_settings, False, " ")
		self.assertRaises(frappe.ValidationError, curriculum.save_settings, False, "Academic Board")  # not a committee
		curriculum.save_settings(False, "Senate")
		frappe.set_user(OFFICER)
		data = self._draft()
		frappe.set_user(DEAN)
		data = curriculum.approve(data["version"]["name"])
		self.assertEqual(data["version"]["status"], versions.APPROVED)

	def test_the_senate_refers_a_version_back(self):
		data = self._draft()
		frappe.set_user(DEAN)
		curriculum.approve(data["version"]["name"])
		# the Dean has recommended it: returning it now is the Registrar's, for the Senate
		self.assertRaises(frappe.PermissionError, curriculum.return_version, data["version"]["name"], "Senate asked for changes")
		frappe.set_user(REGISTRAR)
		data = curriculum.return_version(data["version"]["name"], "Senate asked for a second statistics course")
		self.assertEqual(data["version"]["status"], versions.RETURNED)

	def test_credits_change_with_a_new_version_only(self):
		before = rules.credits("Calculus I", self.student)
		changed = before + 4
		data = self._draft(lambda c: {**c, "credits": changed, "nqf_level": 6} if c["course"] == "Calculus I" else c)
		row = next(c for c in data["courses"] if c["course"] == "Calculus I")
		self.assertEqual((row["credits"], row["nqf_level"]), (changed, 6))
		# a draft changes nothing
		self.assertEqual(frappe.db.get_value("Course", "Calculus I", "educore_credits"), before)
		self._approve(data["version"]["name"])
		# new intakes, and the catalogue, have the new credits; a 2026 student keeps theirs
		self.assertEqual(next(c for c in rules.curriculum(PROGRAMME) if c["course"] == "Calculus I")["credits"], changed)
		self.assertEqual(frappe.db.get_value("Course", "Calculus I", "educore_credits"), changed)
		self.assertEqual(rules.credits("Calculus I", self.student), before)
		self.assertEqual(rules.credits("Calculus I", self.student, PROGRAMME), before)

	def test_credits_and_levels_are_checked(self):
		data = curriculum.new_version(PROGRAMME, NEW_INTAKE)
		version = data["version"]["name"]
		bad = [{**c, "credits": -1} if c["course"] == "Calculus I" else c for c in data["courses"]]
		self.assertRaises(frappe.ValidationError, curriculum.save, version, bad)
		bad = [{**c, "nqf_level": 11} if c["course"] == "Calculus I" else c for c in data["courses"]]
		self.assertRaises(frappe.ValidationError, curriculum.save, version, bad)

	def test_programmes_and_courses_are_read_only_outside_the_screens(self):
		"""The desk and REST API give officers no way round the approvals"""
		for login in (OFFICER, DEAN, REGISTRAR):
			frappe.set_user(login)
			for doctype, name in (("Program", PROGRAMME), ("Course", "Calculus I")):
				self.assertFalse(frappe.has_permission(doctype, "write", name), f"{login} may write {doctype}")
