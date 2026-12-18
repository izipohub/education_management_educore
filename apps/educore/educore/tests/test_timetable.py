"""Timetables (educore.academics.timetable, educore.api.v1.timetable): no room, lecturer or student in two places at
once; each campus its own; everyone's own week"""

import frappe
from frappe.tests import IntegrationTestCase

from educore.academics import timetable
from educore.api.v1 import timetable as api

OFFICER_WHK = "timetable-officer.whk@educore.localhost"
OFFICER_OSH = "timetable-officer.osh@educore.localhost"
STUDENT = "student1.whk@educore.localhost"


def _slot(**values):
	return frappe.get_doc({"doctype": "Timetable Slot", "kind": "Lecture", **values})


class TestTimetable(IntegrationTestCase):
	def setUp(self):
		self.slot = frappe.db.get_value(
			"Timetable Slot", {"campus": "Windhoek Campus"}, ["name", "student_group", "semester", "day", "start_time", "end_time", "room"], as_dict=True
		)
		if not self.slot or not frappe.db.exists("User", OFFICER_WHK):
			self.skipTest("run the demo setup first")
		frappe.db.savepoint("timetable_test")
		frappe.set_user("Administrator")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="timetable_test")

	def _same_time(self, group: str, room: str):
		s = self.slot
		return _slot(student_group=group, semester=s.semester, day=s.day, start_time=s.start_time, end_time=s.end_time, room=room)

	def _other_groups(self) -> list[str]:
		return frappe.get_all(
			"Student Group",
			filters={"campus": "Windhoek Campus", "academic_year": "2026", "name": ("!=", self.slot.student_group), "group_based_on": "Course"},
			pluck="name",
		)

	def _free_room(self) -> str:
		return frappe.get_all("Room", filters={"campus": "Windhoek Campus", "name": ("!=", self.slot.room)}, pluck="name")[0]

	def test_a_room_is_not_booked_twice(self):
		group = next(g for g in self._other_groups() if not (timetable.students(g) & timetable.students(self.slot.student_group)))
		with self.assertRaises(frappe.ValidationError) as caught:
			self._same_time(group, self.slot.room).insert()
		self.assertIn("is booked for", str(caught.exception))

	def test_a_student_is_not_in_two_classes_at_once(self):
		mine = timetable.students(self.slot.student_group)
		group = next((g for g in self._other_groups() if timetable.students(g) & mine), None)
		if not group:
			self.skipTest("no two classes share a student")
		with self.assertRaises(frappe.ValidationError) as caught:
			self._same_time(group, self._free_room()).insert()
		self.assertIn("also in", str(caught.exception))

	def test_a_lecturer_does_not_teach_two_classes_at_once(self):
		group = next(g for g in self._other_groups() if not (timetable.students(g) & timetable.students(self.slot.student_group)))
		instructor = (timetable.lecturers(self.slot.student_group) or [None])[0]
		if not instructor:
			self.skipTest("the class has no lecturer")
		doc = frappe.get_doc("Student Group", group)
		doc.set("instructors", [{"instructor": instructor}])
		doc.save(ignore_permissions=True)
		with self.assertRaises(frappe.ValidationError) as caught:
			self._same_time(group, self._free_room()).insert()
		self.assertIn("teaches", str(caught.exception))

	def test_the_hours_and_the_room_must_make_sense(self):
		s = self.slot
		other_campus_room = frappe.get_all("Room", filters={"campus": ("!=", "Windhoek Campus")}, pluck="name")[0]
		bad = [
			dict(start_time="10:00", end_time="09:00", room=s.room),
			dict(start_time="06:00", end_time="08:00", room=s.room),
			dict(start_time="19:00", end_time="20:00", room=other_campus_room),
		]
		for values in bad:
			self.assertRaises(frappe.ValidationError, _slot(student_group=s.student_group, semester=s.semester, day="Saturday", **values).insert)

	def test_the_officer_places_a_class_on_their_campus_and_is_warned_of_a_small_room(self):
		s = self.slot
		group = frappe.get_doc("Student Group", s.student_group)
		if len(timetable.students(s.student_group)) < 2:  # a class of two at least, so one seat is too few
			extra = frappe.get_all("Student", filters={"name": ("not in", list(timetable.students(s.student_group)) or [""])}, fields=["name", "student_name"], limit=1)[0]
			group.append("students", {"student": extra.name, "student_name": extra.student_name, "active": 1})
			group.flags.ignore_validate = True
			group.save(ignore_permissions=True)
		frappe.set_user(OFFICER_WHK)
		small = api.save_room({"room_name": "Seminar Room", "room_type": "Lecture room", "seating_capacity": 1, "campus": "Windhoek Campus"})
		room = next(r["name"] for r in small if r["room_name"] == "Seminar Room")
		result = api.save_slot({"student_group": s.student_group, "semester": s.semester, "day": "Saturday", "start_time": "09:00", "end_time": "10:00", "room": room})
		self.assertTrue(any("Seminar Room has 1 seats" in w for w in result["warnings"]))
		self.assertTrue(any(x["day"] == "Saturday" for x in result["page"]["slots"]))

		frappe.set_user(OFFICER_OSH)
		self.assertNotIn("Windhoek Campus", api.page()["campuses"])
		self.assertRaises(
			frappe.PermissionError, api.save_slot, {"student_group": s.student_group, "semester": s.semester, "day": "Saturday", "start_time": "11:00", "end_time": "12:00", "room": room}
		)
		frappe.set_user("registrar@educore.localhost")
		self.assertTrue(api.page()["slots"] is not None)
		self.assertRaises(frappe.PermissionError, api.delete_slot, s.name)

	def test_a_student_sees_their_own_week(self):
		frappe.set_user(STUDENT)
		week = api.mine()
		student = frappe.db.get_value("Student", {"user": STUDENT})
		groups = set(frappe.get_all("Student Group Student", filters={"student": student}, pluck="parent"))
		self.assertTrue(all(s["student_group"] in groups for s in week["slots"]))
		self.assertEqual(week["semester"], timetable.current_semester()[1])

	def test_between_semesters_the_one_just_ended_or_the_next_once_set(self):
		from unittest.mock import patch

		terms = frappe.get_all("Academic Term", filters={"term_name": ("in", timetable.SEMESTERS)}, fields=["academic_year", "term_name", "term_start_date", "term_end_date"], order_by="term_start_date asc")
		gaps = [(a, b) for a, b in zip(terms, terms[1:]) if frappe.utils.add_days(a.term_end_date, 1) < b.term_start_date]
		if not gaps:
			self.skipTest("no holiday between two semesters")
		ended, upcoming = gaps[0]
		holiday = str(frappe.utils.add_days(ended.term_end_date, 1))
		frappe.set_user("Administrator")
		frappe.db.savepoint("between_semesters")
		try:
			with patch("frappe.utils.nowdate", return_value=holiday):
				frappe.db.delete("Timetable Slot", {"academic_year": upcoming.academic_year, "semester": upcoming.term_name})
				self.assertEqual(timetable.current_semester(), (ended.academic_year, ended.term_name))
				slot = frappe.get_all("Timetable Slot", fields=["*"], limit=1)
				if slot:
					frappe.get_doc({**slot[0], "doctype": "Timetable Slot", "name": None, "academic_year": upcoming.academic_year, "semester": upcoming.term_name}).db_insert()
					self.assertEqual(timetable.current_semester(), (upcoming.academic_year, upcoming.term_name))
		finally:
			frappe.db.rollback(save_point="between_semesters")

	# --- clashes between courses, the cohort's core modules, moves during the semester ----------------------

	def _apart(self, count: int = 2, pairs=None) -> list[str]:
		"""Classes on the campus with no student or lecturer in common, each with a different course"""
		chosen: list[str] = []
		for group in pairs or self._other_groups():
			course = frappe.db.get_value("Student Group", group, "course")
			if any(frappe.db.get_value("Student Group", g, "course") == course for g in chosen):
				continue
			if any(timetable.students(g) & timetable.students(group) or set(timetable.lecturers(g)) & set(timetable.lecturers(group)) for g in chosen):
				continue
			chosen.append(group)
			if len(chosen) == count:
				return chosen
		return chosen

	def _saturday_rooms(self) -> list[str]:
		busy = set(frappe.get_all("Timetable Slot", filters={"campus": "Windhoek Campus", "day": "Saturday"}, pluck="room"))
		return [r for r in frappe.get_all("Room", filters={"campus": "Windhoek Campus", "educore_disabled": 0}, pluck="name") if r not in busy]

	def test_chosen_courses_that_meet_at_once_are_shown_or_refused(self):
		from educore.registration import rules

		frappe.db.set_single_value("Institution Settings", "timetable_cohort_clashes", 0)
		groups, rooms = self._apart(), self._saturday_rooms()
		if len(groups) < 2 or len(rooms) < 2:
			self.skipTest("no two classes apart, or no free rooms")
		for group, room in zip(groups, rooms):
			_slot(student_group=group, semester=self.slot.semester, day="Saturday", start_time="13:00", end_time="14:00", room=room).insert()
		courses = [frappe.db.get_value("Student Group", g, "course") for g in groups]
		found = timetable.between_courses(courses, "Windhoek Campus", "2026")
		self.assertTrue(any("Saturday, 13:00–14:00" in f for f in found), found)

		frappe.db.set_single_value("Institution Settings", "registration_clash_rule", rules.CLASH_WARN)
		self.assertEqual(rules.check_timetable("Windhoek Campus", "2026", courses), found)
		frappe.db.set_single_value("Institution Settings", "registration_clash_rule", rules.CLASH_REFUSE)
		self.assertRaises(frappe.ValidationError, rules.check_timetable, "Windhoek Campus", "2026", courses)
		frappe.db.set_single_value("Institution Settings", "registration_clash_rule", rules.CLASH_IGNORE)
		self.assertEqual(rules.check_timetable("Windhoek Campus", "2026", courses), [])
		self.assertEqual(timetable.between_courses(courses[:1], "Windhoek Campus", "2026"), [])

	def test_a_cohorts_core_modules_are_kept_apart_before_anyone_registers(self):
		rows = frappe.db.sql(
			"""select a.course, b.course from `tabProgram Course` a
			join `tabProgram Course` b on b.parent = a.parent and b.parenttype = 'Program' and b.course > a.course
				and b.required = 1 and ifnull(b.educore_year, 1) = ifnull(a.educore_year, 1)
			where a.parenttype = 'Program' and a.required = 1"""
		)
		rooms = self._saturday_rooms()
		pair = None
		for first, second in rows:
			groups = [
				frappe.db.get_value("Student Group", {"course": c, "campus": "Windhoek Campus", "academic_year": "2026", "group_based_on": "Course"})
				for c in (first, second)
			]
			if all(groups) and len(self._apart(2, groups)) == 2:
				pair = groups
				break
		if not pair or len(rooms) < 2:
			self.skipTest("no two core modules of a year with classes apart")
		frappe.db.set_single_value("Institution Settings", "timetable_cohort_clashes", 1)
		_slot(student_group=pair[0], semester=self.slot.semester, day="Saturday", start_time="15:00", end_time="16:00", room=rooms[0]).insert()
		second = _slot(student_group=pair[1], semester=self.slot.semester, day="Saturday", start_time="15:00", end_time="16:00", room=rooms[1])
		with self.assertRaises(frappe.ValidationError) as caught:
			second.insert()
		self.assertIn("core modules", str(caught.exception))
		frappe.db.set_single_value("Institution Settings", "timetable_cohort_clashes", 0)
		second.insert()

	def test_a_class_that_moves_during_the_semester_is_told(self):
		from unittest.mock import patch

		s = self.slot
		rooms = self._saturday_rooms()
		if not rooms:
			self.skipTest("no free room on Saturday")
		before = timetable.snapshot(frappe.get_doc("Timetable Slot", s.name))
		self.assertIsNone(timetable.change_note(before, dict(before)))
		frappe.db.set_single_value("Institution Settings", "timetable_tell_changes", 1)
		frappe.set_user(OFFICER_WHK)
		with patch("educore.academics.timetable.semester_running", return_value=True):
			api.save_slot({"name": s.name, "day": "Saturday", "start_time": "17:00", "end_time": "18:00", "room": rooms[0]})
		frappe.set_user("Administrator")
		self.assertTrue(
			frappe.db.exists("Comment", {"reference_doctype": "Student Group", "reference_name": s.student_group, "content": ("like", "%moves to Saturday%")})
		)
		# outside the semester, or with the setting off, nothing is said
		frappe.set_user(OFFICER_WHK)
		with patch("educore.academics.timetable.semester_running", return_value=False):
			api.save_slot({"name": s.name, "start_time": "18:00", "end_time": "19:00"})
		frappe.set_user("Administrator")
		self.assertFalse(frappe.db.exists("Comment", {"reference_name": s.student_group, "content": ("like", "%18:00–19:00%")}))
