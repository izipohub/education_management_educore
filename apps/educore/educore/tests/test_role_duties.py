"""The duties of the role review of 17 December 2026 that were missing or weak: Home queues for the offices that decide
admissions, enrolment, registrations, examination timetables and graduation; the auditor reading marks and every change
made after submission; the Registry correcting a student's particulars; and the faculty proposing new courses and
programmes, with offerings and the university's structure kept in EduCore rather than by ICT."""

import frappe
from frappe.tests import IntegrationTestCase

from educore.academics import catalogue_setup as catalogue
from educore.academics import particulars
from educore.access import approvals, audit
from educore.api.v1 import dashboard

D = "@educore.localhost"
REGISTRAR = "registrar" + D
REGISTRY = "registry-officer" + D
AUDITOR = "internal-auditor" + D
DEAN = "dean.fst" + D
OTHER_DEAN = "dean.fcm" + D
FACULTY_OFFICER = "faculty-officer.fst.whk" + D
HOD = "head-of-department.comp" + D
LECTURER = "lecturer.comp.whk" + D
STUDENT = "student1.whk" + D


def _pdf() -> bytes:
	from io import BytesIO

	from pypdf import PdfWriter

	writer = PdfWriter()
	writer.add_blank_page(72, 72)
	out = BytesIO()
	writer.write(out)
	return out.getvalue()


class TestRoleDuties(IntegrationTestCase):
	def setUp(self):
		self.student = frappe.db.get_value("Student", {"user": STUDENT}, "name")
		self.comp = frappe.db.get_value("Department", {"educore_unit_code": "COMP"}, "name")
		if not self.student or not self.comp or not frappe.db.exists("User", DEAN):
			self.skipTest("run the demo setup first")
		frappe.set_user("Administrator")
		frappe.db.savepoint("role_duties")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="role_duties")

	# --- 9. Home queues ---------------------------------------------------------------------------------

	def test_admission_deciders_see_applications_waiting_on_home(self):
		frappe.set_user(REGISTRAR)
		labels = {i["label"] for i in dashboard._approval_work(approvals.mine())}
		self.assertIn("Applications to decide", labels)
		self.assertIn("Registrations to approve", labels)

	def test_the_registry_sees_first_years_to_enrol(self):
		frappe.set_user(REGISTRY)
		labels = {i["label"] for i in dashboard._registry_work()}
		self.assertIn("First-year students to enrol", labels)
		self.assertGreaterEqual(dashboard._to_enrol(), 0)

	# --- 12. the auditor and marks ----------------------------------------------------------------------

	def test_the_auditor_reads_marks_and_sees_changes_after_submission(self):
		if not frappe.db.exists("User", AUDITOR):
			self.skipTest("no internal auditor in the demo")
		sheet = frappe.get_all("Mark Sheet", filters={"status": "Submitted"}, fields=["name"], limit=1)
		frappe.set_user(AUDITOR)
		self.assertTrue(frappe.has_permission("Mark Sheet", "read"))
		self.assertFalse(frappe.has_permission("Mark Sheet", "write"))
		self.assertIn(audit.MARKS, audit.events()["kinds"])
		if not sheet:
			return
		frappe.set_user("Administrator")
		doc = frappe.get_doc("Mark Sheet", sheet[0].name)
		if not doc.entries:
			return
		frappe.db.set_value("Mark Sheet", doc.name, "submitted_on", frappe.utils.add_to_date(frappe.utils.now_datetime(), minutes=-5))
		row = doc.entries[0]
		# the record Frappe keeps of a change to the sheet (Version), as a change of the exam mark after submission makes it
		frappe.get_doc(
			{
				"doctype": "Version",
				"ref_doctype": "Mark Sheet",
				"docname": doc.name,
				"data": frappe.as_json({"row_changed": [["entries", 0, row.name, [["exam_mark", "50", "65"]]]]}),
			}
		).insert(ignore_permissions=True)
		frappe.set_user(AUDITOR)
		events = [e for e in audit.events()["rows"] if e["kind"] == audit.MARKS]
		self.assertTrue(any(doc.student_group in (e.get("detail") or "") for e in events))

	# --- 3. correcting particulars ----------------------------------------------------------------------

	def _correct(self, changes, reason="Birth certificate shows the right spelling", upload=None, no_file=False):
		return particulars.correct(self.student, changes, reason, None if no_file else (upload or (_pdf(), "certificate.pdf")))

	def test_only_the_registry_corrects_particulars(self):
		for user in (LECTURER, STUDENT):
			frappe.set_user(user)
			self.assertRaises(frappe.PermissionError, self._correct, {"first_name": "Annah"})

	def test_a_correction_needs_a_reason_a_document_and_a_real_change(self):
		frappe.set_user(REGISTRAR)
		first = particulars.current(self.student)["first_name"]
		self.assertRaises(frappe.ValidationError, self._correct, {"first_name": "Annah"}, reason=" ")
		self.assertRaises(frappe.ValidationError, self._correct, {"first_name": "Annah"}, no_file=True)
		self.assertRaises(frappe.ValidationError, self._correct, {"first_name": "Annah"}, upload=(b"x", "virus.exe"))
		self.assertRaises(frappe.ValidationError, self._correct, {"first_name": first})
		self.assertRaises(frappe.ValidationError, self._correct, {"first_name": ""})
		self.assertRaises(frappe.ValidationError, self._correct, {"date_of_birth": "2999-01-01"})
		self.assertRaises(frappe.ValidationError, self._correct, {"educore_programme": "X"})

	def test_a_correction_changes_the_record_and_keeps_the_before_and_after(self):
		frappe.set_user(REGISTRAR)
		before = particulars.current(self.student)["first_name"]
		correction = self._correct({"first_name": before + "a"})
		self.assertEqual(frappe.db.get_value("Student", self.student, "first_name"), before + "a")
		self.assertEqual(correction.changes[0].before, before)
		self.assertEqual(correction.changes[0].after, before + "a")
		self.assertTrue(correction.document)
		self.assertIn(correction.name, [h["name"] for h in particulars.history(self.student)])

	def test_corrections_are_not_written_through_the_rest_api(self):
		frappe.set_user(REGISTRAR)
		doc = frappe.get_doc({"doctype": particulars.DOCTYPE, "student": self.student, "reason": "x"})
		self.assertRaises(frappe.PermissionError, doc.insert, ignore_permissions=True)

	# --- 1. the catalogue -------------------------------------------------------------------------------

	def _proposal(self, kind="Course", code="CMP2999", user=FACULTY_OFFICER, **extra):
		frappe.set_user(user)
		data = {"title": f"Test {code}", "code": code, "credits": 12, "nqf_level": 6, "department": self.comp, "rationale": "Industry asks for it", **extra}
		return catalogue.propose(kind, data)

	def test_the_faculty_proposes_and_the_dean_approves_a_course(self):
		proposal = self._proposal()
		self.assertEqual(proposal.status, catalogue.PROPOSED)
		frappe.set_user(DEAN)
		self.assertTrue(any(p["name"] == proposal.name and p["can_decide"] for p in catalogue.proposals()))
		self.assertGreaterEqual(catalogue.waiting(), 1)
		done = catalogue.approve(proposal.name)
		self.assertEqual(done.status, catalogue.APPROVED)
		self.assertEqual(frappe.db.get_value("Course", done.created_name, "educore_course_code"), "CMP2999")
		# a second proposal for the same code is refused
		self.assertRaises(frappe.ValidationError, self._proposal)

	def test_a_programme_proposal_creates_the_programme(self):
		proposal = self._proposal("Programme", "BTST", qualification_type=self._qualification(), duration_years=3, study_level="Undergraduate")
		frappe.set_user(DEAN)
		done = catalogue.approve(proposal.name)
		program = frappe.get_doc("Program", done.created_name)
		self.assertEqual(program.educore_programme_code, "BTST")
		self.assertEqual(program.department, self.comp)

	def _qualification(self):
		from educore.setup.custom_fields import QUALIFICATION_TYPES

		return QUALIFICATION_TYPES[0]

	def test_nobody_approves_their_own_proposal_or_one_outside_their_faculty(self):
		proposal = self._proposal(user=DEAN)
		frappe.set_user(DEAN)
		self.assertRaises(frappe.PermissionError, catalogue.approve, proposal.name)
		if frappe.db.exists("User", OTHER_DEAN):
			frappe.set_user(OTHER_DEAN)
			self.assertRaises(frappe.PermissionError, catalogue.approve, proposal.name)
		frappe.set_user(FACULTY_OFFICER)
		self.assertRaises(frappe.PermissionError, catalogue.approve, proposal.name)

	def test_a_returned_proposal_is_changed_and_proposed_again(self):
		proposal = self._proposal()
		frappe.set_user(DEAN)
		self.assertRaises(frappe.ValidationError, catalogue.return_proposal, proposal.name, " ")
		catalogue.return_proposal(proposal.name, "Lower the credits")
		frappe.set_user(FACULTY_OFFICER)
		again = catalogue.propose("Course", {"title": "Test CMP2999", "code": "CMP2999", "credits": 8, "nqf_level": 6, "department": self.comp, "rationale": "Industry asks for it"}, proposal.name)
		self.assertEqual((again.status, again.credits), (catalogue.PROPOSED, 8))
		catalogue.withdraw(proposal.name)
		self.assertEqual(frappe.db.get_value(catalogue.DOCTYPE, proposal.name, "status"), catalogue.WITHDRAWN)

	def test_only_the_faculty_proposes_and_only_for_its_own_units(self):
		for user in (LECTURER, REGISTRY):
			frappe.set_user(user)
			self.assertRaises(frappe.PermissionError, catalogue.propose, "Course", {})
		other = frappe.db.get_value("Department", {"educore_unit_code": "ACCF"}, "name")
		if other:
			frappe.set_user(FACULTY_OFFICER)
			self.assertRaises(frappe.ValidationError, self._proposal, department=other)

	def test_proposals_are_not_written_through_the_rest_api(self):
		frappe.set_user(FACULTY_OFFICER)
		doc = frappe.get_doc({"doctype": catalogue.DOCTYPE, "kind": "Course", "title": "x", "code": "X"})
		self.assertRaises(frappe.PermissionError, doc.insert, ignore_permissions=True)

	def test_offerings_are_opened_and_closed_never_deleted(self):
		program = frappe.get_list("Program", pluck="name", limit=1)
		campus = frappe.db.get_value("Campus", {"campus_code": "OSH"}, "name") or frappe.db.get_value("Campus", {}, "name")
		if not program:
			self.skipTest("no programmes")
		frappe.set_user(REGISTRAR)
		self.assertRaises(frappe.ValidationError, catalogue.save_offering, {"program": program[0], "campus": campus, "mode_of_study": "By post"})
		offering = frappe.db.get_value("Programme Offering", {"program": program[0]}, "name")
		if offering:
			doc = catalogue.save_offering({"intake_capacity": 120, "is_active": 0}, offering)
			self.assertEqual((doc.intake_capacity, doc.is_active), (120, 0))
		frappe.set_user(LECTURER)
		self.assertRaises(frappe.PermissionError, catalogue.save_offering, {"program": program[0]})

	def test_the_registrar_keeps_the_structure(self):
		frappe.set_user(FACULTY_OFFICER)
		self.assertRaises(frappe.PermissionError, catalogue.save_unit, {"unit_type": "Academic Department"})
		self.assertRaises(frappe.PermissionError, catalogue.save_campus, {"campus_name": "X"})
		frappe.set_user(REGISTRAR)
		faculty = frappe.db.get_value("Department", {"educore_unit_code": "FST"}, "name")
		unit = catalogue.save_unit({"department_name": "Department of Data Science", "code": "DSCI", "unit_type": "Academic Department", "parent_department": faculty, "campuses": []})
		self.assertEqual(frappe.db.get_value("Department", unit.name, "educore_unit_code"), "DSCI")
		self.assertRaises(frappe.ValidationError, catalogue.save_unit, {"department_name": "Another", "code": "DSCI", "unit_type": "Academic Department"})
		closed = catalogue.save_unit({"department_name": "Department of Data Science", "code": "DSCI", "unit_type": "Academic Department", "parent_department": faculty, "disabled": 1}, unit.name)
		self.assertEqual(closed.disabled, 1)


