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

	def test_odd_and_even_weeks_do_not_clash_and_the_university_sets_days_and_room_kinds(self):
		from educore.institution import rules

		s = self.slot
		frappe.db.set_value("Timetable Slot", s.name, "weeks", "odd")

		def free_in_even_weeks(g):
			# a class with nobody already busy at that hour, so only the room is shared
			doc = self._same_time(g, s.room).update({"weeks": "even"})
			doc.academic_year = frappe.db.get_value("Student Group", g, "academic_year")
			return not timetable.clashes(doc)

		group = next((g for g in self._other_groups() if free_in_even_weeks(g)), None)
		if not group:
			self.skipTest("no class is free at that hour")
		# the same room at the same time, in the even weeks
		self._same_time(group, s.room).update({"weeks": "even"}).insert()
		self.assertRaises(frappe.ValidationError, self._same_time(group, s.room).update({"weeks": "1-3"}).insert)  # week 1 and 3 are odd
		self.assertRaises(frappe.ValidationError, self._same_time(group, self._free_room()).update({"weeks": "1, x"}).insert)
		self.assertEqual(timetable.weeks_of("1-3, 7"), {1, 2, 3, 7})
		# Sunday only where the university holds classes then
		sunday = _slot(student_group=group, semester=s.semester, day="Sunday", start_time="10:00", end_time="11:00", room=self._free_room())
		self.assertRaises(frappe.ValidationError, sunday.insert)
		frappe.db.set_single_value(rules.DOCTYPE, "teaching_days", "Sunday, Monday, Tuesday, Wednesday, Thursday")
		self.assertEqual(timetable.teaching_days()[0], "Monday")  # week order
		sunday.insert()
		# a semester not on the calendar is refused
		self.assertRaises(frappe.ValidationError, _slot(student_group=group, semester="Trimester 9", day="Monday", start_time="10:00", end_time="11:00", room=self._free_room()).insert)
		# a practical in a lecture room: refused where the university says so
		lecture_room = frappe.db.get_value("Room", {"campus": "Windhoek Campus", "educore_room_type": "Lecture room", "name": ("!=", s.room)})
		if lecture_room:
			frappe.db.set_single_value(rules.DOCTYPE, "room_type_check", "Refuse")
			practical = _slot(student_group=group, semester=s.semester, day="Monday", start_time="07:00", end_time="08:00", room=lecture_room)
			practical.kind = "Practical"
			with self.assertRaises(frappe.ValidationError) as caught:
				practical.insert()
			self.assertIn("needs a", str(caught.exception))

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

		terms = frappe.get_all("Academic Term", fields=["academic_year", "term_name", "term_start_date", "term_end_date"], order_by="term_start_date asc")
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
