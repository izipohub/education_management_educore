"""The curriculum in versions: drafted by the faculty, approved by the Dean, followed by each intake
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

	def _draft(self, change=None) -> dict:
		"""A new version from the 2027 intake, with a change to its courses, submitted"""
		data = curriculum.new_version(PROGRAMME, NEW_INTAKE, "Calculus I moved to semester 2")
		rows = [change(c) if change else c for c in data["courses"]]
		data = curriculum.save(data["version"]["name"], rows)
		return curriculum.submit(data["version"]["name"])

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
		self.assertEqual(data["version"]["status"], versions.APPROVED)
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
		frappe.set_user(DEAN)
		curriculum.approve(data["version"]["name"])
		self.assertEqual(rules.prerequisites("Computer Systems"), ["Programming Fundamentals"])

	def test_the_registrar_moves_one_student_to_a_newer_version(self):
		old = versions.for_student(self.student, PROGRAMME)
		data = self._draft(lambda c: {**c, "semester": "Semester 2" if c["course"] == "Calculus I" else c["semester"]})
		new = data["version"]["name"]
		frappe.set_user(DEAN)
		curriculum.approve(new)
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