HR = "hr-officer" + D
HR_MANAGER = "hr-manager" + D
BURSAR = "bursar" + D


class TestStaffAccess(IntegrationTestCase):
	"""2. Staff access asked for by HR, confirmed by the side it belongs to, and closed when staff leave"""

	def setUp(self):
		from educore.staff import access

		self.access = access
		self.employee = frappe.db.get_value("Employee", {"user_id": LECTURER, "status": "Active"}, "name")
		self.whk = frappe.db.get_value("Campus", {"campus_code": "WHK"}, "name")
		if not self.employee or not frappe.db.exists("User", HR):
			self.skipTest("run the demo setup first")
		frappe.set_user("Administrator")
		frappe.db.savepoint("staff_access")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="staff_access")

	def _ask(self, position="Registry Officer", action="Give", user=HR, **extra):
		frappe.set_user(user)
		return self.access.request(self.employee, position, action, extra.get("campuses", [self.whk]), extra.get("units", []), "Covers the registry desk")

	def test_hr_asks_and_the_registrar_confirms_an_academic_position(self):
		request = self._ask()
		self.assertEqual(request.approval, "access_academic")
		for user in (BURSAR, HR):
			frappe.set_user(user)
			self.assertRaises(frappe.PermissionError, self.access.confirm, request.name)
		frappe.set_user(REGISTRAR)
		self.access.confirm(request.name)
		self.assertIn("Registry Officer", self.access._held(LECTURER))
		self.assertIn("Registry Officer", frappe.get_roles(LECTURER))
		self.assertTrue(frappe.db.exists("User Permission", {"user": LECTURER, "allow": "Campus", "for_value": self.whk}))

	def test_finance_positions_are_confirmed_by_the_bursar(self):
		request = self._ask("Cashier")
		self.assertEqual(request.approval, "access_finance")
		frappe.set_user(REGISTRAR)
		self.assertRaises(frappe.PermissionError, self.access.confirm, request.name)
		frappe.set_user(BURSAR)
		self.access.confirm(request.name)
		self.assertIn("Cashier", self.access._held(LECTURER))

	def test_removing_a_position_keeps_the_roles_others_give(self):
		first = self._ask()
		frappe.set_user(REGISTRAR)
		self.access.confirm(first.name)
		request = self._ask("Registry Officer", "Remove")
		frappe.set_user(REGISTRAR)
		self.access.confirm(request.name)
		roles = frappe.get_roles(LECTURER)
		self.assertNotIn("Registry Officer", roles)
		self.assertIn("Lecturer", roles)
		self.assertIn("University Staff", roles)

	def test_who_may_ask(self):
		frappe.set_user(STUDENT)
		self.assertRaises(frappe.PermissionError, self.access.request, self.employee, "Registry Officer", "Give", [], [], "x")
		frappe.set_user(REGISTRY)
		self.assertRaises(frappe.PermissionError, self.access.request, self.employee, "Registry Officer", "Give", [], [], "x")
		self.assertRaises(frappe.ValidationError, self._ask, "Student")
		self.assertRaises(frappe.ValidationError, self._ask, "Lecturer")  # already held
		self.assertRaises(frappe.ValidationError, self._ask, "Bursar", "Remove")  # not held
		# a head asks only for academic positions in their own units
		frappe.set_user(HOD)
		self.assertRaises(frappe.PermissionError, self.access.request, self.employee, "Cashier", "Give", [], [self._comp()], "x")
		self.assertEqual(self.access.request(self.employee, "Timetable Officer", "Give", [], [self._comp()], "Builds the timetable").status, "Requested")

	def _comp(self):
		return frappe.db.get_value("Department", {"educore_unit_code": "COMP"}, "name")

	def test_nobody_confirms_access_for_themselves(self):
		frappe.set_user(HR_MANAGER)
		own = frappe.db.get_value("Employee", {"user_id": REGISTRAR}, "name")
		if not own:
			return
		request = self.access.request(own, "Timetable Officer", "Give", [], [], "Extra duty")
		frappe.set_user(REGISTRAR)
		self.assertRaises(frappe.PermissionError, self.access.confirm, request.name)

	def test_a_leaver_loses_their_login_and_positions_on_the_relieving_date(self):
		doc = frappe.get_doc("Employee", self.employee)
		doc.status = "Left"
		doc.relieving_date = frappe.utils.nowdate()
		doc.flags.ignore_permissions = True
		doc.flags.ignore_mandatory = True
		doc.save()
		login = frappe.get_doc("User", LECTURER)
		self.assertFalse(login.enabled)
		self.assertFalse(login.role_profiles)
		self.assertNotIn("Lecturer", frappe.get_roles(LECTURER))
		instructor = frappe.db.get_value("Instructor", {"educore_user": LECTURER}, "status")
		if instructor:
			self.assertEqual(instructor, "Left")

	def test_a_grace_period_keeps_the_login_open(self):
		frappe.db.set_single_value("Institution Settings", "leaver_login_grace_days", 7)
		frappe.db.set_value("Employee", self.employee, {"status": "Left", "relieving_date": frappe.utils.add_days(frappe.utils.nowdate(), -3)})
		self.access.close_leavers()
		self.assertIn("Lecturer", self.access._held(LECTURER))
		frappe.db.set_single_value("Institution Settings", "leaver_login_grace_days", 0)
		self.access.close_leavers()
		self.assertFalse(frappe.db.get_value("User", LECTURER, "enabled"))
		self.assertFalse(self.access._held(LECTURER))

	def test_the_matrix_lists_approvals_nobody_holds(self):
		self.assertIsInstance(approvals.unheld(), list)
		approvals.set_holders("facility_booking", ["Campus Director"])
		holders = approvals.users_holding("facility_booking")
		for user in holders:
			frappe.db.set_value("User", user, "enabled", 0)
		self.assertIn("facility_booking", approvals.unheld())


FINANCIAL_AID = "financial-aid-officer" + D
CASHIER = "cashier" + D


