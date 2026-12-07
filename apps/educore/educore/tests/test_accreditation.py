"""Programme accreditation, kept by Quality Assurance: a programme not accredited for an intake takes no new students
(educore.academics.accreditation, educore.api.v1.accreditation)"""

import frappe
from frappe.tests import IntegrationTestCase

from educore.academics import accreditation as acc
from educore.api.v1 import accreditation as api
from educore.api.v1 import apply

PROGRAMME = "Bachelor of Computer Science"
QA = "quality-assurance-officer@educore.localhost"
NQA = "Namibia Qualifications Authority"


class TestAccreditation(IntegrationTestCase):
	def setUp(self):
		if not frappe.db.exists("User", QA) or not frappe.db.exists("Programme Accreditation", {"programme": PROGRAMME}):
			self.skipTest("run the demo setup first")
		frappe.set_user("Administrator")
		frappe.db.savepoint("accreditation_test")
		frappe.set_user(QA)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="accreditation_test")
		frappe.clear_document_cache("Accreditation Settings", "Accreditation Settings")
		frappe.clear_document_cache("Program", PROGRAMME)

	def _withdraw(self):
		"""The authority withdraws the programme's accreditation from 1 December 2026"""
		return api.save_record(PROGRAMME, body=NQA, status=acc.WITHDRAWN, valid_from="2026-12-01", reference="NQA/W/1")

	def test_the_demo_programmes_take_the_2027_intake(self):
		self.assertEqual(acc.intake_blockers(PROGRAMME, "2027"), [])
		self.assertEqual(api.programme(PROGRAMME)["state"], acc.CURRENT)

	def test_a_withdrawn_programme_takes_no_new_intake(self):
		self._withdraw()
		self.assertEqual(api.programme(PROGRAMME)["state"], acc.LAPSED)
		self.assertTrue(acc.intake_blockers(PROGRAMME, "2027"))
		# not offered to applicants
		frappe.set_user("Guest")
		self.assertNotIn(PROGRAMME, {o["program"] for o in apply.options()["offerings"]})
		# and an application for it is not approved
		frappe.set_user("Administrator")
		name = frappe.db.get_value("Student Applicant", {"program": PROGRAMME, "application_status": "Applied"})
		if name:
			doc = frappe.get_doc("Student Applicant", name)
			doc.application_status = "Approved"
			self.assertRaisesRegex(frappe.ValidationError, "Not taking new students", doc.save)

	def test_the_university_may_not_require_it(self):
		self._withdraw()
		api.save_settings(False, 6)
		self.assertEqual(acc.intake_blockers(PROGRAMME, "2027"), [])

	def test_a_renewal_restores_the_intake(self):
		self._withdraw()
		api.save_record(PROGRAMME, body=NQA, status=acc.ACCREDITED, valid_from="2027-01-15", valid_until="2032-01-14", reference="NQA/R/2")
		self.assertEqual(acc.intake_blockers(PROGRAMME, "2027"), [])

	def test_an_accreditation_ending_soon_is_shown(self):
		data = api.programmes()
		self.assertIn(acc.ENDING, {r["state"] for r in data["rows"]})
		from educore.api.v1 import dashboard

		self.assertIn("Accreditations ending soon", [i["label"] for i in dashboard._work()])

	def test_dates_and_status_are_checked(self):
		self.assertRaises(frappe.ValidationError, api.save_record, PROGRAMME, body=NQA, status=acc.ACCREDITED, valid_from="2027-01-01", valid_until="2026-01-01")
		self.assertRaises(frappe.ValidationError, api.save_record, PROGRAMME, body=NQA, status=acc.ACCREDITED)
		self.assertRaises(frappe.ValidationError, api.save_record, PROGRAMME, body=NQA, status=acc.ACCREDITED, valid_from="2027-01-01", nqf_level=12)

	def test_quality_assurance_sets_the_qualification(self):
		data = api.save_qualification(PROGRAMME, "Bachelor's Degree", 7, 368)
		self.assertEqual((data["nqf_level"], data["credits"]), (7, 368))
		self.assertRaises(frappe.ValidationError, api.save_qualification, PROGRAMME, "Diploma of Things", 7, 360)
		self.assertRaises(frappe.ValidationError, api.save_qualification, PROGRAMME, "Bachelor's Degree", 11, 360)
		# the courses' levels and credits come from the curriculum version: a change to them is a new version
		self.assertFalse(hasattr(api, "save_course"))
		self.assertTrue(data["version"])
		self.assertTrue(all(c["credits"] for c in data["courses"]))

	def test_others_read_only(self):
		for login in ("registrar", "faculty-officer.fst.osh", "dean.fst"):
			frappe.set_user(f"{login}@educore.localhost")
			self.assertFalse(api.programme(PROGRAMME)["can_edit"])
			self.assertRaises(frappe.PermissionError, api.save_qualification, PROGRAMME, "Bachelor's Degree", 7, 360)
			self.assertRaises(frappe.PermissionError, api.save_record, PROGRAMME, body=NQA, status=acc.WITHDRAWN, valid_from="2026-12-01")
			self.assertRaises(frappe.PermissionError, api.save_settings, False, 6)

	def test_students_and_lecturers_have_no_access(self):
		for login in ("student1.whk", "lecturer.comp.whk"):
			frappe.set_user(f"{login}@educore.localhost")
			self.assertRaises(frappe.PermissionError, api.programmes)
