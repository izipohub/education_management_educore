"""Interrupting or cancelling studies (educore.api.v1.studies_requests)"""

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, get_datetime, getdate, nowdate

from educore.api.v1 import registration
from educore.api.v1 import studies_requests as api
from educore.finance import refunds
from educore.registration import rules

NDAPEWA = "student1.whk@educore.localhost"  # Windhoek, registered for 2026, free to register for 2027
REGISTRY_WHK = "registry-officer.whk@educore.localhost"
REGISTRY_OSH = "registry-officer.osh@educore.localhost"
FACULTY = "faculty-officer.fst.whk@educore.localhost"


class TestStudiesRequests(IntegrationTestCase):
	def setUp(self):
		self.student = frappe.db.get_value("Student", {"user": NDAPEWA}, "name")
		if not self.student or not frappe.db.exists("User", REGISTRY_WHK):
			self.skipTest("run the demo setup first")
		frappe.db.savepoint("studies_request_test")
		frappe.set_user(NDAPEWA)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="studies_request_test")

	def _decide(self, user=REGISTRY_WHK):
		frappe.set_user(user)
		return api.queue()["rows"][0]["name"]

	def _enrolled(self):
		enrolment = frappe.db.get_value("Program Enrollment", {"student": self.student, "academic_year": "2026", "docstatus": 1})
		return frappe.db.count("Course Enrollment", {"program_enrollment": enrolment})

	def test_an_interruption_pauses_registration_until_the_return_year(self):
		state = api.mine()
		self.assertTrue(state["can_request"])
		self.assertIn("2027", state["return_years"])
		self.assertGreater(self._enrolled(), 0)
		api.request("Interruption", nowdate(), "Family responsibilities", "2027")
		self.assertFalse(api.mine()["can_request"])  # one at a time

		api.approve(self._decide())
		frappe.set_user("Administrator")
		self.assertEqual(frappe.db.get_value("Student", self.student, "educore_interrupted_until"), "2027")
		self.assertEqual(self._enrolled(), 0)  # off this year's class lists
		self.assertEqual(frappe.db.get_value("Student", self.student, "enabled"), 1)
		# 2027 is the return year: registration is open to her again
		period = rules.current_period()
		self.assertFalse(any("interrupted" in b for b in rules.blockers(self.student, "BCS-WHK-FT", period)))

	def test_interrupted_for_longer_blocks_registration_and_returning_lifts_it(self):
		api.request("Interruption", nowdate(), "Medical", "2027")
		api.approve(self._decide())
		frappe.set_user("Administrator")
		frappe.db.set_value("Student", self.student, "educore_interrupted_until", "2028")
		frappe.set_user(NDAPEWA)
		self.assertTrue(any("interrupted" in b for b in registration.status()["blockers"]))
		frappe.set_user(REGISTRY_WHK)
		api.resume(self.student)
		frappe.set_user(NDAPEWA)
		self.assertFalse(any("interrupted" in b for b in registration.status()["blockers"]))

	def test_a_cancellation_ends_the_studies(self):
		api.request("Cancellation", add_days(nowdate(), -2), "Moving abroad")
		api.approve(self._decide())
		frappe.set_user("Administrator")
		self.assertEqual(frappe.db.get_value("Student", self.student, "enabled"), 0)
		self.assertEqual(self._enrolled(), 0)
		frappe.set_user(NDAPEWA)
		self.assertTrue(any("cancelled" in b for b in registration.status()["blockers"]))
		self.assertFalse(api.mine()["can_request"])

	def test_the_request_needs_a_reason_a_past_date_and_a_return_year(self):
		self.assertRaises(frappe.ValidationError, api.request, "Cancellation", nowdate(), " ")
		self.assertRaises(frappe.ValidationError, api.request, "Cancellation", add_days(nowdate(), 5), "Moving")
		self.assertRaises(frappe.ValidationError, api.request, "Interruption", nowdate(), "Medical", "2026")
		self.assertRaises(frappe.ValidationError, api.request, "Holiday", nowdate(), "Medical")

	def test_declined_with_a_reason_by_the_students_campus_registry(self):
		api.request("Interruption", nowdate(), "Work", "2027")
		frappe.set_user(REGISTRY_OSH)
		self.assertEqual(api.queue()["rows"], [])
		name = self._decide()
		frappe.set_user(REGISTRY_OSH)
		self.assertRaises(frappe.PermissionError, api.approve, name)
		frappe.set_user(REGISTRY_WHK)
		self.assertRaises(frappe.ValidationError, api.decline, name, "")
		api.decline(name, "Come and see the Registry first")
		frappe.set_user(NDAPEWA)
		state = api.mine()
		self.assertEqual(state["requests"][0]["review_note"], "Come and see the Registry first")
		self.assertTrue(state["can_request"])

	def test_the_faculty_does_not_decide(self):
		frappe.set_user(FACULTY)
		self.assertRaises(frappe.PermissionError, api.queue)

	def test_a_campus_transfer_moves_the_student_and_their_next_registration(self):
		state = api.mine()
		if not state["transfer_offerings"]:
			self.skipTest("the programme is not offered at another campus")
		to = state["transfer_offerings"][0]
		self.assertNotEqual(to["campus"], state["campus"])
		self.assertIn("2027", state["transfer_years"])
		self.assertNotIn("2026", state["transfer_years"])  # registered for 2026 already
		self.assertRaises(frappe.ValidationError, api.request, "Campus transfer", None, "Moving", None, "BCS-WHK-FT", "2027")
		self.assertRaises(frappe.ValidationError, api.request, "Campus transfer", None, "Moving", None, to["name"], "2026")
		api.request("Campus transfer", None, "My family moved", None, to["name"], "2027")
		api.approve(self._decide())

		frappe.set_user("Administrator")
		self.assertEqual(frappe.db.get_value("Student", self.student, "campus"), to["campus"])
		self.assertEqual(rules.offering_for(self.student, "2027"), to["name"])
		self.assertEqual(rules.offering_for(self.student, "2026"), "BCS-WHK-FT")
		frappe.set_user(NDAPEWA)
		self.assertEqual(registration.status()["offering"], to["name"])

		from educore.academics import history

		events = history.of_student(self.student)
		self.assertEqual(events[0]["event"], f"Moved to {to['campus']}")
		self.assertTrue(any(e["event"].startswith("Registered for 2026") for e in events))
		self.assertTrue(any(e["event"] == "Admitted" for e in events))