class TestGuardiansAndSponsors(IntegrationTestCase):
	"""4. Guardians see their wards' records (under 18, or shared) and sponsors their students, each on their own page"""

	def setUp(self):
		from educore.academics import guardian_portal
		from educore.finance import sponsor_portal

		self.guardians = guardian_portal
		self.sponsors = sponsor_portal
		self.student = frappe.db.get_value("Student", {"user": STUDENT}, "name")
		self.sponsorship = frappe.db.get_value("Sponsorship", {"status": "Invoiced"}, ["name", "sponsor", "student"], as_dict=True)
		if not self.student or not self.sponsorship or not frappe.db.exists("User", FINANCIAL_AID):
			self.skipTest("run the demo setup first")
		frappe.set_user("Administrator")
		frappe.db.savepoint("portals")
		# an adult student with a guardian who has an email address
		frappe.db.set_value("Student", self.student, "date_of_birth", "2000-01-01")
		self.guardian = frappe.get_doc(
			{"doctype": "Guardian", "guardian_name": "Rauha Test", "email_address": "rauha.guardian@example.com"}
		).insert(ignore_permissions=True).name
		doc = frappe.get_doc("Student", self.student)
		doc.append("guardians", {"guardian": self.guardian, "relation": "Mother"})
		doc.save(ignore_permissions=True)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="portals")

	def _share(self, share=1):
		frappe.db.set_value("Student Guardian", {"parent": self.student, "guardian": self.guardian}, "educore_shares_records", share)

	def test_adult_student_shares_before_a_guardian_is_invited(self):
		frappe.set_user(STUDENT)
		with self.assertRaises(frappe.ValidationError):
			self.guardians.invite(self.student, self.guardian)
		self._share()
		result = self.guardians.invite(self.student, self.guardian)
		self.assertEqual(result["user"], "rauha.guardian@example.com")
		frappe.set_user("Administrator")
		self.assertEqual(frappe.db.get_value("Guardian", self.guardian, "user"), "rauha.guardian@example.com")
		self.assertIn("Guardian", frappe.get_roles("rauha.guardian@example.com"))

	def test_only_the_student_or_the_registry_invites(self):
		self._share()
		frappe.set_user(LECTURER)
		with self.assertRaises(frappe.PermissionError):
			self.guardians.invite(self.student, self.guardian)
		frappe.set_user(REGISTRY)
		self.assertFalse(self.guardians.invite(self.student, self.guardian)["already"])

	def test_guardian_sees_a_ward_only_while_shared(self):
		self._share()
		frappe.set_user(REGISTRY)
		user = self.guardians.invite(self.student, self.guardian)["user"]
		frappe.set_user(user)
		self.assertEqual([w["student"] for w in self.guardians.wards()], [self.student])
		record = self.guardians.ward(self.student)
		self.assertEqual(record["student"]["number"], self.student)
		self.assertIsNotNone(record["fees"])
		other = frappe.db.get_value("Student", {"name": ("!=", self.student), "enabled": 1}, "name")
		with self.assertRaises(frappe.PermissionError):
			self.guardians.ward(other)
		# the student stops sharing: the ward goes
		frappe.set_user("Administrator")
		self._share(0)
		frappe.set_user(user)
		self.assertEqual(self.guardians.wards(), [])
		with self.assertRaises(frappe.PermissionError):
			self.guardians.ward(self.student)

	def test_university_can_keep_fees_from_guardians_and_turn_logins_off(self):
		self._share()
		frappe.set_user(REGISTRY)
		user = self.guardians.invite(self.student, self.guardian)["user"]
		frappe.set_user("Administrator")
		frappe.db.set_single_value("Institution Settings", "guardians_see_fees", 0)
		frappe.set_user(user)
		self.assertIsNone(self.guardians.ward(self.student)["fees"])
		frappe.set_user("Administrator")
		frappe.db.set_single_value("Institution Settings", "guardian_logins", 0)
		frappe.set_user(REGISTRY)
		with self.assertRaises(frappe.ValidationError):
			self.guardians.invite(self.student, self.guardian)

	def test_a_portal_login_never_reopens_a_staff_or_student_login(self):
		from educore.access import portal_logins

		frappe.set_user("Administrator")
		# a staff login, a student's, and a leaver's that HR closed: each refused, and the leaver's stays closed
		self.assertRaises(frappe.ValidationError, portal_logins.give, REGISTRY, "Someone", "Guardian")
		self.assertRaises(frappe.ValidationError, portal_logins.give, STUDENT, "Someone", "Sponsor")
		leaver = frappe.get_all("Employee", filters=[["user_id", "is", "set"], ["user_id", "!=", REGISTRY]], pluck="user_id", limit=1)
		if leaver:
			leaver = leaver[0]
			frappe.db.set_value("Employee", {"user_id": leaver}, {"status": "Left", "relieving_date": "2026-01-31"})
			frappe.db.set_value("User", leaver, "enabled", 0)
			self.assertRaises(frappe.ValidationError, portal_logins.give, leaver, "Someone", "Guardian")
			self.assertEqual(frappe.db.get_value("User", leaver, "enabled"), 0)
		# the guardian invite says so, with the guardian's email on a staff login
		frappe.db.set_value("Guardian", self.guardian, "email_address", REGISTRY)
		self._share()
		frappe.set_user(REGISTRY)
		with self.assertRaises(frappe.ValidationError):
			self.guardians.invite(self.student, self.guardian)

	def test_a_closed_portal_login_opens_again_for_a_new_position(self):
		user = self._sponsor_login()
		self.sponsors.take_login(self.sponsorship.sponsor)
		self.assertEqual(frappe.db.get_value("User", user, "enabled"), 0)
		self.assertEqual(self._sponsor_login(), user)
		self.assertEqual(frappe.db.get_value("User", user, "enabled"), 1)

	def _sponsor_login(self):
		frappe.db.set_value("Sponsor", self.sponsorship.sponsor, "email", "bursaries@nsfaf.example.com")
		frappe.set_user(FINANCIAL_AID)
		return self.sponsors.give_login(self.sponsorship.sponsor)["user"]

	def test_financial_aid_gives_sponsor_logins_and_the_cashier_cannot(self):
		frappe.db.set_value("Sponsor", self.sponsorship.sponsor, "email", "bursaries@nsfaf.example.com")
		frappe.set_user(CASHIER)
		with self.assertRaises(frappe.PermissionError):
			self.sponsors.give_login(self.sponsorship.sponsor)
		user = self._sponsor_login()
		self.assertIn("Sponsor", frappe.get_roles(user))
		self.sponsors.take_login(self.sponsorship.sponsor)
		self.assertNotIn("Sponsor", frappe.get_roles(user))
		self.assertFalse(frappe.db.get_value("Sponsor", self.sponsorship.sponsor, "portal_user"))

	def test_sponsor_sees_its_students_confirms_and_asks_to_end(self):
		user = self._sponsor_login()
		frappe.set_user(user)
		page = self.sponsors.overview()
		self.assertIn(self.sponsorship.student, [s["student"] for s in page["students"]])
		self.sponsors.confirm(self.sponsorship.name)
		with self.assertRaises(frappe.ValidationError):
			self.sponsors.ask_to_end(self.sponsorship.name, "")
		self.sponsors.ask_to_end(self.sponsorship.name, "The student left the programme")
		frappe.set_user("Administrator")
		row = frappe.db.get_value("Sponsorship", self.sponsorship.name, ["sponsor_confirmed_on", "end_reason", "status"], as_dict=True)
		self.assertTrue(row.sponsor_confirmed_on)
		self.assertEqual(row.end_reason, "The student left the programme")
		# ending stays Financial Aid's: the sponsorship is still invoiced, and it waits on their Home
		self.assertEqual(row.status, "Invoiced")
		self.assertGreaterEqual(self.sponsors.end_requests(), 1)
		self.assertTrue(self.sponsors.sees_student(self.sponsorship.student, user))
		self.assertFalse(self.sponsors.sees_student(self.student, user) and self.student != self.sponsorship.student)

	def test_sponsor_cannot_touch_another_sponsors_students(self):
		user = self._sponsor_login()
		frappe.set_user("Administrator")
		other = frappe.get_doc({"doctype": "Sponsor", "sponsor_name": "Another Fund", "sponsor_type": "Bursary"}).insert(ignore_permissions=True)
		frappe.db.set_value("Sponsorship", self.sponsorship.name, "sponsor", other.name)
		frappe.set_user(user)
		with self.assertRaises(frappe.PermissionError):
			self.sponsors.confirm(self.sponsorship.name)
		self.assertNotIn(self.sponsorship.student, [s["student"] for s in self.sponsors.overview()["students"]])

	def test_rules_sections_belong_to_their_offices(self):
		from educore.institution import rules

		frappe.set_user(FINANCIAL_AID)
		rules.save({"sponsors_see_results": 0})
		self.assertFalse(rules.on("sponsors_see_results"))
		with self.assertRaises(frappe.PermissionError):
			rules.save({"heads_request_access": 0})
		frappe.set_user(REGISTRAR)
		rules.save({"heads_request_access": 0, "sponsors_see_results": 1})
		self.assertFalse(rules.on("heads_request_access"))
		self.assertTrue(rules.on("sponsors_see_results"))


ACCOMMODATION = "accommodation-officer.whk" + D
STUDENT2 = "student2.whk" + D


