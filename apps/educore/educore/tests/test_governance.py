"""The university calendar, committees and policy register (educore.institution; educore.api.v1.calendar,
committees and policies)"""

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import nowdate

from educore.api.v1 import calendar, committees, policies
from educore.institution import calendar as cal
from educore.institution import committees as com
from educore.institution import policies as pol

D = "@educore.localhost"
REGISTRAR = "registrar" + D
QA = "quality-assurance-officer" + D
LECTURER = "lecturer.comp.whk" + D
STUDENT = "student1.whk" + D
SECRETARY = "faculty-officer.fst.whk" + D
BOARD = "Faculty Board of Science and Technology"


class TestInstitution(IntegrationTestCase):
	def setUp(self):
		if not frappe.db.exists("Committee", BOARD) or not frappe.db.exists("User", STUDENT):
			self.skipTest("run the demo setup first")
		frappe.set_user("Administrator")
		frappe.db.savepoint("institution_test")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="institution_test")
		for name in frappe.get_all("Committee", pluck="name"):
			frappe.clear_document_cache("Committee", name)

	# --- the calendar ------------------------------------------------------------------------------

	def test_everyone_reads_the_calendar_with_its_own_dates(self):
		frappe.set_user(STUDENT)
		data = calendar.year("2027")
		categories = {d["category"] for d in data["dates"]}
		self.assertIn(cal.HOLIDAY, categories)
		self.assertIn(cal.TEACHING, categories)  # the semesters
		self.assertIn(cal.REGISTRATION, categories)  # the 2027 registration period
		# no committee meetings or staff-only dates for students
		self.assertNotIn(cal.MEETING, categories)
		self.assertNotIn("Staff development day", {d["title"] for d in data["dates"]})
		self.assertFalse(data["can_edit"])
		frappe.set_user(LECTURER)
		data = calendar.year("2027")
		self.assertIn(cal.MEETING, {d["category"] for d in data["dates"]})
		self.assertIn("Staff development day", {d["title"] for d in data["dates"]})

	def test_the_registrar_keeps_the_dates(self):
		frappe.set_user(LECTURER)
		self.assertRaises(frappe.PermissionError, calendar.save_date, "2027", title="Open day", category="Other", starts_on="2027-05-15")
		frappe.set_user(REGISTRAR)
		data = calendar.save_date("2027", title="Open day", category="Other", starts_on="2027-05-15", for_students=True)
		row = next(d for d in data["dates"] if d["title"] == "Open day")
		self.assertRaises(frappe.ValidationError, calendar.save_date, "2027", name=row["name"], ends_on="2027-05-01")
		# a date that will not happen is cancelled: kept, off the calendar
		data = calendar.cancel_date("2027", row["name"])
		self.assertNotIn("Open day", {d["title"] for d in data["dates"]})
		self.assertTrue(frappe.db.get_value("Calendar Event", row["name"], "cancelled"))

	def test_the_registrar_sets_the_year_and_its_semesters(self):
		frappe.set_user(REGISTRAR)
		semesters = [
			{"term_name": "Semester 1", "starts_on": "2028-02-01", "ends_on": "2028-06-30"},
			{"term_name": "Semester 2", "starts_on": "2028-07-10", "ends_on": "2028-11-30"},
		]
		data = calendar.save_year("2028", "2028-02-01", "2028-11-30", semesters)
		self.assertEqual([s["term_name"] for s in data["semesters"]], ["Semester 1", "Semester 2"])
		self.assertIn("2028", data["years"])
		overlapping = [{**semesters[0]}, {**semesters[1], "starts_on": "2028-06-01"}]
		self.assertRaises(frappe.ValidationError, calendar.save_year, "2028", "2028-02-01", "2028-11-30", overlapping)
		outside = [{**semesters[0], "starts_on": "2028-01-01"}, semesters[1]]
		self.assertRaises(frappe.ValidationError, calendar.save_year, "2028", "2028-02-01", "2028-11-30", outside)

	def test_a_day_without_classes_takes_no_attendance(self):
		frappe.set_user(REGISTRAR)
		calendar.save_date("2027", title="Founders' Day", category="Other", starts_on="2027-06-11", no_classes=True)
		self.assertEqual(cal.no_classes_on("2027-06-11"), "Founders' Day")
		self.assertIsNone(cal.no_classes_on("2027-06-14"))
		# a holiday never has classes
		self.assertEqual(cal.no_classes_on("2027-08-26"), "Heroes' Day")

	def test_a_date_for_one_campus_or_mode_and_public_holidays_added(self):
		frappe.set_user(REGISTRAR)
		campus = frappe.get_all("Campus", pluck="name", limit=2)
		calendar.save_date("2027", title="Regional holiday", category="Other", starts_on="2027-06-15", no_classes=True, campus=campus[0])
		self.assertEqual(cal.no_classes_on("2027-06-15", campus[0]), "Regional holiday")
		if len(campus) > 1:
			self.assertIsNone(cal.no_classes_on("2027-06-15", campus[1]))
		calendar.save_date("2027", title="Contact week", category="Other", starts_on="2027-06-16", no_classes=True, mode_of_study="Distance")
		self.assertIsNone(cal.no_classes_on("2027-06-16", campus[0], "Full-time"))
		self.assertEqual(cal.no_classes_on("2027-06-16", campus[0], "Distance"), "Contact week")
		try:
			import holidays  # noqa: F401
		except ImportError:
			return
		before = frappe.db.count("Calendar Event", {"category": cal.HOLIDAY})
		out = calendar.import_holidays("2027", "NA")
		self.assertEqual(frappe.db.count("Calendar Event", {"category": cal.HOLIDAY}), before + out["holidays_added"])
		# each once: again adds nothing
		self.assertEqual(calendar.import_holidays("2027", "NA")["holidays_added"], 0)

	# --- committees ------------------------------------------------------------------------------------

	def test_staff_read_committees_students_do_not(self):
		frappe.set_user(LECTURER)
		rows = committees.committees()["rows"]
		senate = next(r for r in rows if r["name"] == "Senate")
		self.assertTrue(senate["chair"] and senate["secretary"])
		frappe.set_user(STUDENT)
		self.assertRaises(frappe.PermissionError, committees.committees)

	def test_the_secretary_records_meetings_and_resolutions(self):
		frappe.set_user(SECRETARY)
		self.assertIn(BOARD, committees.committees()["secretary_of"])
		data = committees.committee(BOARD)
		self.assertTrue(data["can_record"])
		self.assertFalse(data["can_edit"])
		data = committees.save_meeting(BOARD, meeting_date="2026-11-05", status="Held", venue="FST Boardroom")
		meeting = next(m for m in data["meetings"] if m["meeting_date"] == "2026-11-05")
		self.assertRaises(frappe.ValidationError, committees.save_meeting, BOARD, meeting_date="2099-01-01", status="Held")
		data = committees.save_resolution(BOARD, "FB-FST/2026/09", "2026-11-05", "New elective in data science recommended", meeting=meeting["name"])
		self.assertIn("FB-FST/2026/09", [r["reference"] for r in data["resolutions"]])
		self.assertRaises(frappe.ValidationError, committees.save_resolution, BOARD, "FB-FST/2026/09", "2026-11-05", "Again")
		# not the Senate's secretary, nor the keeper of committees
		self.assertRaises(frappe.PermissionError, committees.save_resolution, "Senate", "SEN/2026/99", "2026-11-20", "Not theirs")
		self.assertRaises(frappe.PermissionError, committees.save_committee, BOARD, kind="Faculty board")

	def test_the_registrar_sets_up_committees_and_members(self):
		frappe.set_user(REGISTRAR)
		members = [
			{"member_name": "", "user": REGISTRAR, "role": "Chair"},
			{"member_name": "Ms A. Nghidinwa", "role": "Secretary"},
		]
		data = committees.save_committee(committee_name="Library Committee", kind="Senate committee", members=members)
		self.assertEqual(data["members"][0]["role"], "Chair")
		self.assertTrue(data["members"][0]["member_name"])  # the user's name
		two_chairs = members + [{"member_name": "Dr B. Haufiku", "role": "Chair"}]
		self.assertRaises(frappe.ValidationError, committees.save_committee, "Library Committee", kind="Senate committee", members=two_chairs)
		ended = [{"member_name": "Dr B. Haufiku", "role": "Member", "from_date": "2026-01-01", "until": "2025-01-01"}]
		self.assertRaises(frappe.ValidationError, committees.save_committee, "Library Committee", kind="Senate committee", members=ended)

	def test_a_resolution_recorded_first_is_cited_later(self):
		"""The Senate's secretary records the resolution at the meeting; the curriculum step cites the same one"""
		frappe.set_user(REGISTRAR)
		committees.save_resolution("Senate", "SEN/2026/15", "2026-11-20", "BCS version 2 approved")
		name = com.resolution("Senate", "SEN/2026/15", "2026-11-20", "ignored", "Curriculum Version", "BCS-V2")
		self.assertEqual(frappe.db.get_value("Committee Resolution", name, "reference_name"), "BCS-V2")
		# references are each committee's own: Council's 15/2026 is not the Senate's
		self.assertNotEqual(com.resolution("Council", "SEN/2026/15", "2026-11-20", "Council's own"), name)
		# a resolution another record cites stays in force, and keeps its words
		self.assertRaises(frappe.ValidationError, committees.rescind_resolution, name, "Recorded in error")
		self.assertRaises(
			frappe.ValidationError, committees.save_resolution, "Senate", "SEN/2026/15", "2026-11-20", "BCS version 3 approved", name=name
		)

	def test_attendance_quorum_and_minutes(self):
		frappe.set_user(SECRETARY)
		data = committees.save_meeting(BOARD, meeting_date="2026-11-05", status="Held", venue="FST Boardroom")
		meeting = next(m for m in data["meetings"] if m["meeting_date"] == "2026-11-05")
		serving = [m for m in data["members"] if m["in_office"]]
		self.assertEqual(meeting["quorum"], len(serving) // 2 + 1)
		# too few present: no quorum, and the meeting cannot resolve
		rows = [{"member_name": m["member_name"], "attendance": "Present" if i == 0 else "Apologies"} for i, m in enumerate(serving)]
		data = committees.save_attendance(meeting["name"], rows)
		self.assertFalse(next(m for m in data["meetings"] if m["name"] == meeting["name"])["quorate"])
		self.assertRaises(frappe.ValidationError, committees.save_resolution, BOARD, "FB-FST/2026/11", "2026-11-05", "Inquorate", meeting=meeting["name"])
		self.assertRaises(frappe.ValidationError, committees.save_attendance, meeting["name"], [{"member_name": "Not a member", "attendance": "Present"}])
		data = committees.save_attendance(meeting["name"], [{"member_name": m["member_name"], "attendance": "Present"} for m in serving])
		self.assertTrue(next(m for m in data["meetings"] if m["name"] == meeting["name"])["quorate"])
		committees.save_resolution(BOARD, "FB-FST/2026/11", "2026-11-05", "Quorate", meeting=meeting["name"])
		# minutes: a draft, confirmed at a later meeting held
		committees.save_minutes(meeting["name"], "The board met and recommended the elective.")
		later = next(m for m in committees.save_meeting(BOARD, meeting_date=nowdate(), status="Held")["meetings"] if m["meeting_date"] == nowdate())
		self.assertRaises(frappe.ValidationError, committees.confirm_minutes, later["name"], meeting["name"])  # an earlier meeting
		data = committees.confirm_minutes(meeting["name"], later["name"])
		self.assertEqual(next(m for m in data["meetings"] if m["name"] == meeting["name"])["minutes_status"], "Confirmed")
		self.assertRaises(frappe.ValidationError, committees.save_minutes, meeting["name"], "Changed afterwards")

	# --- policies ------------------------------------------------------------------------------------

	def test_staff_read_every_policy_students_those_for_them(self):
		frappe.set_user(LECTURER)
		staff_rows = {r["code"] for r in policies.policies()["rows"]}
		self.assertIn("HR-003", staff_rows)
		frappe.set_user(STUDENT)
		student_rows = {r["code"] for r in policies.policies()["rows"]}
		self.assertIn("ACA-001", student_rows)
		self.assertNotIn("HR-003", student_rows)
		leave = frappe.db.get_value("Institutional Policy", {"code": "HR-003"})
		self.assertRaises(frappe.PermissionError, policies.policy, leave)
		# applicants and the applicant site too
		frappe.set_user("Guest")
		self.assertIn("ACA-001", {r["code"] for r in policies.policies()["rows"]})
		self.assertRaises(frappe.PermissionError, policies.policy, leave)

	def test_the_version_in_force(self):
		frappe.set_user(LECTURER)
		assessment = frappe.db.get_value("Institutional Policy", {"code": "ACA-001"})
		data = policies.policy(assessment)
		# 3.0 takes effect in 2027: 2.0 is in force today
		self.assertEqual(data["version"], "2.0")
		self.assertEqual(len(data["versions"]), 2)
		self.assertEqual(next(v for v in data["versions"] if v["version"] == "3.0")["resolution_reference"], "SEN/2026/11")

	def test_students_accept_a_policy_once_per_version_and_the_keepers_see_who_has_not(self):
		frappe.set_user("Administrator")
		assessment = frappe.get_doc("Institutional Policy", {"code": "ACA-001"})
		assessment.acknowledged_by = "Students"
		assessment.save(ignore_permissions=True)
		frappe.set_user(STUDENT)
		self.assertIn(assessment.name, [r["policy"] for r in policies.to_accept()["rows"]])
		after = policies.accept(assessment.name)["rows"]
		self.assertNotIn(assessment.name, [r["policy"] for r in after])
		policies.accept(assessment.name)  # twice is once
		self.assertEqual(frappe.db.count("Policy Acknowledgement", {"policy": assessment.name, "user": STUDENT}), 1)
		# staff are not asked
		frappe.set_user(LECTURER)
		self.assertNotIn(assessment.name, [r["policy"] for r in policies.to_accept()["rows"]])
		self.assertRaises(frappe.ValidationError, policies.accept, assessment.name)
		frappe.set_user(REGISTRAR)
		seen = policies.policy(assessment.name)["acceptance"]
		self.assertEqual(seen["version"], "2.0")
		self.assertGreaterEqual(seen["accepted"], 1)
		self.assertNotIn(STUDENT, [w["user"] for w in seen["waiting_names"]])

	def test_an_approved_document_is_replaced_only_as_an_editorial_correction(self):
		frappe.set_user(REGISTRAR)
		assessment = frappe.get_doc("Institutional Policy", {"code": "ACA-001"})
		row = next(v for v in assessment.versions if v.version == "2.0")
		before = row.document
		from io import BytesIO
		from unittest.mock import patch

		from pypdf import PdfWriter

		writer, pdf = PdfWriter(), BytesIO()
		writer.add_blank_page(width=72, height=72)
		writer.write(pdf)
		with patch("educore.api.v1.policies._upload", return_value=(pdf.getvalue(), "fix.pdf")):
			self.assertRaises(frappe.ValidationError, policies.save_version, assessment.name, "2.0", str(row.effective_from), row=row.name)
			data = policies.save_version(assessment.name, "2.0", str(row.effective_from), row=row.name, editorial="1")
		corrected = next(v for v in data["versions"] if v["name"] == row.name)
		self.assertIn(before, corrected["corrections"])

	def test_a_version_still_to_come_is_not_shown_as_in_force(self):
		frappe.set_user("Administrator")
		doc = frappe.get_doc("Institutional Policy", {"code": "ACA-001"})
		doc.versions = [v for v in doc.versions if v.version == "3.0"]
		doc.save(ignore_permissions=True)
		frappe.set_user(LECTURER)
		data = policies.policy(doc.name)
		self.assertTrue(data["not_yet_in_force"])

	def test_reviews_falling_due_show_on_the_keepers_home(self):
		states = {p.title: pol.review_state(p.next_review) for p in pol.due_for_review()}
		self.assertEqual(states.get("Admission Policy"), pol.OVERDUE)
		self.assertEqual(states.get("Student Disciplinary Code"), pol.DUE)
		from educore.api.v1 import dashboard

		for keeper in (REGISTRAR, QA):
			frappe.set_user(keeper)
			labels = [i["label"] for i in dashboard._work()]
			self.assertIn("Policies overdue", labels)
		frappe.set_user(LECTURER)
		self.assertNotIn("Policies overdue", [i["label"] for i in dashboard._work()])

	def test_the_registrar_and_quality_assurance_keep_the_register(self):
		for keeper in (REGISTRAR, QA):
			frappe.set_user(keeper)
			data = policies.save_policy(title=f"Research Ethics Policy {keeper[:3]}", category="Academic", approving_committee="Senate", next_review="2029-01-31")
			self.assertTrue(data["can_edit"])
			self.assertEqual(data["status"], pol.ACTIVE)
			data = policies.set_status(data["name"], pol.WITHDRAWN)
			self.assertTrue(data["withdrawn_on"])
		self.assertRaises(frappe.ValidationError, policies.save_policy, title="X", category="Astrology")
		frappe.set_user(LECTURER)
		self.assertRaises(frappe.PermissionError, policies.save_policy, title="Mine", category="Academic")

	def test_a_version_cites_a_resolution_of_the_approving_committee(self):
		frappe.set_user(REGISTRAR)
		fees = frappe.get_doc("Institutional Policy", {"code": "FIN-004"})
		senate_resolution = frappe.db.get_value("Committee Resolution", {"reference": "SEN/2026/11"})
		fees.versions[0].resolution = senate_resolution  # the fee policy is Council's
		self.assertRaises(frappe.ValidationError, fees.save, ignore_permissions=True)

	def test_a_student_downloads_the_version_in_force(self):
		frappe.set_user(STUDENT)
		assessment = frappe.db.get_value("Institutional Policy", {"code": "ACA-001"})
		policies.document(assessment)
		self.assertTrue(frappe.local.response.filecontent.startswith(b"%PDF"))
		self.assertIn("v2.0", frappe.local.response.filename)
		leave = frappe.db.get_value("Institutional Policy", {"code": "HR-003"})
		self.assertRaises(frappe.PermissionError, policies.document, leave)

	def test_a_resolution_is_rescinded_not_deleted(self):
		frappe.set_user(SECRETARY)
		data = committees.save_resolution(BOARD, "FB-FST/2026/10", "2026-11-05", "Recorded against the wrong meeting")
		name = next(r["name"] for r in data["resolutions"] if r["reference"] == "FB-FST/2026/10")
		self.assertRaises(frappe.ValidationError, committees.rescind_resolution, name, " ")
		data = committees.rescind_resolution(name, "Recorded in error")
		row = next(r for r in data["resolutions"] if r["name"] == name)
		self.assertEqual(row["status"], com.RESCINDED)
		# no longer offered to cite, nor reused
		self.assertNotIn(name, [r["value"] for r in committees.resolutions(BOARD)])
		self.assertRaises(frappe.ValidationError, com.resolution, BOARD, "FB-FST/2026/10", "2026-11-05", "x")

	def test_a_members_term_ends_they_are_not_removed(self):
		frappe.set_user(REGISTRAR)
		data = committees.committee(BOARD)
		members = data["members"]
		self.assertRaises(frappe.ValidationError, committees.save_committee, BOARD, kind="Faculty board", faculty=data["faculty"], members=members[1:])
		ended = [{**members[-1], "until": "2026-11-30"}, *members[:-1]]
		data = committees.save_committee(BOARD, kind="Faculty board", faculty=data["faculty"], members=ended)
		self.assertEqual(len(data["members"]), len(members))
		self.assertFalse(next(m for m in data["members"] if m["name"] == members[-1]["name"])["in_office"])

	def test_an_accreditation_record_entered_in_error_is_kept(self):
		from educore.academics import accreditation as acc
		from educore.api.v1 import accreditation

		frappe.set_user(QA)
		programme = "Bachelor of Computer Science"
		data = accreditation.save_record(programme, body="Namibia Qualifications Authority", status=acc.WITHDRAWN, valid_from="2026-12-01", reference="NQA/W/9")
		self.assertEqual(data["state"], acc.LAPSED)
		wrong = next(r["name"] for r in data["records"] if r["reference"] == "NQA/W/9")
		self.assertRaises(frappe.ValidationError, accreditation.void_record, wrong, "")
		data = accreditation.void_record(wrong, "Another programme's letter")
		self.assertNotIn(wrong, [r["name"] for r in data["records"]])
		self.assertEqual(data["state"], acc.CURRENT)
		self.assertTrue(frappe.db.exists("Programme Accreditation", wrong))
