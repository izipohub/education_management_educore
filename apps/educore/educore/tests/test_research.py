"""Postgraduate research candidatures (educore.academics.research, educore.api.v1.research)"""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, add_months, getdate, nowdate

from educore.academics import graduation
from educore.academics import research as rs
from educore.access import approvals
from educore.api.v1 import research as api

#: a diploma student who has passed every course on the (demo) curriculum (educore.tests.test_graduation)
FINISHER = "student2.kmp@educore.localhost"
PROGRAMME = "Diploma in Accounting and Finance"
REGISTRAR = "registrar@educore.localhost"
RULES = dict(rs.DEFAULTS)


def _doc(**kwargs):
	return frappe._dict({"status": rs.IN_PROGRESS, "started_on": "2026-01-15", "progress_reports": [], "notice_on": None, **kwargs})


def _report(end, rating=rs.SATISFACTORY):
	return frappe._dict(period_end=end, rating=rating)


class TestResearchRules(IntegrationTestCase):
	def test_a_report_is_due_the_university_s_months_after_the_last(self):
		self.assertEqual(rs.next_report_due(_doc(), RULES), getdate("2026-07-15"))
		self.assertEqual(rs.next_report_due(_doc(progress_reports=[_report("2026-06-30"), _report("2026-03-31")]), RULES), getdate("2026-12-30"))
		self.assertEqual(rs.next_report_due(_doc(), {**RULES, "report_months": 12}), getdate("2027-01-15"))
		self.assertIsNone(rs.next_report_due(_doc(), {**RULES, "report_months": 0}))
		self.assertIsNone(rs.next_report_due(_doc(status=rs.EXAMINATION), RULES))

	def test_unsatisfactory_reports_in_a_row_put_a_candidature_at_risk(self):
		bad = [_report("2026-06-30", rs.UNSATISFACTORY), _report("2026-12-31", rs.UNSATISFACTORY)]
		self.assertTrue(rs.at_risk(_doc(progress_reports=bad), RULES))
		self.assertFalse(rs.at_risk(_doc(progress_reports=[*bad, _report("2027-06-30")]), RULES))
		self.assertFalse(rs.at_risk(_doc(progress_reports=bad[:1]), RULES))
		self.assertFalse(rs.at_risk(_doc(progress_reports=bad), {**RULES, "unsatisfactory_limit": 0}))

	def test_a_thesis_is_submitted_no_sooner_than_the_notice_period(self):
		self.assertEqual(rs.earliest_submission(_doc(notice_on="2026-10-01"), RULES), getdate("2026-11-30"))
		self.assertIsNone(rs.earliest_submission(_doc(), RULES))
		self.assertIsNone(rs.earliest_submission(_doc(notice_on="2026-10-01"), {**RULES, "notice_days": 0}))