class TestResidences(IntegrationTestCase):
	"""5. Residences: applications placed by the university's priority rules, fees, check-in and check-out"""

	def setUp(self):
		from educore.facilities import residences

		self.res = residences
		self.student = frappe.db.get_value("Student", {"user": STUDENT}, "name")
		self.student2 = frappe.db.get_value("Student", {"user": STUDENT2}, "name")
		if not self.student or not self.student2 or not frappe.db.exists("User", ACCOMMODATION):
			self.skipTest("run the demo setup first")
		frappe.set_user("Administrator")
		frappe.db.savepoint("residences")
		frappe.db.set_value("Student", self.student, {"gender": "Female", "educore_disability": 0})
		frappe.db.set_value("Student", self.student2, {"gender": "Male", "educore_disability": 1})
		self.campus = frappe.db.get_value("Student", self.student, "campus")
		frappe.set_user(ACCOMMODATION)
		self.women = residences.save_residence({"residence_name": "Test Women's Hall", "campus": self.campus, "gender": "Female"})
		self.mixed = residences.save_residence({"residence_name": "Test Mixed Hall", "campus": self.campus, "gender": "Mixed"})
		self.women_room = residences.save_room({"residence": self.women, "room_number": "W1", "beds": 1, "fee": 1500})
		self.mixed_room = residences.save_room({"residence": self.mixed, "room_number": "M1", "beds": 1, "fee": 1200, "accessible": 1})
		self.year = residences._current_year()

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="residences")

	def _apply(self, student, **kw):
		frappe.set_user("Administrator")
		name = self.res.apply(student, self.year, **kw)
		frappe.set_user(ACCOMMODATION)
		return name

	def test_disability_comes_first_and_one_application_a_year(self):
		first = self._apply(self.student, distance_km=10)
		second = self._apply(self.student2, distance_km=10)
		order = [a["name"] for a in self.res.queue(self.year) if a["name"] in (first, second)]
		self.assertEqual(order, [second, first])
		with self.assertRaises(frappe.ValidationError):
			self._apply(self.student)

	def test_allocate_all_respects_gender_and_accessibility_and_charges_the_fee(self):
		women = self._apply(self.student)
		men = self._apply(self.student2)
		self.res.allocate_all(self.year)
		self.assertEqual(frappe.db.get_value("Residence Application", men, "room"), self.mixed_room)
		self.assertEqual(frappe.db.get_value("Residence Application", women, "room"), self.women_room)
		invoice = frappe.db.get_value("Residence Application", women, "fee_invoice")
		self.assertTrue(invoice)
		self.assertEqual(frappe.db.get_value("Sales Invoice", invoice, "grand_total"), 1500)

	def test_a_full_room_and_a_room_for_others_are_refused(self):
		men = self._apply(self.student2)
		with self.assertRaises(frappe.ValidationError):
			self.res.allocate(men, self.women_room)
		self.res.allocate(men, self.mixed_room)
		women = self._apply(self.student)
		with self.assertRaises(frappe.ValidationError):
			self.res.allocate(women, self.mixed_room)

	def test_fee_on_check_in_when_the_university_says_so(self):
		frappe.db.set_single_value("Institution Settings", "residence_fee_when", "On check-in")
		app = self._apply(self.student)
		self.res.allocate(app, self.women_room)
		self.assertFalse(frappe.db.get_value("Residence Application", app, "fee_invoice"))
		self.res.check_in(app)
		self.assertTrue(frappe.db.get_value("Residence Application", app, "fee_invoice"))

	def test_withdrawing_cancels_an_unpaid_fee(self):
		app = self._apply(self.student)
		self.res.allocate(app, self.women_room)
		invoice = frappe.db.get_value("Residence Application", app, "fee_invoice")
		self.res.withdraw(app)
		self.assertEqual(frappe.db.get_value("Sales Invoice", invoice, "docstatus"), 2)
		self.assertEqual(self.res.occupied(self.women_room, self.year), 0)

	def test_damage_on_check_out_holds_until_paid(self):
		from unittest.mock import patch

		from educore.finance import charges, clearance

		app = self._apply(self.student)
		self.res.allocate(app, self.women_room)
		self.res.check_in(app)
		with self.assertRaises(frappe.ValidationError):
			self.res.check_out(app, 300)
		self.res.check_out(app, 300, "Broken window")
		self.assertTrue(frappe.db.get_value("Residence Application", app, "damage_invoice"))
		hold = frappe.db.get_value("Student Hold", {"student": self.student, "office": clearance.ACCOMMODATION, "status": clearance.ACTIVE}, "name")
		self.assertTrue(hold)
		frappe.set_user("Administrator")
		self.res.lift_paid_damage_holds()
		self.assertEqual(frappe.db.get_value("Student Hold", hold, "status"), clearance.ACTIVE)
		with patch.object(charges, "unpaid", return_value=False):
			self.res.lift_paid_damage_holds()
		self.assertEqual(frappe.db.get_value("Student Hold", hold, "status"), clearance.LIFTED)

	def test_only_the_accommodation_officer_allocates(self):
		app = self._apply(self.student)
		frappe.set_user(REGISTRAR)
		with self.assertRaises(frappe.PermissionError):
			self.res.allocate(app, self.women_room)
		with self.assertRaises(frappe.PermissionError):
			self.res.save_room({"residence": self.women, "room_number": "W2", "beds": 2})

	def test_officer_reads_only_applicants_records(self):
		from educore.api.v1 import student_records

		frappe.set_user(ACCOMMODATION)
		with self.assertRaises(frappe.PermissionError):
			student_records.student(self.student)
		self._apply(self.student)
		self.assertEqual(student_records.student(self.student)["name"], self.student)


class TestBursaries(IntegrationTestCase):
	"""6. Bursary schemes: applications, scoring, recommendation, award through the approval matrix, renewal"""

	def setUp(self):
		from educore.finance import bursaries

		self.bur = bursaries
		self.student = frappe.db.get_value("Student", {"user": STUDENT}, "name")
		self.student2 = frappe.db.get_value("Student", {"user": STUDENT2}, "name")
		self.sponsor = frappe.db.get_value("Sponsor", {"disabled": 0}, "name")
		if not self.student or not self.student2 or not self.sponsor or not frappe.db.exists("User", FINANCIAL_AID):
			self.skipTest("run the demo setup first")
		frappe.set_user("Administrator")
		frappe.db.savepoint("bursaries")
		frappe.set_user(FINANCIAL_AID)
		self.scheme = bursaries.save_scheme(
			{"scheme_name": "Test Merit Bursary", "academic_year": "2027", "cover_type": "Percent of fees", "cover_value": 50, "places": 1}
		)
		bursaries.set_status(self.scheme, bursaries.OPEN)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="bursaries")

	def _apply(self, student, scheme=None):
		frappe.set_user("Administrator")
		name = self.bur.apply(student, scheme or self.scheme, "My family cannot pay my fees", ("statement.pdf", _pdf()))
		frappe.set_user(FINANCIAL_AID)
		return name

	def test_a_student_applies_once_with_a_document(self):
		frappe.set_user("Administrator")
		with self.assertRaises(frappe.ValidationError):
			self.bur.apply(self.student, self.scheme, "Please")
		name = self._apply(self.student)
		self.assertTrue(frappe.db.get_value("Bursary Application", name, "document"))
		self.assertIn(self.scheme, [s["name"] for s in self.bur.open_to(self.student)])
		with self.assertRaises(frappe.ValidationError):
			self._apply(self.student)

	def test_recommendations_stop_at_the_number_of_places(self):
		first = self._apply(self.student)
		second = self._apply(self.student2)
		self.bur.score(first, 80)
		self.bur.recommend(first)
		with self.assertRaises(frappe.ValidationError):
			self.bur.recommend(second)
		self.assertEqual(self.bur.applications(self.scheme)[0]["name"], first)

	def test_the_award_holder_awards_and_the_university_waives_the_fees(self):
		app = self._apply(self.student)
		self.bur.recommend(app)
		with self.assertRaises(frappe.PermissionError):
			self.bur.award(app)
		frappe.set_user(BURSAR)
		self.bur.award(app)
		waiver = frappe.db.get_value("Bursary Application", app, "fee_waiver")
		self.assertEqual(frappe.db.get_value("Fee Waiver", waiver, ["status", "waive", "value"]), ("Approved", "Percent of fees", 50))

	def test_a_sponsor_funded_award_becomes_a_sponsorship(self):
		frappe.set_user(FINANCIAL_AID)
		self.bur.save_scheme({"funder": self.sponsor}, self.scheme)
		app = self._apply(self.student)
		self.bur.recommend(app)
		frappe.set_user(BURSAR)
		self.bur.award(app)
		sponsorship = frappe.db.get_value("Bursary Application", app, "sponsorship")
		self.assertEqual(frappe.db.get_value("Sponsorship", sponsorship, ["sponsor", "student", "academic_year"]), (self.sponsor, self.student, "2027"))

	def test_nobody_awards_what_they_recommended(self):
		app = self._apply(self.student)
		frappe.set_user("Administrator")
		frappe.get_doc("User", FINANCIAL_AID).add_roles("Bursar")
		frappe.set_user(FINANCIAL_AID)
		self.bur.recommend(app)
		with self.assertRaises(frappe.PermissionError):
			self.bur.award(app)

	def test_renewal_carries_holders_who_passed(self):
		from unittest.mock import patch

		frappe.set_user("Administrator")
		last = frappe.get_doc(
			{"doctype": "Bursary Application", "scheme": self.scheme, "student": self.student, "academic_year": "2026", "status": "Awarded", "applied_on": frappe.utils.now_datetime()}
		)
		last.flags.educore_write = True
		last.insert(ignore_permissions=True)
		frappe.set_user(FINANCIAL_AID)
		with patch.object(self.bur, "_progress", return_value={"results": 4, "passed": 1, "credits": 12, "modules": [], "pass_rate": 25.0}):
			self.assertEqual(self.bur.renew(self.scheme), 0)
		with patch.object(self.bur, "_progress", return_value={"results": 4, "passed": 4, "credits": 48, "modules": [], "pass_rate": 100.0}):
			self.assertEqual(self.bur.renew(self.scheme), 1)
			self.assertEqual(self.bur.renew(self.scheme), 0)
		renewed = frappe.db.get_value("Bursary Application", {"renewal_of": last.name}, ["status", "academic_year"])
		self.assertEqual(renewed, ("Recommended", "2027"))

	def test_financial_aid_requests_fee_waivers(self):
		from educore.api.v1 import waivers

		frappe.set_user(FINANCIAL_AID)
		self.assertIsInstance(waivers.waivers_list()["rows"], list)


HOD_MATH = "head-of-department.math" + D
EXAMS = "examinations-officer.whk" + D
PAYROLL = "payroll-officer" + D