class TestLastDayAttending(IntegrationTestCase):
	"""The last day attending is checked, and the refund counts from the day the university chooses"""

	def setUp(self):
		self.student = frappe.db.get_value("Student", {"user": NDAPEWA}, "name")
		if not self.student or not frappe.db.exists("User", REGISTRY_WHK):
			self.skipTest("run the demo setup first")
		frappe.db.savepoint("last_day_test")
		self.registration = frappe.db.get_value("Program Enrollment", {"student": self.student, "academic_year": "2026", "docstatus": 1})
		frappe.db.set_value("Program Enrollment", self.registration, "enrollment_date", add_days(nowdate(), -60))
		self._settings(refunds.LATER, 14)
		frappe.set_user(NDAPEWA)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="last_day_test")
		frappe.clear_document_cache("Registration Settings", "Registration Settings")

	def _settings(self, basis, days):
		frappe.db.set_single_value("Registration Settings", {"refund_date_basis": basis, "last_day_check_days": days})
		frappe.clear_document_cache("Registration Settings", "Registration Settings")

	def _row(self):
		frappe.set_user(REGISTRY_WHK)
		return api.queue()["rows"][0]

	def test_the_refund_counts_from_the_day_the_university_chooses(self):
		request = frappe._dict(last_day=getdate("2026-03-01"), submitted_on=get_datetime("2026-04-10 09:00"))
		frappe.set_user("Administrator")
		self.assertEqual(refunds.refund_day(request), getdate("2026-04-10"))  # the later, by default
		self._settings(refunds.LAST_DAY, 14)
		self.assertEqual(refunds.refund_day(request), getdate("2026-03-01"))
		self._settings(refunds.REQUEST_DATE, 14)
		self.assertEqual(refunds.refund_day(request), getdate("2026-04-10"))
		self._settings(refunds.LATER, 14)
		self.assertEqual(refunds.refund_day(frappe._dict(last_day=getdate("2026-04-12"), submitted_on=get_datetime("2026-04-10 09:00"))), getdate("2026-04-12"))

	def test_a_last_day_before_registering_is_refused(self):
		self.assertRaises(frappe.ValidationError, api.request, "Cancellation", add_days(nowdate(), -61), "Moving")
		self.assertEqual(api.mine()["registered_on"], str(add_days(nowdate(), -60)))

	def test_a_last_day_long_before_the_request_needs_the_registrys_note(self):
		api.request("Cancellation", add_days(nowdate(), -20), "Left in the first term")
		row = self._row()
		self.assertTrue(any("20 days before the request" in f for f in row["flags"]))
		self.assertRaises(frappe.ValidationError, api.approve, row["name"])
		api.approve(row["name"], "Confirmed with the lecturers: she stopped coming then")
		doc = frappe.get_doc("Studies Request", row["name"])
		self.assertEqual(doc.status, api.APPROVED)
		self.assertEqual(doc.review_note, "Confirmed with the lecturers: she stopped coming then")
		self.assertTrue(doc.courses_withdrawn)  # which modules she came off stays on record

	def test_a_recent_last_day_needs_no_note_and_the_age_check_can_be_off(self):
		api.request("Interruption", add_days(nowdate(), -3), "Medical", "2027")
		self.assertEqual(self._row()["flags"], [])
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="last_day_test")
		frappe.db.savepoint("last_day_test")
		frappe.db.set_value("Program Enrollment", self.registration, "enrollment_date", add_days(nowdate(), -60))
		self._settings(refunds.LATER, 0)
		frappe.set_user(NDAPEWA)
		api.request("Interruption", add_days(nowdate(), -40), "Medical", "2027")
		row = self._row()
		self.assertFalse(any("before the request" in f for f in row["flags"]))

	def test_the_registry_corrects_the_last_day_with_a_note(self):
		api.request("Cancellation", add_days(nowdate(), -20), "Moving")
		row = self._row()
		self.assertRaises(frappe.ValidationError, api.approve, row["name"], None, add_days(nowdate(), -5))
		self.assertRaises(frappe.ValidationError, api.approve, row["name"], "Typo", add_days(nowdate(), -61))
		api.approve(row["name"], "The student gave the wrong month", add_days(nowdate(), -5))
		doc = frappe.get_doc("Studies Request", row["name"])
		self.assertEqual(doc.last_day, getdate(add_days(nowdate(), -5)))
		self.assertIn("Last day attending changed from", doc.review_note)

	def test_attendance_after_the_last_day_is_flagged(self):
		present = frappe.get_all(
			"Student Attendance", filters={"student": self.student, "status": "Present", "docstatus": 1}, pluck="date", order_by="date desc", limit=1
		)
		if not present or getdate(present[0]) <= getdate(add_days(nowdate(), -59)):
			self.skipTest("no attendance recorded for the student in the last two months")
		frappe.set_user(NDAPEWA)
		api.request("Cancellation", add_days(getdate(present[0]), -1), "Moving")
		self.assertTrue(any("recorded present" in f for f in self._row()["flags"]))