class TestResearchCandidature(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.student = frappe.db.get_value("Student", {"user": FINISHER}, "name")
		instructors = frappe.get_all("Instructor", filters={"status": ("!=", "Left")}, fields=["name", "instructor_name", "educore_user"], limit=3)
		if not self.student or not frappe.db.exists("User", REGISTRAR) or len(instructors) < 2:
			self.skipTest("run the demo setup first")
		self.main, self.co = instructors[0], instructors[1]
		self.other = instructors[2] if len(instructors) > 2 else None
		self.addCleanup(self._restore, frappe.db.get_value("Program", PROGRAMME, ["educore_research", "educore_credits"]), rs.rules())
		frappe.db.set_value("Program", PROGRAMME, {"educore_research": "Dissertation", "educore_credits": 48})
		frappe.db.set_value(
			"Student", self.student,
			{"educore_completed_on": None, "educore_completed_programme": None, "educore_completion_reference": None, "educore_academic_standing": "Good standing"},
		)
		frappe.clear_document_cache("Program", PROGRAMME)
		for field, value in rs.DEFAULTS.items():
			frappe.db.set_single_value(rs.SETTINGS, field, value)

	def _restore(self, program, rules):
		frappe.set_user("Administrator")
		for name in frappe.get_all(rs.DOCTYPE, filters={"student": self.student}, pluck="name"):
			frappe.delete_doc(rs.DOCTYPE, name, force=True, ignore_permissions=True)
		frappe.db.set_value("Program", PROGRAMME, {"educore_research": program[0], "educore_credits": program[1]})
		frappe.clear_document_cache("Program", PROGRAMME)
		for field, value in rules.items():
			frappe.db.set_single_value(rs.SETTINGS, field, value)

	def _start(self):
		frappe.set_user(REGISTRAR)
		return api.create(
			self.student,
			"Mobile money and small business credit in the Kavango regions",
			[{"instructor": self.main.name, "role": rs.MAIN}, {"instructor": self.co.name, "role": rs.CO}],
			add_months(nowdate(), -18),
		)

	def _examiners(self):
		return [
			{"examiner_name": "Prof. A. External", "institution": "University of Cape Town", "external": 1},
			{"examiner_name": "Dr B. Internal", "institution": "", "external": 0},
		]

	def test_a_research_programme_is_completed_only_with_its_final_copy(self):
		frappe.set_user(REGISTRAR)
		state = graduation.progress(self.student)
		self.assertEqual(state["status"], graduation.NOT_YET)
		self.assertIn("Dissertation: no research candidature yet", state["outstanding"])
		c = self._start()
		self.assertEqual((c["status"], c["kind"]), (rs.PROPOSAL, "Dissertation"))
		self.assertIn("Dissertation: proposal", graduation.progress(self.student)["outstanding"])

		# the board approves the proposal; the supervisors report
		c = api.approve_proposal(c["name"], add_months(nowdate(), -17), "Faculty Higher Degrees Committee, FHDC 3/2025")
		self.assertEqual(c["status"], rs.IN_PROGRESS)
		self.assertTrue(c["report_overdue"])
		c = api.report_progress(c["name"], add_months(nowdate(), -12), rs.SATISFACTORY, "Data collection on track")
		c = api.report_progress(c["name"], add_months(nowdate(), -6), rs.CONCERNS, "Analysis behind schedule")
		self.assertEqual(c["report_due"], str(getdate(add_months(add_months(nowdate(), -6), 6))))
		self.assertRaises(frappe.ValidationError, api.report_progress, c["name"], add_months(nowdate(), -6), rs.SATISFACTORY, "Twice")

		# notice, examiners, submission
		self.assertRaises(frappe.ValidationError, api.submit, c["name"], nowdate())
		c = api.give_notice(c["name"], add_days(nowdate(), -70))
		self.assertRaises(frappe.ValidationError, api.submit, c["name"], nowdate())  # ethics pending
		c = api.record_ethics(c["name"], rs.ETHICS_CLEARED, "REC 2025/114", add_months(nowdate(), -16))
		self.assertRaises(frappe.ValidationError, api.submit, c["name"], add_days(nowdate(), -20))  # inside the notice period
		c = api.appoint_examiners(c["name"], self._examiners(), add_days(nowdate(), -30), "FHDC 9/2026")
		self.assertEqual(c["status"], rs.IN_PROGRESS)
		c = api.submit(c["name"], nowdate())
		self.assertEqual(c["status"], rs.EXAMINATION)

		# the examiners report; the board decides
		self.assertRaises(frappe.ValidationError, api.decide, c["name"], rs.MINOR, nowdate(), "FHDC 11/2026")
		for row in c["examiners"]:
			c = api.examiner_report(c["name"], row["row"], rs.MINOR, nowdate())
		c = api.decide(c["name"], rs.MINOR, nowdate(), "FHDC 11/2026")
		self.assertEqual((c["status"], c["corrections_due"]), (rs.CORRECTIONS, str(getdate(add_days(nowdate(), 90)))))
		c = api.approve_corrections(c["name"], nowdate())
		self.assertEqual(c["status"], rs.FINAL_COPY)
		self.assertEqual(graduation.progress(self.student)["status"], graduation.NOT_YET)
		c = api.lodge_final_copy(c["name"], nowdate())
		self.assertEqual(c["status"], rs.COMPLETED)
		state = graduation.progress(self.student)
		self.assertEqual(state["status"], graduation.ELIGIBLE)
		self.assertTrue(state["research"]["completed"])

	def test_the_board_appoints_enough_examiners_from_outside_and_none_who_supervise(self):
		c = self._start()
		c = api.approve_proposal(c["name"], nowdate(), "FHDC 1/2026")
		self.assertRaises(frappe.ValidationError, api.appoint_examiners, c["name"], self._examiners(), nowdate(), "FHDC 2/2026")  # no notice yet
		c = api.give_notice(c["name"], nowdate())
		self.assertRaises(frappe.ValidationError, api.appoint_examiners, c["name"], self._examiners()[:1], nowdate(), "FHDC 2/2026")
		internal = [{**e, "external": 0} for e in self._examiners()]
		self.assertRaises(frappe.ValidationError, api.appoint_examiners, c["name"], internal, nowdate(), "FHDC 2/2026")
		supervisor = [*self._examiners(), {"examiner_name": self.main.instructor_name, "external": 0}]
		self.assertRaises(frappe.ValidationError, api.appoint_examiners, c["name"], supervisor, nowdate(), "FHDC 2/2026")
		self.assertRaises(frappe.ValidationError, api.appoint_examiners, c["name"], self._examiners(), nowdate(), "")
		self.assertEqual(len(api.appoint_examiners(c["name"], self._examiners(), nowdate(), "FHDC 2/2026")["examiners"]), 2)

	def test_revise_and_resubmit_returns_to_the_research_and_not_passed_closes_it(self):
		frappe.db.set_single_value(rs.SETTINGS, "notice_days", 0)
		c = self._start()
		c = api.approve_proposal(c["name"], nowdate(), "FHDC 1/2026")
		c = api.record_ethics(c["name"], rs.ETHICS_NOT_NEEDED)
		c = api.submit(c["name"], nowdate())
		self.assertEqual(c["status"], rs.SUBMITTED)
		c = api.appoint_examiners(c["name"], self._examiners(), nowdate(), "FHDC 2/2026")
		self.assertEqual(c["status"], rs.EXAMINATION)
		for row in c["examiners"]:
			c = api.examiner_report(c["name"], row["row"], rs.RESUBMIT, nowdate())
		c = api.decide(c["name"], rs.RESUBMIT, nowdate(), "FHDC 3/2026")
		self.assertEqual((c["status"], c["submitted_on"]), (rs.IN_PROGRESS, None))
		self.assertTrue(all(e["recommendation"] is None for e in c["examiners"]))
		c = api.submit(c["name"], nowdate())
		self.assertEqual(c["status"], rs.EXAMINATION)
		for row in c["examiners"]:
			c = api.examiner_report(c["name"], row["row"], rs.FAILED, nowdate())
		c = api.decide(c["name"], rs.FAILED, nowdate(), "FHDC 4/2026")
		self.assertEqual(c["status"], rs.NOT_PASSED)
		self.assertEqual(graduation.progress(self.student)["research"]["name"], None)

	def test_one_main_supervisor_and_the_university_s_number(self):
		frappe.set_user(REGISTRAR)
		title = "A study"
		self.assertRaises(frappe.ValidationError, api.create, self.student, title, [{"instructor": self.main.name, "role": rs.CO}])
		self.assertRaises(frappe.ValidationError, api.create, self.student, title, [{"instructor": self.main.name, "role": rs.MAIN}, {"instructor": self.co.name, "role": rs.MAIN}])
		frappe.db.set_single_value(rs.SETTINGS, "min_supervisors", 2)
		self.assertRaises(frappe.ValidationError, api.create, self.student, title, [{"instructor": self.main.name, "role": rs.MAIN}])
		c = self._start()
		self.assertRaises(frappe.ValidationError, self._start)  # one open candidature for the programme
		c = api.set_supervisors(c["name"], [{"instructor": self.co.name, "role": rs.MAIN}, {"instructor": self.main.name, "role": rs.CO}])
		self.assertEqual(next(s["instructor"] for s in c["supervisors"] if s["role"] == rs.MAIN), self.co.name)

	def test_a_supervisor_reports_progress_but_does_not_decide(self):
		user = self.main.educore_user
		if not user:
			self.skipTest("the demo lecturer has no login")
		c = self._start()
		frappe.set_user(user)
		with patch.object(api, "_my_instructors", lambda: [self.main.name]):
			self.assertIn(c["name"], [r["name"] for r in api.candidatures()["rows"]])
			c = api.report_progress(c["name"], nowdate(), rs.SATISFACTORY, "Proposal drafted")
			self.assertEqual(len(c["progress_reports"]), 1)
			self.assertRaises(frappe.PermissionError, api.approve_proposal, c["name"], nowdate(), "FHDC 1/2026")
			self.assertRaises(frappe.PermissionError, api.withdraw, c["name"], "No")
		with patch.object(api, "_my_instructors", lambda: [self.other.name if self.other else "none"]):
			if not set(frappe.get_roles(user)) & {*api.READ_ROLES, *approvals.holders(rs.BOARD)}:
				self.assertRaises(frappe.PermissionError, api.candidature, c["name"])

	def test_the_registrar_sets_the_rules(self):
		frappe.set_user(REGISTRAR)
		saved = api.save_rules({"report_months": 12, "examiners_doctoral": 4, "ethics_before_submission": 0})
		self.assertEqual((saved["report_months"], saved["examiners_doctoral"], saved["ethics_before_submission"]), (12, 4, 0))
		self.assertRaises(frappe.ValidationError, api.save_rules, {"min_supervisors": 0})
		self.assertRaises(frappe.ValidationError, api.save_rules, {"external_examiners": 5})
		self.assertRaises(frappe.ValidationError, api.save_rules, {"notice_days": -1})
		frappe.set_user("Administrator")
		frappe.set_user(next(iter(frappe.get_all("User", filters={"name": ("like", "examinations-officer%")}, pluck="name")), "Guest"))
		self.assertRaises(frappe.PermissionError, api.save_rules, {"report_months": 3})