class TestClaims(IntegrationTestCase):
	"""7. Claims for part-time teaching, marking, invigilation and external examining, paid through payroll"""

	def setUp(self):
		from educore.staff import claims

		self.claims = claims
		frappe.set_user("Administrator")
		if not frappe.db.exists("User", PAYROLL) or not frappe.db.exists("User", EXAMS):
			self.skipTest("run the demo setup first")
		frappe.set_user(LECTURER)
		self.mine = claims.my_classes()
		if not self.mine:
			self.skipTest("the lecturer teaches no class")
		frappe.set_user("Administrator")
		frappe.db.savepoint("claims")
		self.day = "2026-12-01"
		self.other_class = frappe.db.get_value("Student Group", {"name": ("not in", [c.name for c in self.mine]), "group_based_on": "Course"}, "name")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="claims")

	def _teaching(self, hours=4, group=None):
		frappe.set_user(LECTURER)
		return self.claims.submit("Part-time teaching", lines=[{"date": self.day, "student_group": group or self.mine[0].name, "quantity": hours}])

	def test_teaching_is_claimed_for_own_classes_at_the_university_rate(self):
		name = self._teaching(4)
		self.assertEqual(frappe.db.get_value("Staff Claim", name, "total"), 4 * 350)
		with self.assertRaises(frappe.ValidationError):
			self._teaching(2, self.other_class)
		frappe.set_user(LECTURER)
		with self.assertRaises(frappe.ValidationError):
			self.claims.submit("Part-time teaching", lines=[{"date": "2099-01-01", "student_group": self.mine[0].name, "quantity": 1}])

	def test_the_monthly_limit_is_the_universitys(self):
		frappe.db.set_single_value("Institution Settings", "claim_max_teaching_hours", 6)
		self._teaching(4)
		with self.assertRaises(frappe.ValidationError):
			self._teaching(3)

	def test_the_head_of_the_classs_department_verifies(self):
		name = self._teaching()
		frappe.set_user(HOD_MATH)
		with self.assertRaises(frappe.PermissionError):
			self.claims.verify(name)
		frappe.set_user(HOD)
		self.claims.verify(name)
		self.assertEqual(frappe.db.get_value("Staff Claim", name, "status"), "Verified")

	def test_a_returned_claim_is_corrected_and_submitted_again(self):
		name = self._teaching(40)
		frappe.set_user(HOD)
		with self.assertRaises(frappe.ValidationError):
			self.claims.return_claim(name, "")
		self.claims.return_claim(name, "You taught 4 hours, not 40")
		frappe.set_user(LECTURER)
		self.claims.submit("Part-time teaching", lines=[{"date": self.day, "student_group": self.mine[0].name, "quantity": 4}], name=name)
		self.assertEqual(frappe.db.get_value("Staff Claim", name, ["status", "total"]), ("Submitted", 1400))

	def test_an_approved_claim_is_paid_in_payroll(self):
		from educore.staff import payroll

		name = self._teaching(4)
		frappe.set_user(HOD)
		self.claims.verify(name)
		with self.assertRaises(frappe.PermissionError):
			self.claims.approve(name)
		frappe.set_user(BURSAR)
		self.claims.approve(name)
		employee = frappe.db.get_value("Staff Claim", name, "employee")
		frappe.set_user(PAYROLL)
		run = payroll.prepare(self.day)
		line = next(l for l in run.lines if l.employee == employee)
		self.assertEqual(line.claims, 1400)
		self.assertEqual(frappe.db.get_value("Staff Claim", name, "payroll_run"), run.name)
		run.db_set("status", payroll.SUBMITTED)
		frappe.set_user(BURSAR)
		payroll.decide(run.name, True)
		self.assertEqual(frappe.db.get_value("Staff Claim", name, "status"), "Paid")

	def test_invigilation_is_verified_by_the_examinations_officer(self):
		frappe.set_user(LECTURER)
		name = self.claims.submit("Invigilation", lines=[{"date": self.day, "description": "CMP1511 final paper", "quantity": 3}])
		frappe.set_user(HOD)
		with self.assertRaises(frappe.PermissionError):
			self.claims.verify(name)
		frappe.set_user(EXAMS)
		self.claims.verify(name)
		self.assertEqual(frappe.db.get_value("Staff Claim", name, "total"), 3 * 150)

	def test_an_external_examiner_claims_the_appointment_fee_and_finance_pays_it(self):
		from educore.api.v1 import external_examiners

		frappe.set_user(REGISTRAR)
		course = frappe.db.get_value("Student Group", self.mine[0].name, "course")
		row = external_examiners.appoint("claim.examiner@example.com", course, "2026", "Ndapewa Test", "UNAM", fee=4500)
		frappe.set_user("claim.examiner@example.com")
		name = self.claims.submit("External examining", appointment=row["name"])
		self.assertEqual(frappe.db.get_value("Staff Claim", name, ["total", "employee"]), (4500, None))
		with self.assertRaises(frappe.ValidationError):
			self.claims.submit("External examining", appointment=row["name"])
		frappe.set_user(EXAMS)
		self.claims.verify(name)
		frappe.set_user(BURSAR)
		self.claims.approve(name)
		self.assertIn(name, [c["name"] for c in self.claims.queue()["pay"]])
		self.claims.mark_paid(name, "EFT 20261217-01")
		self.assertEqual(frappe.db.get_value("Staff Claim", name, "status"), "Paid")


CASHIER = "cashier.whk" + D
FEES_OFFICER = "student-fees-officer.whk" + D
FINANCE_OFFICER = "finance-officer" + D


class TestFeesOffice(IntegrationTestCase):
	"""8. The fees counter, the cashier's cash-up, and the fees office's corrections approved by Finance"""

	def setUp(self):
		from educore.finance import charges, clearance, corrections, counter

		self.counter, self.corrections, self.charges, self.clearance = counter, corrections, charges, clearance
		frappe.set_user("Administrator")
		self.student = frappe.db.get_value("Student", {"user": STUDENT}, "name")
		self.student2 = frappe.db.get_value("Student", {"user": STUDENT2}, "name")
		if not (self.student and self.student2 and frappe.db.exists("User", CASHIER) and frappe.db.exists("User", FINANCE_OFFICER)):
			self.skipTest("run the demo setup first")
		frappe.db.savepoint("fees_office")
		self.campus = frappe.db.get_value("Student", self.student, "campus")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="fees_office")

	def _charge(self, amount=1000, student=None):
		frappe.set_user("Administrator")
		return self.charges.invoice(student or self.student, self.campus, "Service Fee", "Test charge", amount, "Test")

	def test_a_cashier_receipts_a_payment_and_it_is_booked_to_cash(self):
		invoice = self._charge(400)
		frappe.set_user(CASHIER)
		name = self.counter.take(self.student, "Cash", 400)
		r = frappe.db.get_value("Counter Receipt", name, ["payment_entry", "status", "received_by"], as_dict=True)
		self.assertEqual((r.status, r.received_by), ("Issued", CASHIER))
		pe = frappe.db.get_value("Payment Entry", r.payment_entry, ["docstatus", "paid_to", "paid_amount"], as_dict=True)
		self.assertEqual((pe.docstatus, pe.paid_to, pe.paid_amount), (1, "Cash - EDU", 400))
		self.assertTrue(name.startswith("RCT-"))
		self.assertIn(name, self.counter.receipt_html(name))
		self.assertTrue(self.counter.can_see(name))
		self.assertGreaterEqual(400, frappe.db.get_value("Sales Invoice", invoice, "outstanding_amount") + 0)

	def test_card_payments_need_the_slip_and_cheques_are_the_universitys_choice(self):
		frappe.set_user(CASHIER)
		with self.assertRaises(frappe.ValidationError):
			self.counter.take(self.student, "Card", 100)
		with self.assertRaises(frappe.ValidationError):
			self.counter.take(self.student, "Cheque", 100, "000123")
		frappe.set_user(FEES_OFFICER)
		with self.assertRaises(frappe.PermissionError):
			self.counter.take(self.student, "Cash", 100)

	def test_a_cash_up_with_a_difference_is_explained_and_signed_off_by_finance(self):
		frappe.set_user(CASHIER)
		self.counter.take(self.student, "Cash", 300)
		self.counter.take(self.student2, "Card", 200, "SLIP 88")
		with self.assertRaises(frappe.ValidationError):
			self.counter.cash_up(counted_cash=290, counted_card=200)
		name = self.counter.cash_up(counted_cash=290, counted_card=200, note="Gave N$10 too much change")
		doc = frappe.get_doc("Cash Up", name)
		self.assertEqual((doc.expected_cash, doc.expected_card, doc.variance, doc.receipts), (300, 200, -10, 2))
		with self.assertRaises(frappe.ValidationError):
			self.counter.take(self.student, "Cash", 50)
		frappe.set_user(FINANCE_OFFICER)
		self.assertEqual(self.counter.to_sign(), 1)
		self.counter.return_cash_up(name, "Count the card slips again")
		frappe.set_user(CASHIER)
		self.counter.cash_up(counted_cash=290, counted_card=200, note="Counted again, still N$10 short")
		frappe.set_user(FINANCE_OFFICER)
		self.counter.sign_off(name)
		self.assertEqual(frappe.db.get_value("Cash Up", name, ["status", "signed_off_by"]), ("Signed off", FINANCE_OFFICER))

	def test_a_payment_on_the_wrong_student_is_reversed_and_recorded_for_the_right_one(self):
		frappe.set_user(CASHIER)
		receipt = self.counter.take(self.student, "Cash", 250)
		old = frappe.db.get_value("Counter Receipt", receipt, "payment_entry")
		frappe.set_user(FEES_OFFICER)
		with self.assertRaises(frappe.ValidationError):
			self.corrections.request_reversal(old, "")
		name = self.corrections.request_reversal(old, "Receipted on the wrong student", reassign_to=self.student2)
		with self.assertRaises(frappe.PermissionError):
			self.corrections.approve("Payment Reversal", name)
		frappe.set_user(FINANCE_OFFICER)
		self.assertEqual(self.corrections.to_decide(), 1)
		self.corrections.approve("Payment Reversal", name)
		self.assertEqual(frappe.db.get_value("Payment Entry", old, "docstatus"), 2)
		self.assertEqual(frappe.db.get_value("Counter Receipt", receipt, "status"), "Reversed")
		new = frappe.get_all("Counter Receipt", filters={"student": self.student2, "status": "Issued"}, fields=["payment_entry", "received_by", "amount"])
		self.assertEqual(len(new), 1)
		self.assertEqual((new[0].received_by, new[0].amount), (CASHIER, 250))
		self.assertEqual(frappe.db.get_value("Payment Reversal", name, "new_payment_entry"), new[0].payment_entry)

	def test_the_fees_office_asks_for_a_credit_or_a_charge_and_finance_approves(self):
		invoice = self._charge(600)
		frappe.set_user(FEES_OFFICER)
		with self.assertRaises(frappe.ValidationError):
			self.corrections.request_adjustment(self.student, "Credit", 700, "Too much", invoice=invoice)
		credit = self.corrections.request_adjustment(self.student, "Credit", 150, "Charged for a letter not issued", invoice=invoice)
		charge = self.corrections.request_adjustment(self.student, "Charge", 80, "Replacement card", item="Service Fee")
		frappe.set_user(FINANCE_OFFICER)
		self.corrections.approve("Fee Adjustment", credit)
		self.corrections.decline("Fee Adjustment", charge, "The card office charges this itself")
		self.assertEqual(frappe.db.get_value("Sales Invoice", invoice, "outstanding_amount"), 450)
		self.assertTrue(frappe.db.get_value("Fee Adjustment", credit, "credit_note"))
		self.assertEqual(frappe.db.get_value("Fee Adjustment", charge, "status"), "Declined")

	def test_a_kept_payment_arrangement_clears_the_debt_it_covers(self):
		from frappe.utils import add_days, nowdate

		self._charge(900)
		frappe.db.set_single_value("Registration Settings", "clearance_max_owing", 0)
		owed = self.clearance.owing(self.student)
		self.assertTrue(any("Fees owing" in r for r in self.clearance.status(self.student)["reasons"]))
		frappe.set_user(FEES_OFFICER)
		with self.assertRaises(frappe.ValidationError):
			self.corrections.request_arrangement(self.student, [{"due_date": add_days(nowdate(), 400), "amount": owed}], "Too long")
		first = round(owed / 2, 2)
		name = self.corrections.request_arrangement(
			self.student,
			[{"due_date": add_days(nowdate(), 10), "amount": first}, {"due_date": add_days(nowdate(), 40), "amount": owed - first}],
			"Lost a part-time job",
		)
		frappe.set_user(FINANCE_OFFICER)
		self.corrections.approve("Payment Arrangement", name)
		frappe.set_user("Administrator")
		status = self.clearance.status(self.student)
		self.assertEqual(status["arranged"], owed)
		self.assertFalse(any("Fees owing" in r for r in status["reasons"]))
		# the first instalment passes unpaid: the arrangement no longer covers the debt
		row = frappe.get_doc("Payment Arrangement", name).instalments[0]
		frappe.db.set_value("Payment Arrangement Instalment", row.name, "due_date", add_days(nowdate(), -1))
		self.assertEqual(self.corrections.covered(self.student), 0)
		self.corrections.review_arrangements()
		self.assertEqual(frappe.db.get_value("Payment Arrangement", name, "state"), "Behind")
		frappe.set_user(FEES_OFFICER)
		self.assertEqual(self.corrections.behind(), 1)


