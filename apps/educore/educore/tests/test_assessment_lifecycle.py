"""The assessment lifecycle as any university sets it: rounding, a module's own scheme and the examination
sub-minimum, the CA closed and admission decided before the examination, mark sheets that follow the class list,
a supplementary after a special examination, changes to published results and the completions they touch
(educore.academics.results, educore.academics.amendments, educore.academics.ca_deadline,
educore.academics.graduation, educore.api.v1.examinations, educore.api.v1.result_amendments)"""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from educore.academics import ca_deadline, exam_timetable, graduation, notify, results
from educore.api.v1 import examinations as api
from educore.api.v1 import result_amendments as amendments_api
from educore.registration import rules as registration_rules
from educore.tests.utils import no_ca_deadline

CLASS = "CMP1511 WHK 2026"
LECTURER = "lecturer.comp.whk@educore.localhost"
MODERATOR = "dean.fst@educore.localhost"
EXAMS = "examinations-officer.whk@educore.localhost"
REGISTRAR = "registrar@educore.localhost"
SETTINGS = ("rounding", "exam_subminimum", "supplementary_after_special", "attendance_bars_exam", "remark_days", "ca_close_days", "supp_moderation")


def _as(user):
	frappe.set_user(user)


class TestAssessmentLifecycle(IntegrationTestCase):
	def setUp(self):
		if not frappe.db.exists("Student Group", CLASS) or not frappe.db.exists("User", EXAMS):
			self.skipTest("run the demo setup first")
		frappe.set_user("Administrator")
		results.ensure_defaults()
		no_ca_deadline(self)
		if frappe.db.exists("Mark Sheet", CLASS):
			frappe.delete_doc("Mark Sheet", CLASS, force=True, ignore_permissions=True)
		frappe.db.delete("Result Amendment", {"student_group": CLASS})
		self.addCleanup(frappe.set_user, "Administrator")
		self.sent = []
		patcher = patch.object(notify, "_deliver", lambda recipient, subject, body, doc, formal=False: self.sent.append((recipient, subject)))
		patcher.start()
		self.addCleanup(patcher.stop)
		frappe.db.set_single_value("Registration Settings", "notify_students", 1)
		frappe.clear_document_cache("Registration Settings", "Registration Settings")
		# the university's settings and the module's scheme as they were
		before = {f: frappe.db.get_single_value("Examination Settings", f) for f in SETTINGS}
		self.addCleanup(self._restore, before)
		self.course = frappe.db.get_value("Student Group", CLASS, "course")
		scheme = frappe.db.get_value("Course", self.course, ["educore_own_scheme", "educore_ca_weight", "educore_exam_admission_ca", "educore_exam_subminimum"], as_dict=True)
		self.addCleanup(frappe.db.set_value, "Course", self.course, scheme)

	def _restore(self, before):
		for field, value in before.items():
			frappe.db.set_single_value("Examination Settings", field, value)
		frappe.clear_document_cache("Examination Settings", "Examination Settings")

	def _setting(self, **values):
		for field, value in values.items():
			frappe.db.set_single_value("Examination Settings", field, value)
		frappe.clear_document_cache("Examination Settings", "Examination Settings")

	def _marks(self, ca, exam, **extra):
		sheet = api.my_sheet(CLASS)
		return [{"student": e["student"], "ca_mark": ca, "exam_mark": exam, **extra} for e in sheet["entries"]]

	def _publish(self, ca, exam, **extra):
		_as(LECTURER)
		api.save_marks(CLASS, self._marks(ca, exam, **extra))
		api.submit(CLASS)
		_as(MODERATOR)
		api.moderate(CLASS)
		_as(EXAMS)
		api.approve(CLASS, "Board")
		api.publish([CLASS])

	# --- rounding and the rules -----------------------------------------------------------------------

	def test_a_final_mark_is_rounded_as_the_university_rounds(self):
		bands = [("C", 50), ("D", 40), ("E", 0)]
		cases = {"Half up": (45, "Supplementary"), "Half to even": (44, "Fail"), "One decimal": (44.5, "Fail")}
		for rounding, expected in cases.items():
			e = frappe._dict(ca_mark=49, exam_mark=40, absent=0)  # 44.5
			results.work_out(e, frappe._dict(ca_weight=50, exam_admission_ca=40, pass_mark=50, supplementary_from=45, rounding=rounding), bands)
			self.assertEqual((e.final_mark, e.result), expected, rounding)
		# the default is half up
		self.assertEqual(results.DEFAULTS["rounding"], "Half up")

	def test_the_examination_sub_minimum_and_a_modules_own_weights(self):
		bands = [("C", 50), ("D", 40), ("E", 0)]
		rules = frappe._dict(ca_weight=50, exam_admission_ca=40, pass_mark=50, supplementary_from=45)
		strong_ca = frappe._dict(ca_mark=100, exam_mark=30, absent=0)  # 65, but the examination is weak
		results.work_out(strong_ca, rules, bands)
		self.assertEqual(strong_ca.result, "Pass")  # no sub-minimum: the CA carries it
		results.work_out(strong_ca, frappe._dict(rules, exam_subminimum=40), bands)
		self.assertEqual((strong_ca.final_mark, strong_ca.result), (49, "Supplementary"))
		ca_only = frappe._dict(ca_mark=47, absent=0)
		results.work_out(ca_only, frappe._dict(rules, ca_weight=100), bands)
		self.assertEqual((ca_only.final_mark, ca_only.result), (47, "Fail"))  # no examination, no supplementary band
		exam_only = frappe._dict(ca_mark=None, exam_mark=62, absent=0)
		results.work_out(exam_only, frappe._dict(rules, ca_weight=0), bands)
		self.assertEqual((exam_only.final_mark, exam_only.result), (62, "Pass"))  # no CA, no admission

	def test_the_faculty_sets_a_modules_scheme_and_the_sheet_follows_it_while_with_the_lecturer(self):
		_as(LECTURER)
		self.assertRaises(frappe.PermissionError, api.save_course_scheme, self.course, 1, 30, 0, 40)
		api.my_sheet(CLASS)
		_as(MODERATOR)  # the faculty's dean
		self.assertRaises(frappe.ValidationError, api.save_course_scheme, self.course, 1, 130, 0, 0)
		schemes = api.save_course_scheme(self.course, 1, 30, 0, 40)
		row = next(c for c in schemes["courses"] if c["course"] == self.course)
		self.assertEqual((row["own"], row["ca_weight"], row["exam_subminimum"]), (True, 30, 40))
		_as(LECTURER)
		sheet = api.save_marks(CLASS, self._marks(90, 35))
		self.assertTrue(sheet["rules"]["own_scheme"])
		self.assertEqual(sheet["rules"]["ca_weight"], 30)
		# 90 x 30% + 35 x 70% = 51.5, but the examination is below the module's sub-minimum of 40
		self.assertEqual((sheet["entries"][0]["final_mark"], sheet["entries"][0]["result"]), (49, "Supplementary"))
		_as(MODERATOR)
		api.save_course_scheme(self.course, 0)
		_as(LECTURER)
		sheet = api.my_sheet(CLASS)
		self.assertFalse(sheet["rules"]["own_scheme"])
		self.assertEqual(sheet["entries"][0]["final_mark"], 63)  # 90 x 50% + 35 x 50% = 62.5, half up

	# --- the CA closed before the examination ---------------------------------------------------------

	def test_the_ca_closes_before_the_examination_and_decides_who_writes_it(self):
		_as(LECTURER)
		sheet = api.my_sheet(CLASS)
		first, rest = sheet["entries"][0]["student"], [e["student"] for e in sheet["entries"][1:]]
		self.assertRaises(frappe.ValidationError, api.close_ca, CLASS)  # CA still missing
		api.save_marks(CLASS, [{"student": e["student"], "ca_mark": 30 if e["student"] == first else 60, "exam_mark": None} for e in sheet["entries"]])
		closed = api.close_ca(CLASS)
		self.assertTrue(closed["ca_closed"])
		barred = next(e for e in closed["entries"] if e["student"] == first)
		self.assertEqual((barred["admission"], barred["result"]), ("Not admitted", "Not admitted"))
		self.assertIn("Examination admission: " + self.course, [s for _r, s in self.sent])
		# the main examination's sitters are those admitted
		self.assertEqual(exam_timetable.sitters(CLASS, exam_timetable.MAIN), set(rest))
		# the CA stays as it is once closed
		api.save_marks(CLASS, [{"student": first, "ca_mark": 70, "exam_mark": None}])
		self.assertEqual(next(e for e in api.my_sheet(CLASS)["entries"] if e["student"] == first)["ca_mark"], 30)
		self.assertRaises(frappe.PermissionError, api.reopen_ca, CLASS, "A score was wrong")  # the department reopens it
		_as(MODERATOR)
		self.assertTrue(api.sheet(CLASS)["can_reopen_ca"])
		self.assertRaises(frappe.ValidationError, api.reopen_ca, CLASS, "")
		reopened = api.reopen_ca(CLASS, "A score was wrong")
		self.assertFalse(reopened["ca_closed"])
		self.assertEqual(exam_timetable.sitters(CLASS, exam_timetable.MAIN), {first, *rest})

	def _exam_on(self, day):
		"""The class's main examination paper moved to this day (made if the demo timetable has none)"""
		frappe.set_user("Administrator")
		paper = frappe.db.sql(
			"""select p.name, p.exam_date from `tabExamination Paper` p join `tabExamination Session` s on s.name = p.session
			where p.student_group = %s and s.kind = 'Main' limit 1""",
			CLASS,
			as_dict=True,
		)
		if paper:
			frappe.db.set_value("Examination Paper", paper[0].name, "exam_date", day)
			self.addCleanup(frappe.db.set_value, "Examination Paper", paper[0].name, "exam_date", paper[0].exam_date)
			return
		session = frappe.get_doc(
			{"doctype": "Examination Session", "session_name": "CA deadline test", "academic_year": "2026", "semester": "Semester 2", "kind": "Main", "starts_on": day, "ends_on": day}
		)
		session.flags.ignore_validate = True
		session.insert(ignore_permissions=True, ignore_mandatory=True)
		doc = frappe.get_doc({"doctype": "Examination Paper", "session": session.name, "student_group": CLASS, "exam_date": day, "start_time": "09:00", "end_time": "12:00"})
		doc.flags.ignore_validate = True
		doc.insert(ignore_permissions=True, ignore_mandatory=True)
		self.addCleanup(frappe.delete_doc, "Examination Session", session.name, force=True, ignore_permissions=True)
		self.addCleanup(frappe.delete_doc, "Examination Paper", doc.name, force=True, ignore_permissions=True)

	def test_the_ca_closes_by_itself_before_the_examination(self):
		self._setting(ca_close_days=3)
		self._exam_on(frappe.utils.add_days(frappe.utils.today(), 2))
		_as(LECTURER)
		sheet = api.my_sheet(CLASS)
		self.assertTrue(sheet["exam_day"])
		first = sheet["entries"][0]["student"]
		api.save_marks(CLASS, [{"student": e["student"], "ca_mark": 30 if e["student"] == first else None, "exam_mark": None} for e in sheet["entries"]])
		frappe.set_user("Administrator")
		# marks still missing: the lecturers are reminded, and the CA stays open
		if len(sheet["entries"]) > 1:
			self.assertEqual(ca_deadline.close_due_ca(), {"closed": [], "reminded": [CLASS]})
			self.assertFalse(frappe.db.get_value("Mark Sheet", CLASS, "ca_closed"))
		_as(LECTURER)
		api.save_marks(CLASS, [{"student": e["student"], "ca_mark": 30 if e["student"] == first else 60, "exam_mark": None} for e in sheet["entries"]])
		frappe.set_user("Administrator")
		self.assertEqual(ca_deadline.close_due_ca()["closed"], [CLASS])
		self.assertTrue(frappe.db.get_value("Mark Sheet", CLASS, "ca_closed"))
		self.assertNotIn(first, exam_timetable.sitters(CLASS, exam_timetable.MAIN))
		self.assertIn("Examination admission: " + self.course, [s for _r, s in self.sent])
		self.assertEqual(ca_deadline.close_due_ca()["closed"], [])  # once

	def test_examination_marks_wait_for_the_ca_once_the_examination_has_come(self):
		self._setting(ca_close_days=3)
		self._exam_on(frappe.utils.add_days(frappe.utils.today(), -1))
		_as(LECTURER)
		sheet = api.my_sheet(CLASS)
		self.assertTrue(sheet["exam_marks_wait"])
		first = sheet["entries"][0]["student"]
		if len(sheet["entries"]) > 1:
			# the examination marks cannot go in before every CA mark
			self.assertRaises(frappe.ValidationError, api.save_marks, CLASS, [{"student": first, "ca_mark": 60, "exam_mark": 60}])
		saved = api.save_marks(CLASS, [{"student": e["student"], "ca_mark": 30 if e["student"] == first else 60, "exam_mark": 70} for e in sheet["entries"]])
		self.assertTrue(saved["ca_closed"])
		self.assertFalse(saved["exam_marks_wait"])
		barred = next(e for e in saved["entries"] if e["student"] == first)
		# the CA decided: the student it does not admit has no examination mark
		self.assertEqual((barred["exam_mark"], barred["result"]), (None, "Not admitted"))

	def test_a_change_after_completion_puts_the_completion_under_review(self):
		self._publish(60, 40)  # 50: a pass
		frappe.set_user("Administrator")
		student = frappe.get_doc("Mark Sheet", CLASS).entries[0].student
		program = (graduation.latest_programme(student) or {}).get("program")
		required = program and any(c["course"] == self.course and c["required"] for c in registration_rules.curriculum(program, student))
		if not required:
			self.skipTest("the module is not required by the student's programme")
		before = frappe.db.get_value("Student", student, ["educore_completed_on", "educore_completed_programme", "educore_completion_reference", "educore_completion_review"], as_dict=True)
		self.addCleanup(frappe.db.set_value, "Student", student, before)
		frappe.db.set_value("Student", student, {"educore_completed_on": frappe.utils.today(), "educore_completed_programme": program, "educore_completion_reference": "Senate, test"})
		_as(LECTURER)
		name = amendments_api.raise_amendment(CLASS, student, "Re-mark", "The student asked for a re-mark")["amendments"][0]["name"]
		_as(MODERATOR)
		amendments_api.recommend(name, None, 30, "Over-marked")
		_as(REGISTRAR)
		amendments_api.approve(name, "Examination Board, 05-02-2027")
		frappe.set_user("Administrator")
		review = frappe.db.get_value("Student", student, "educore_completion_review")
		self.assertIn("Pass to Supplementary", review)
		self.assertEqual(graduation.progress(student)["status"], graduation.COMPLETED)
		from educore.api.v1 import documents
		from educore.api.v1 import graduation as graduation_api

		self.assertRaises(frappe.ValidationError, documents.award_certificate, student)  # the certificate waits
		_as(REGISTRAR)
		self.assertRaises(frappe.ValidationError, graduation_api.settle_review, student, 0, "")
		withdrawn = graduation_api.settle_review(student, 0, "Senate, 12-02-2027")
		self.assertNotEqual(withdrawn["status"], graduation.COMPLETED)
		self.assertFalse(withdrawn["review"])
		self.assertIn("Programme completion withdrawn: " + program, [s for _r, s in self.sent])

	def test_attendance_bars_the_examination_only_where_the_university_says_so(self):
		rules = frappe._dict(ca_weight=50, exam_admission_ca=40, min_attendance=80, attendance_bars_exam=0)
		entry = frappe._dict(student="s", ca_mark=60)
		self.assertEqual(results.admission_of(entry, rules, {"s": 70})[0], "Admitted")
		rules.attendance_bars_exam = 1
		self.assertEqual(results.admission_of(entry, rules, {"s": 70})[0], "Not admitted")
		self.assertEqual(results.admission_of(entry, rules, {"s": 85})[0], "Admitted")

	# --- the class list -------------------------------------------------------------------------------

	def test_the_mark_sheet_follows_the_class_list_while_with_the_lecturer(self):
		_as(LECTURER)
		sheet = api.my_sheet(CLASS)
		if len(sheet["entries"]) < 2:
			self.skipTest("the class needs two students")
		marked, unmarked = sheet["entries"][0]["student"], sheet["entries"][1]["student"]
		api.save_marks(CLASS, [{"student": marked, "ca_mark": 60, "exam_mark": 60}])
		frappe.set_user("Administrator")
		rows = {s: frappe.db.get_value("Student Group Student", {"parent": CLASS, "student": s}) for s in (marked, unmarked)}
		for row in rows.values():
			frappe.db.set_value("Student Group Student", row, "active", 0)
			self.addCleanup(frappe.db.set_value, "Student Group Student", row, "active", 1)
		_as(LECTURER)
		sheet = api.my_sheet(CLASS)
		students = {e["student"]: e for e in sheet["entries"]}
		self.assertNotIn(unmarked, students)  # left with nothing entered: taken off
		self.assertTrue(students[marked]["withdrawn"])  # left with marks: kept apart, no result
		self.assertIsNone(students[marked]["result"])
		# back in the class: the marks are still there
		frappe.set_user("Administrator")
		frappe.db.set_value("Student Group Student", rows[marked], "active", 1)
		_as(LECTURER)
		students = {e["student"]: e for e in api.my_sheet(CLASS)["entries"]}
		self.assertFalse(students[marked]["withdrawn"])
		self.assertEqual(students[marked]["result"], "Pass")
		# gone again at submission: the sheet leaves them out
		frappe.set_user("Administrator")
		frappe.db.set_value("Student Group Student", rows[marked], "active", 0)
		_as(LECTURER)
		api.save_marks(CLASS, self._marks(60, 60))
		submitted = api.submit(CLASS)
		self.assertNotIn(marked, {e["student"] for e in submitted["entries"]})
		# a change after submission is shown to the department, not made
		frappe.set_user("Administrator")
		frappe.db.set_value("Student Group Student", rows[unmarked], "active", 1)
		_as(MODERATOR)
		self.assertTrue(api.sheet(CLASS)["class_changes"]["joined"])

	# --- a special examination, then a supplementary ------------------------------------------------

	def test_a_special_in_the_supplementary_band_earns_a_supplementary(self):
		self._setting(supplementary_after_special=1, supp_moderation=1)
		self._publish(50, None, absent=1)
		student = api.sheet(CLASS)["entries"][0]["student"]
		api.grant_special(CLASS, student, "Hospitalised")
		_as(LECTURER)
		api.save_supplementary(CLASS, [{"student": student, "supp_exam_mark": 42}])  # the special: 46
		api.submit_supplementary(CLASS)
		_as(MODERATOR)
		api.moderate_supplementary(CLASS)
		_as(EXAMS)
		done = api.publish_supplementary(CLASS, "Special Examination Board")
		entry = next(e for e in done["entries"] if e["student"] == student)
		self.assertEqual((entry["final_mark"], entry["result"], entry["first_result"]), (46, "Supplementary", "Absent"))
		# the sitting opens again for the supplementary
		self.assertEqual((done["supp_status"], entry["sitting"], entry["sitting_open"]), ("Open", "Supplementary", True))
		self.assertEqual(exam_timetable.sitters(CLASS, exam_timetable.SECOND), {student})
		_as(LECTURER)
		api.save_supplementary(CLASS, [{"student": student, "supp_exam_mark": 80}])
		api.submit_supplementary(CLASS)
		_as(MODERATOR)
		api.moderate_supplementary(CLASS)
		_as(EXAMS)
		done = api.publish_supplementary(CLASS, "Supplementary Examination Board")
		entry = next(e for e in done["entries"] if e["student"] == student)
		self.assertEqual((entry["final_mark"], entry["result"], entry["special_exam_mark"], entry["supp_exam_mark"]), (50, "Pass", 42, 80))
		self.assertEqual(done["supp_status"], "Published")

	# --- changes to published results ---------------------------------------------------------------

	def test_a_published_result_changes_only_on_the_boards_decision(self):
		self._publish(60, 40)  # 50: a pass
		student = api.sheet(CLASS)["entries"][0]["student"]
		_as(LECTURER)
		self.assertRaises(frappe.ValidationError, amendments_api.raise_amendment, CLASS, student, "Re-mark", "")  # a reason
		raised = amendments_api.raise_amendment(CLASS, student, "Re-mark", "The student asked for a re-mark of the examination")
		self.assertTrue(raised["can_raise"])
		row = raised["amendments"][0]
		self.assertEqual((row["status"], row["old_result"]), ("Requested", "Pass"))
		self.assertRaises(frappe.ValidationError, amendments_api.raise_amendment, CLASS, student, "Appeal", "Again")  # one at a time
		self.assertRaises(frappe.PermissionError, amendments_api.recommend, row["name"], None, 30)  # their own class

		_as(MODERATOR)
		recommended = amendments_api.recommend(row["name"], None, 30, "Two questions were over-marked")["amendments"][0]
		self.assertEqual((recommended["status"], recommended["new_final_mark"], recommended["new_result"]), ("Recommended", 45, "Supplementary"))
		self.assertRaises(frappe.PermissionError, amendments_api.approve, row["name"], "Board")  # not theirs to approve

		_as(REGISTRAR)
		self.assertTrue(recommended["name"] in [w["name"] for w in amendments_api.waiting()])
		self.assertRaises(frappe.ValidationError, amendments_api.approve, row["name"], "")
		approved = amendments_api.approve(row["name"], "Examination Board, 05-02-2027")["amendments"][0]
		self.assertEqual(approved["status"], "Approved")
		frappe.set_user("Administrator")
		entry = frappe.get_doc("Mark Sheet", CLASS).entries[0]
		self.assertEqual((entry.exam_mark, entry.final_mark, entry.result), ("30", 45, "Supplementary"))
		self.assertEqual(frappe.db.get_value("Mark Sheet", CLASS, "supp_status") or "Open", "Open")
		self.assertIn("Result changed: " + self.course, [s for _r, s in self.sent])

	def test_a_re_mark_is_asked_for_within_the_universitys_days(self):
		self._setting(remark_days=10)
		self._publish(60, 60)
		frappe.set_user("Administrator")
		frappe.db.set_value("Mark Sheet", CLASS, "published_on", frappe.utils.add_days(frappe.utils.now_datetime(), -30))
		student = frappe.get_doc("Mark Sheet", CLASS).entries[0].student
		_as(EXAMS)
		self.assertRaises(frappe.ValidationError, amendments_api.raise_amendment, CLASS, student, "Re-mark", "Late")
		# a correction of an error has no limit
		raised = amendments_api.raise_amendment(CLASS, student, "Correction", "The examination mark was captured as 60, the script says 66", None, None, 66)
		self.assertEqual(raised["amendments"][0]["new_final_mark"], 63)