EXAMS_OSH = "examinations-officer.osh" + D
PAPER = "hh9sf23c92"  # CMP1521 WHK 2026 on 23 November, invigilated by the Windhoek computing lecturer


class TestAcademicIntegrity(IntegrationTestCase):
	"""10 and 14. The paper's sitting register, and academic misconduct decided by the faculty"""

	def setUp(self):
		from educore.academics import integrity

		self.integrity = integrity
		frappe.set_user("Administrator")
		self.student = frappe.db.get_value("Student", {"user": STUDENT}, "name")
		if not (self.student and frappe.db.exists("Examination Paper", PAPER) and frappe.db.exists("User", EXAMS)):
			self.skipTest("run the demo setup first")
		frappe.db.savepoint("integrity")
		self.group = frappe.db.get_value("Examination Paper", PAPER, "student_group")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="integrity")

	def _register(self, user=LECTURER):
		frappe.set_user(user)
		return self.integrity.open_register(PAPER)

	def test_only_the_invigilators_and_the_campus_exams_office_keep_the_register(self):
		for user in (STUDENT, DEAN, EXAMS_OSH):
			if frappe.db.exists("User", user):
				frappe.set_user(user)
				self.assertRaises(frappe.PermissionError, self.integrity.open_register, PAPER)
		reg = self._register()
		self.assertEqual(reg.status, "Draft")
		self.assertIn(self.student, {e.student for e in reg.entries})
		self.assertTrue(all(e.attendance == "Present" for e in reg.entries))
		frappe.set_user(EXAMS)
		self.assertEqual(self.integrity.open_register(PAPER).name, reg.name)

	def test_filing_marks_absences_and_opens_a_case_for_suspected_cheating(self):
		sheet = frappe.db.get_value("Mark Sheet", {"student_group": self.group}, "name")
		frappe.db.set_value("Mark Sheet", sheet, "status", "Draft")
		frappe.db.sql("update `tabMark Sheet Entry` set exam_mark = '', absent = 0 where parent = %s", sheet)
		cheat = frappe.db.get_value("Student", {"name": ("!=", self.student), "campus": frappe.db.get_value("Student", self.student, "campus")}, "name")
		group = frappe.get_doc("Student Group", self.group)
		frappe.get_doc({"doctype": "Student Group Student", "parent": group.name, "parenttype": "Student Group", "parentfield": "students", "student": cheat, "active": 1, "group_roll_number": 99}).db_insert()
		reg = self._register()
		self.assertRaises(
			frappe.ValidationError, self.integrity.save_register, reg.name, incidents=[{"kind": "Suspected misconduct", "description": "Notes"}]
		)
		self.integrity.save_register(
			reg.name,
			entries=[{"student": self.student, "attendance": "Absent"}],
			incidents=[
				{"kind": "Suspected misconduct", "misconduct_kind": "Unauthorised material", "student": cheat, "at": "09:40", "description": "Notes under the answer book"},
				{"kind": "Error in the paper", "description": "Question 3 refers to a missing table"},
			],
		)
		out = self.integrity.file_register(reg.name)
		reg = out["register"]
		self.assertEqual((reg.status, reg.chief_invigilator, reg.absent), ("Filed", LECTURER, 1))
		self.assertEqual(out["marked_absent"], 1)
		self.assertEqual(frappe.db.get_value("Mark Sheet Entry", {"parent": sheet, "student": self.student}, "absent"), 1)
		case = frappe.get_doc("Academic Misconduct Case", reg.incidents[0].misconduct_case)
		self.assertEqual((case.student, case.status, case.assessment, case.reported_by), (cheat, "Reported", "Examination", LECTURER))
		self.assertRaises(frappe.ValidationError, self.integrity.save_register, reg.name, remarks="late")
		frappe.set_user(LECTURER)
		self.assertRaises(frappe.PermissionError, self.integrity.reopen_register, reg.name, "Wrong student")
		frappe.set_user(EXAMS)
		self.integrity.reopen_register(reg.name, "Wrong student absent")
		frappe.set_user(LECTURER)
		self.integrity.save_register(reg.name, incidents=[{"name": reg.incidents[0].name}])
		again = self.integrity.file_register(reg.name)
		self.assertEqual(again["cases"], 0)
		self.assertEqual(frappe.db.count("Academic Misconduct Case", {"register": reg.name}), 1)

	def test_the_rules_can_leave_marks_and_cases_alone(self):
		frappe.db.set_single_value("Institution Settings", "register_marks_absent", 0)
		frappe.db.set_single_value("Institution Settings", "incidents_open_cases", 0)
		sheet = frappe.db.get_value("Mark Sheet", {"student_group": self.group}, "name")
		frappe.db.set_value("Mark Sheet", sheet, "status", "Draft")
		reg = self._register()
		self.integrity.save_register(
			reg.name,
			entries=[{"student": self.student, "attendance": "Absent"}],
			incidents=[{"kind": "Suspected misconduct", "misconduct_kind": "Copying", "student": self.student, "description": "x"}],
		)
		out = self.integrity.file_register(reg.name)
		self.assertEqual((out["marked_absent"], out["cases"]), (0, 0))

	def _case(self, user=LECTURER):
		frappe.set_user(user)
		return self.integrity.report(self.student, self.group, "Assignment 2", "Plagiarism", "Copied from a classmate's report", frappe.utils.nowdate())

	def test_the_lecturer_reports_and_the_dean_of_the_faculty_decides(self):
		frappe.set_user(STUDENT)
		self.assertRaises(frappe.PermissionError, self.integrity.report, self.student, self.group, "A", "Plagiarism", "x", frappe.utils.nowdate())
		case = self._case()
		self.assertTrue(self.integrity.can_see(case, STUDENT))
		frappe.set_user(EXAMS)
		self.integrity.investigate(case.name, "Both reports match word for word", "I worked with my classmate")
		for user in (LECTURER, EXAMS, OTHER_DEAN):
			if frappe.db.exists("User", user):
				frappe.set_user(user)
				self.assertRaises(frappe.PermissionError, self.integrity.decide, case.name, "Responsible", "Warning", "x")
		frappe.set_user(DEAN)
		self.assertRaises(frappe.ValidationError, self.integrity.decide, case.name, "Responsible", "Expelled", "x")
		case = self.integrity.decide(case.name, "Responsible", "Zero for the assessment", "The two reports are the same")
		self.assertEqual((case.status, case.to_apply), ("Decided", 1))
		frappe.set_user(STUDENT)
		self.assertNotIn("investigation_note", self.integrity.describe(case))
		frappe.set_user(LECTURER)
		self.assertRaises(frappe.PermissionError, self.integrity.mark_applied, case.name, "Done")
		frappe.set_user(EXAMS)
		self.assertIn(case.name, [c["name"] for c in self.integrity.cases("apply")])
		self.integrity.mark_applied(case.name, "Assignment 2 set to 0 on the mark sheet")
		self.assertEqual(self.integrity.to_apply(), 0)

	def test_a_zero_for_a_published_examination_goes_to_the_examination_board(self):
		sheet = frappe.db.get_value("Mark Sheet", {"student_group": self.group}, "name")
		entry = frappe.db.get_value("Mark Sheet Entry", {"parent": sheet, "student": self.student}, "name") if sheet else None
		if not entry:
			self.skipTest("the demo class has no mark sheet for the student")
		case = self._case()
		case.db_set("paper", PAPER)
		frappe.set_user(DEAN)
		case = self.integrity.decide(case.name, "Responsible", "Zero for the assessment", "Notes brought into the examination")
		frappe.set_user("Administrator")
		frappe.db.set_value("Mark Sheet", sheet, "status", "Draft")
		self.assertFalse(self.integrity.can_amend(case, EXAMS))
		frappe.db.set_value("Mark Sheet Entry", entry, {"ca_mark": "60", "exam_mark": "70", "absent": 0})
		frappe.db.set_value("Mark Sheet", sheet, "status", "Published")
		frappe.set_user(LECTURER)
		self.assertRaises(frappe.PermissionError, self.integrity.raise_amendment, case.name)
		frappe.set_user(EXAMS)
		self.assertTrue(self.integrity.can_amend(case))
		case = self.integrity.raise_amendment(case.name)
		amendment = frappe.get_doc("Result Amendment", case.result_amendment)
		self.assertEqual((amendment.kind, amendment.status, amendment.student), ("Correction", "Requested", self.student))
		self.assertEqual((float(amendment.old_exam_mark), float(amendment.new_exam_mark)), (70, 0))
		self.assertTrue(case.applied_on)
		self.assertFalse(self.integrity.can_amend(case))

	def test_a_dean_does_not_decide_a_case_they_reported_and_referral_opens_a_disciplinary_case(self):
		case = self._case(DEAN)
		frappe.set_user(DEAN)
		self.assertFalse(self.integrity.can_decide(case))
		frappe.set_user("Administrator")
		case = self.integrity.decide(case.name, "Responsible", "Referred to discipline", "Second offence")
		self.assertTrue(case.disciplinary_case)
		self.assertEqual(frappe.db.get_value("Disciplinary Case", case.disciplinary_case, "student"), self.student)
		self.assertEqual(case.to_apply, 0)

	def test_the_university_chooses_which_sanctions_the_faculty_may_give(self):
		frappe.db.set_single_value("Institution Settings", "misconduct_fail_module", 0)
		self.assertNotIn("Module failed", self.integrity.sanctions())
		case = self._case()
		frappe.set_user(DEAN)
		self.assertRaises(frappe.ValidationError, self.integrity.decide, case.name, "Responsible", "Module failed", "x")
		case = self.integrity.decide(case.name, "Not responsible", None, "The work is the student's own")
		self.assertEqual(case.status, "Dismissed")

	def test_records_are_not_written_through_the_rest_api(self):
		frappe.set_user(EXAMS)
		doc = frappe.get_doc({"doctype": "Academic Misconduct Case", "student": self.student, "student_group": self.group, "assessment": "x", "kind": "Other", "incident_date": frappe.utils.nowdate(), "description": "x"})
		self.assertRaises(frappe.PermissionError, doc.insert, ignore_permissions=True)


SAO_WHK = "student-affairs-officer.whk" + D
STUDENT_OSH = "student1.osh" + D


class TestAnnouncements(IntegrationTestCase):
	"""11. Announcements to groups of students, within the sender's reach"""

	def setUp(self):
		from educore.institution import announcements

		self.a = announcements
		frappe.set_user("Administrator")
		self.student = frappe.db.get_value("Student", {"user": STUDENT}, "name")
		self.osh = frappe.db.get_value("Student", {"user": STUDENT_OSH}, "name")
		if not (self.student and self.osh and frappe.db.exists("User", SAO_WHK)):
			self.skipTest("run the demo setup first")
		frappe.db.savepoint("announcements")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="announcements")

	def _send(self, user, **data):
		frappe.set_user(user)
		doc = self.a.save_draft({"title": "Test notice", "message": "Lectures resume on Monday.", **data})
		return self.a.publish(doc.name)

	def test_student_affairs_reaches_only_its_campus(self):
		doc = self._send(SAO_WHK, audience="All students")
		reached = set(frappe.parse_json(doc.students))
		self.assertIn(self.student, reached)
		self.assertNotIn(self.osh, reached)
		self.assertTrue(frappe.db.exists("EduCore Notification", {"user": STUDENT, "reference_name": doc.name}))
		frappe.set_user(STUDENT)
		self.assertIn(doc.name, [x["name"] for x in self.a.for_student()])
		frappe.set_user(STUDENT_OSH)
		self.assertNotIn(doc.name, [x["name"] for x in self.a.for_student()])
		frappe.set_user(SAO_WHK)
		self.assertRaises(frappe.PermissionError, self.a.save_draft, {"title": "x", "message": "y", "audience": "Class", "student_group": "x"})

	def test_a_dean_writes_to_their_faculty_only(self):
		frappe.set_user(DEAN)
		self.assertRaises(frappe.PermissionError, self.a.save_draft, {"title": "x", "message": "y", "audience": "All students"})
		fst = frappe.db.get_value("Department", {"educore_unit_code": "FST"}, "name") or self.a.options()["faculties"][0]
		doc = self._send(DEAN, audience="Faculty", faculty=fst)
		reached = set(frappe.parse_json(doc.students))
		self.assertIn(self.student, reached)
		nursing = frappe.db.get_value("Student", {"user": STUDENT2}, "name")
		self.assertNotIn(nursing, reached)

	def test_a_lecturer_writes_to_their_own_class(self):
		from educore.academics import lecturers, timetable

		mine = set(lecturers.instructors_of(LECTURER))
		member_of = frappe.get_all("Student Group Student", filters={"student": self.student, "active": 1}, pluck="parent")
		groups = frappe.get_all("Student Group", filters={"name": ("in", member_of or [""]), "group_based_on": "Course"}, pluck="name")
		group = next((g for g in groups if mine & set(timetable.lecturers(g))), None)
		if not group:
			self.skipTest("no class of this lecturer has the demo student")
		doc = self._send(LECTURER, audience="Class", student_group=group)
		self.assertIn(self.student, frappe.parse_json(doc.students))
		other = frappe.db.get_value("Student Group", {"name": ("like", "%OSH%"), "group_based_on": "Course"}, "name")
		frappe.set_user(LECTURER)
		draft = self.a.save_draft({"title": "x", "message": "y", "audience": "Class", "student_group": other})
		self.assertEqual(draft.recipients, 0)
		self.assertRaises(frappe.ValidationError, self.a.publish, draft.name)
		frappe.db.set_single_value("Institution Settings", "announcements_lecturers", 0)
		self.assertFalse(self.a.can_send(LECTURER))

	def test_withdrawing_takes_it_back_and_reads_are_counted(self):
		doc = self._send(SAO_WHK, audience="Campus", campus=frappe.db.get_value("Student", self.student, "campus"))
		frappe.db.set_value("EduCore Notification", {"user": STUDENT, "reference_name": doc.name}, "read", 1)
		self.assertEqual(self.a.read_count(doc.name), 1)
		frappe.set_user(DEAN)
		self.assertRaises(frappe.PermissionError, self.a.withdraw, doc.name)
		frappe.set_user(SAO_WHK)
		self.a.withdraw(doc.name)
		frappe.set_user(STUDENT)
		self.assertNotIn(doc.name, [x["name"] for x in self.a.for_student()])
		self.assertEqual(frappe.db.count("EduCore Notification", {"reference_name": doc.name, "read": 0}), 0)

	def test_guardians_see_only_what_is_meant_for_them(self):
		plain = self._send(SAO_WHK, audience="All students")
		shared = self._send(SAO_WHK, audience="All students", to_guardians=1)
		seen = [x["name"] for x in self.a.for_guardians_of(self.student)]
		self.assertIn(shared.name, seen)
		self.assertNotIn(plain.name, seen)
		frappe.db.set_single_value("Institution Settings", "announcements_to_guardians", 0)
		self.assertEqual(self.a.for_guardians_of(self.student), [])

	def test_texts_only_where_the_university_allows_them(self):
		frappe.set_user(SAO_WHK)
		doc = self.a.save_draft({"title": "x", "message": "y", "audience": "All students", "by_text": 1})
		self.assertEqual(doc.by_text, 0)

	def test_announcements_are_not_written_through_the_rest_api(self):
		doc = frappe.get_doc({"doctype": "Announcement", "title": "x", "message": "y", "audience": "All students"})
		self.assertRaises(frappe.PermissionError, doc.insert, ignore_permissions=True)


HR_MANAGER = "hr-manager" + D
MATHS_LECTURER = "lecturer.math.whk" + D
MANAGEMENT_HOD = "head-of-department.mgmt" + D


class TestPostRequests(IntegrationTestCase):
	"""13. A head requests a post from the department's workload; the Dean and HR decide; a panel scores applicants"""

	def setUp(self):
		from educore.staff import recruitment

		self.r = recruitment
		frappe.set_user("Administrator")
		for user in (HOD, DEAN, OTHER_DEAN, HR_MANAGER, LECTURER, MATHS_LECTURER):
			if not frappe.db.exists("User", user):
				self.skipTest("run the demo setup first")
		frappe.db.savepoint("recruitment")
		if not frappe.db.exists("Designation", "Lecturer"):
			frappe.get_doc({"doctype": "Designation", "designation_name": "Lecturer"}).insert(ignore_permissions=True)
		self.computing = frappe.db.get_value("Instructor", {"educore_user": LECTURER}, "department")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="recruitment")

	def _request(self, **data):
		frappe.set_user(HOD)
		name = self.r.save_draft({"department": self.computing, "designation": "Lecturer", "posts": 1, "justification": "Two lecturers teach above the most.", "panel": [{"user": LECTURER, "chair": 1}, {"user": MATHS_LECTURER}], **data})
		return self.r.send(name)["name"]

	def test_a_head_requests_for_their_own_department_with_its_workload(self):
		name = self._request()
		doc = frappe.get_doc("Post Request", name)
		self.assertEqual(doc.status, self.r.DEAN)
		self.assertTrue(doc.academic_year)
		self.assertEqual(doc.shortfall_hours, round(doc.overload_hours + doc.unstaffed_hours, 2))
		self.assertTrue(frappe.db.exists("EduCore Notification", {"user": DEAN, "reference_name": name}))
		management = frappe.db.get_value("Instructor", {"educore_user": "lecturer.mgmt.whk" + D}, "department")
		frappe.set_user(HOD)
		self.assertRaises(frappe.PermissionError, self.r.save_draft, {"department": management, "designation": "Lecturer", "justification": "x"})
		frappe.set_user(LECTURER)
		self.assertFalse(self.r.can_request())

	def test_the_faculty_dean_then_hr_approve_and_a_vacancy_opens(self):
		name = self._request()
		frappe.set_user(OTHER_DEAN)
		self.assertRaises(frappe.PermissionError, self.r.support, name)
		frappe.set_user(HR_MANAGER)
		self.assertRaises(frappe.PermissionError, self.r.approve, name)
		frappe.set_user(DEAN)
		self.assertEqual(self.r.waiting("dean"), 1)
		self.assertEqual(self.r.support(name, "Agreed")["status"], self.r.HR)
		frappe.set_user(HR_MANAGER)
		self.assertIn(name, self.r.to_decide())
		doc = self.r.approve(name)
		self.assertEqual(doc["status"], self.r.APPROVED)
		self.assertTrue(doc["job_opening"])
		self.assertEqual(frappe.db.get_value("Job Opening", doc["job_opening"], "publish"), 0)
		self.assertTrue(frappe.db.exists("EduCore Notification", {"user": LECTURER, "reference_name": name}))

	def test_without_the_hr_step_the_dean_approves(self):
		frappe.db.set_single_value("Institution Settings", "post_request_hr_step", 0)
		frappe.db.set_single_value("Institution Settings", "post_request_open_vacancy", 0)
		name = self._request()
		frappe.set_user(DEAN)
		doc = self.r.support(name)
		self.assertEqual(doc["status"], self.r.APPROVED)
		self.assertFalse(doc["job_opening"])

	def test_a_request_needs_a_shortfall_where_the_university_says_so(self):
		from unittest.mock import patch

		frappe.db.set_single_value("Institution Settings", "post_request_needs_shortfall", 1)
		empty = {"academic_year": "x", "semester": "Semester 1", "overload_hours": 0, "unstaffed_hours": 0, "shortfall_hours": 0, "max_hours": 16}
		frappe.set_user(HOD)
		name = self.r.save_draft({"department": self.computing, "designation": "Lecturer", "justification": "Growth"})
		with patch.object(self.r, "shortfall", return_value=empty):
			self.assertRaises(frappe.ValidationError, self.r.send, name)

	def test_a_declined_request_says_why(self):
		name = self._request()
		frappe.set_user(DEAN)
		self.assertRaises(frappe.ValidationError, self.r.decline, name, "")
		self.assertEqual(self.r.decline(name, "No budget this year")["status"], self.r.DECLINED)
		self.assertTrue(frappe.db.exists("EduCore Notification", {"user": HOD, "reference_name": name}))

	def test_the_panel_scores_shortlisted_applicants(self):
		name = self._request()
		frappe.set_user(DEAN)
		self.r.support(name)
		frappe.set_user(HR_MANAGER)
		opening = self.r.approve(name)["job_opening"]
		frappe.set_user("Administrator")
		applicant = frappe.get_doc({"doctype": "Job Applicant", "applicant_name": "Test Applicant", "email_id": "applicant.test@example.com", "job_title": opening, "status": "Shortlisted"}).insert(ignore_permissions=True)
		frappe.get_doc({"doctype": "Job Applicant", "applicant_name": "Not Shortlisted", "email_id": "other.test@example.com", "job_title": opening, "status": "Open"}).insert(ignore_permissions=True)
		criteria = self.r.criteria()
		full = {c: self.r.scale() for c in criteria}

		frappe.set_user(LECTURER)
		self.assertEqual(self.r.to_score(), 1)
		data = self.r.panel(name)
		self.assertEqual([a["name"] for a in data["applicants"]], [applicant.name])
		self.assertRaises(frappe.ValidationError, self.r.score, name, applicant.name, {criteria[0]: self.r.scale() + 1}, "Recommend")
		self.r.score(name, applicant.name, full, "Recommend")
		self.assertEqual(self.r.to_score(), 0)

		# the other member sees no score until they give their own
		frappe.set_user(MATHS_LECTURER)
		self.assertEqual(self.r.panel(name)["applicants"][0]["scores"], [])
		data = self.r.score(name, applicant.name, {c: 1 for c in criteria}, "Reserve")
		self.assertEqual(len(data["applicants"][0]["scores"]), 1)

		frappe.set_user(HR_MANAGER)
		data = self.r.panel(name)
		self.assertTrue(data["sees_all"])
		self.assertEqual(data["applicants"][0]["scored"], 2)
		self.assertEqual(data["applicants"][0]["recommended"], 1)

		frappe.set_user(MANAGEMENT_HOD)
		self.assertRaises(frappe.PermissionError, self.r.panel, name)
		self.assertRaises(frappe.PermissionError, self.r.score, name, applicant.name, full, "Recommend")

	def test_post_requests_are_not_written_through_the_rest_api(self):
		doc = frappe.get_doc({"doctype": "Post Request", "department": self.computing, "designation": "Lecturer", "justification": "x"})
		self.assertRaises(frappe.PermissionError, doc.insert, ignore_permissions=True)


LIBRARIAN = "librarian.whk" + D
STUDENT_OSH_LIB = "student1.osh" + D
REGISTRY_WHK = "registry-officer.whk" + D


class TestLibraryHolds(IntegrationTestCase):
	"""15. A Library office: the Librarian's holds block registration, transcripts, graduation and cancellation"""

	def setUp(self):
		from educore.finance import clearance, library

		self.lib, self.clearance = library, clearance
		frappe.set_user("Administrator")
		self.student = frappe.db.get_value("Student", {"user": STUDENT}, "name")
		self.osh = frappe.db.get_value("Student", {"user": STUDENT_OSH_LIB}, "name")
		if not (self.student and self.osh and frappe.db.exists("User", LIBRARIAN)):
			self.skipTest("run the demo setup and educore.access.test_users.create first")
		frappe.db.savepoint("library")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="library")

	def test_the_librarian_places_and_lifts_a_hold_on_their_campus(self):
		frappe.set_user(LIBRARIAN)
		hold = self.lib.place(self.student, "Three books overdue since October")
		self.assertEqual(frappe.db.get_value("Student Hold", hold, "office"), self.clearance.LIBRARY)
		state = self.clearance.status(self.student)
		self.assertFalse(state["cleared"])
		self.assertTrue(any("Library" in r for r in state["reasons"]))
		self.assertTrue(frappe.db.exists("EduCore Notification", {"user": STUDENT, "reference_name": hold}))
		self.assertIn(hold, [h["name"] for h in self.lib.holds()])
		self.assertRaises(frappe.PermissionError, self.lib.place, self.osh, "Not my campus")
		self.assertRaises(frappe.ValidationError, self.lib.lift, hold, "")
		self.lib.lift(hold, "Books returned")
		self.assertEqual(frappe.db.get_value("Student Hold", hold, "status"), self.clearance.LIFTED)

	def test_only_the_librarian_keeps_library_holds(self):
		frappe.set_user(REGISTRY_WHK)
		self.assertRaises(frappe.PermissionError, self.lib.place, self.student, "x")
		frappe.set_user("Administrator")
		finance_hold = self.clearance.place(self.student, "Fees", self.clearance.FINANCE)
		frappe.set_user(LIBRARIAN)
		self.assertRaises(frappe.PermissionError, self.lib.lift, finance_hold, "Not mine")

	def test_the_library_system_report_places_and_lifts_its_own_hold(self):
		frappe.set_user(LIBRARIAN)
		manual = self.lib.place(self.student, "Damaged book")
		self.assertEqual(self.lib.report(self.student, books_out=2)["hold"], "placed")
		self.assertEqual(self.lib.report(self.student, books_out=2)["hold"], "unchanged")
		self.assertEqual(self.lib.report(self.student, books_out=0, fines=0)["hold"], "lifted")
		self.assertEqual(frappe.db.get_value("Student Hold", manual, "status"), self.clearance.ACTIVE)

	def test_fines_below_the_amount_place_no_hold(self):
		frappe.db.set_single_value("Institution Settings", "library_fine_hold_from", 50)
		frappe.set_user(LIBRARIAN)
		self.assertEqual(self.lib.report(self.student, fines=20)["hold"], "unchanged")
		self.assertEqual(self.lib.report(self.student, fines=60)["hold"], "placed")

	def test_a_library_hold_stops_a_cancellation_where_the_university_says_so(self):
		frappe.set_user(LIBRARIAN)
		self.lib.place(self.student, "Books out")
		frappe.set_user("Administrator")
		self.assertTrue(self.lib.stops_cancellation(self.student))
		frappe.db.set_single_value("Institution Settings", "library_hold_blocks_cancellation", 0)
		self.assertFalse(self.lib.stops_cancellation(self.student))

	def test_the_university_can_turn_library_holds_off(self):
		frappe.db.set_single_value("Institution Settings", "library_holds_on", 0)
		frappe.set_user(LIBRARIAN)
		self.assertRaises(frappe.ValidationError, self.lib.place, self.student, "x")
