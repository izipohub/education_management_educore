"""Staff self-service (educore.staff; educore.api.v1.my_hr and staff_leave): leave under the Labour Act decided by
the line manager (HR without one, never one's own), contact details changed at once, bank and ID through HR"""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils.pdf import get_pdf

from educore.api.v1 import my_hr, session, staff_leave
from educore.staff import details, leave

D = "@educore.localhost"
LECTURER = "lecturer.comp.whk" + D
HOD = "head-of-department.comp" + D
REGISTRAR = "registrar" + D
VC = "vice-chancellor" + D
HR = "hr-manager" + D
HR_OFFICER = "hr-officer" + D
MATHS = "lecturer.math.whk" + D


class TestStaff(IntegrationTestCase):
	def setUp(self):
		if not frappe.db.exists("Employee", {"user_id": HR}) or not frappe.db.exists("Employee", {"user_id": VC}):
			self.skipTest("run the demo setup first")
		frappe.set_user("Administrator")
		frappe.db.savepoint("staff_test")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="staff_test")
		frappe.clear_document_cache("Staff Leave Settings", "Staff Leave Settings")

	def _employee(self, user):
		return frappe.db.get_value("Employee", {"user_id": user})

	def test_the_line_manager_decides_and_nobody_else(self):
		frappe.set_user(LECTURER)
		# Friday 19 to Tuesday 23 March 2027: the weekend and Independence Day (observed, Monday 22) are not counted
		self.assertEqual(my_hr.leave_days(leave.ANNUAL, "2027-03-19", "2027-03-23")["days"], 2)
		data = my_hr.apply_leave(leave.ANNUAL, "2027-03-19", "2027-03-23", "Conference")
		app = next(a for a in data["applications"] if a["from_date"] == "2027-03-19")
		self.assertEqual(app["status"], leave.OPEN)
		self.assertEqual(app["approver_name"], frappe.utils.get_fullname(HOD))
		self.assertRaises(frappe.PermissionError, staff_leave.queue)  # a lecturer manages nobody

		frappe.set_user(REGISTRAR)
		self.assertRaises(frappe.PermissionError, staff_leave.decide, app["name"], 1)
		frappe.set_user(HOD)
		self.assertTrue(session.me()["manages_staff"])
		row = next(r for r in staff_leave.queue()["rows"] if r["name"] == app["name"])
		self.assertTrue(row["can_decide"])
		self.assertRaises(frappe.ValidationError, staff_leave.decide, app["name"], 0, " ")  # a refusal says why
		staff_leave.decide(app["name"], 1)
		self.assertEqual(frappe.db.get_value("Leave Application", app["name"], ["status", "docstatus"]), (leave.APPROVED, 1))

		frappe.set_user(LECTURER)
		# the leave cycle runs from joining (15 January): March 2027 is in the cycle from 15 January 2027
		annual = next(b for b in leave.balances(self._employee(LECTURER), "2027-03-01") if b["leave_type"] == leave.ANNUAL)
		self.assertEqual((annual["from"], annual["to"]), ("2027-01-15", "2028-01-14"))
		self.assertEqual(annual["allocated"], 20)  # nothing carried in until this cycle has ended
		self.assertEqual(annual["taken"], 2)
		self.assertEqual(annual["left"], 18)
		# the demo's application for 11 to 13 January, still waiting, is in this cycle
		now = next(b for b in leave.balances(self._employee(LECTURER), "2026-12-07") if b["leave_type"] == leave.ANNUAL)
		self.assertEqual((now["from"], now["pending"]), ("2026-01-15", 3))

	def test_someone_acting_for_an_absent_manager_decides_and_hr_after_a_week(self):
		frappe.set_user(LECTURER)
		data = my_hr.apply_leave(leave.ANNUAL, "2027-03-19", "2027-03-23", "Conference")
		name = next(a for a in data["applications"] if a["from_date"] == "2027-03-19")["name"]
		doc = frappe.get_doc("Leave Application", name)
		self.assertFalse(leave.can_decide(doc, REGISTRAR))
		frappe.set_user("Administrator")
		today = frappe.utils.nowdate()
		frappe.get_doc(
			{"doctype": "Acting Appointment", "acting": REGISTRAR, "acts_for": HOD, "from_date": today, "to_date": frappe.utils.add_days(today, 5), "reason": "HOD on leave"}
		).insert(ignore_permissions=True)
		self.assertTrue(leave.can_decide(doc, REGISTRAR))
		frappe.set_user(REGISTRAR)
		self.assertIn(name, [r["name"] for r in staff_leave.queue()["rows"]])
		# HR, once the application has waited more than the university's working days
		frappe.set_user("Administrator")
		self.assertFalse(leave.can_decide(doc, HR))
		frappe.db.set_value("Leave Application", name, "creation", frappe.utils.add_days(today, -14))
		doc.reload()
		self.assertTrue(leave.can_decide(doc, HR))

	def test_without_a_manager_hr_decides_never_their_own(self):
		frappe.set_user(VC)
		data = my_hr.apply_leave(leave.COMPASSIONATE, "2027-02-02", "2027-02-03", "Funeral")
		app = next(a for a in data["applications"] if a["from_date"] == "2027-02-02")
		self.assertEqual(app["approver_name"], "Human Resources")
		frappe.set_user(HR)
		self.assertTrue(next(r for r in staff_leave.queue()["rows"] if r["name"] == app["name"])["can_decide"])
		staff_leave.decide(app["name"], 0, "Apply for annual leave instead")
		self.assertEqual(frappe.db.get_value("Leave Application", app["name"], "educore_decision_note"), "Apply for annual leave instead")

		frappe.set_user(HR)
		mine = my_hr.apply_leave(leave.ANNUAL, "2027-02-08", "2027-02-08", "")
		own = next(a for a in mine["applications"] if a["from_date"] == "2027-02-08")
		# the HR Manager's leave goes to their own manager; HR cannot decide it themselves
		self.assertEqual(own["approver_name"], frappe.utils.get_fullname(VC))
		self.assertFalse(leave.can_decide(frappe.get_doc("Leave Application", own["name"])))

	def test_the_labour_act_sets_the_minimums(self):
		frappe.set_user(HR)
		self.assertRaises(frappe.ValidationError, staff_leave.save_settings, {"annual_days": 15})
		self.assertEqual(next(t for t in staff_leave.save_settings({"annual_days": 24})["types"] if t["setting"] == "annual_days")["days"], 24)
		frappe.set_user(HR_OFFICER)
		self.assertRaises(frappe.PermissionError, staff_leave.save_settings, {"annual_days": 30})
		# sick leave: 30 days in three years from joining (1 February 2021)
		start, end = leave.cycle(self._employee(LECTURER), leave.SICK, "2026-06-01")
		joined = frappe.db.get_value("Employee", self._employee(LECTURER), "date_of_joining")  # 15 January 2020
		self.assertEqual(str(joined), "2020-01-15")
		self.assertEqual((str(start), str(end)), ("2026-01-15", "2029-01-14"))
		# maternity leave only for women
		men = frappe.get_all("Employee", filters={"gender": "Male", "status": "Active"}, pluck="name", limit=1)
		if men:
			self.assertFalse(leave.applies_to(men[0], leave.MATERNITY))
			self.assertRaises(frappe.ValidationError, leave.apply, men[0], leave.MATERNITY, "2027-03-01", "2027-03-05", "")
		frappe.set_user(LECTURER)
		self.assertRaises(frappe.ValidationError, my_hr.apply_leave, leave.ANNUAL, "2028-01-13", "2028-01-17", "")  # two leave cycles

	def test_unused_annual_leave_is_carried_for_four_months(self):
		lecturer = self._employee(LECTURER)
		at = lambda day: patch.object(leave, "nowdate", return_value=day)
		with at("2027-01-20"):
			new = leave.ensure_allocation(lecturer, leave.ANNUAL, "2027-01-20")
			# the last cycle (to 14 January) has an application still waiting: its leave stays its own until decided
			self.assertFalse(frappe.db.get_value("Leave Allocation", new, "carry_forward"))
			waiting = frappe.db.get_value("Leave Application", {"employee": lecturer, "from_date": "2027-01-11", "status": leave.OPEN})
			frappe.set_user(HOD)
			leave.decide(waiting, True)
			frappe.set_user("Administrator")
			leave.warn_carried_leave()
			a = frappe.get_doc("Leave Allocation", new)
			self.assertEqual((a.unused_leaves, str(a.educore_carry_until)), (17, "2027-05-14"))  # 20 less the 3 taken
			balance = next(b for b in leave.balances(lecturer, "2027-01-20") if b["leave_type"] == leave.ANNUAL)
			self.assertEqual((balance["carried"], balance["left"]), (17, 37))
			self.assertFalse(a.educore_carry_warned_on)  # not yet: a month before

			# six months, on the lecturer's written agreement before the four months are up; never their own
			frappe.set_user(LECTURER)
			self.assertRaises(frappe.PermissionError, staff_leave.extend_carry, new)
			frappe.set_user(HR)
			self.assertRaises(frappe.ValidationError, leave.extend_carry, new, None)  # the signed agreement
			leave.extend_carry(new, (get_pdf("<p>I agree to take my leave by 14 July 2027.</p>"), "agreement.pdf"))
			self.assertEqual(str(frappe.db.get_value("Leave Allocation", new, "educore_carry_until")), "2027-07-14")
			frappe.set_user("Administrator")
		with at("2027-06-14"):
			leave.warn_carried_leave()  # a month before: the written warning, the deadline unchanged
			a.reload()
			self.assertEqual((str(a.educore_carry_warned_on), str(a.educore_carry_until)), ("2027-06-14", "2027-07-14"))

	def test_carried_leave_never_lapses_without_a_months_warning(self):
		# the demo registry officer's 15 days, carried from the cycle that ended on 31 January 2026: the four months
		# were long past when the cycle's leave was first needed, so the warning went then, with a month to take them
		registry = self._employee("registry-officer.whk" + D)
		a = next(r for r in leave.carried(registry))
		self.assertEqual(a.unused_leaves, 15)
		self.assertEqual(frappe.utils.date_diff(a.educore_carry_until, a.educore_carry_warned_on), leave.WARN_DAYS)
		self.assertEqual(leave.carried_left(a), 13)  # the 2 days in November came from the carried days
		frappe.set_user(HR)
		self.assertIn(a.name, [r["name"] for r in staff_leave.carried()["rows"]])
		# the agreement to six months had to come before the four months were up
		self.assertRaises(frappe.ValidationError, leave.extend_carry, a.name, (get_pdf("<p>Agreed</p>"), "a.pdf"))

	def test_withdrawn_before_it_begins(self):
		frappe.set_user(LECTURER)
		data = my_hr.apply_leave(leave.ANNUAL, "2027-04-12", "2027-04-13", "")
		app = next(a for a in data["applications"] if a["from_date"] == "2027-04-12")
		self.assertTrue(app["can_withdraw"])
		data = my_hr.withdraw_leave(app["name"])
		self.assertEqual(next(a for a in data["applications"] if a["name"] == app["name"])["status"], leave.CANCELLED)
		self.assertRaises(frappe.ValidationError, my_hr.withdraw_leave, app["name"])

	def test_a_holiday_on_the_calendar_is_not_a_working_day(self):
		frappe.set_user(LECTURER)
		self.assertEqual(my_hr.leave_days(leave.ANNUAL, "2027-06-14", "2027-06-14")["days"], 1)
		frappe.set_user("Administrator")
		frappe.get_doc({"doctype": "Calendar Event", "title": "University Day", "category": "Holiday", "starts_on": "2027-06-14"}).insert(ignore_permissions=True)
		frappe.set_user(LECTURER)
		self.assertEqual(my_hr.leave_days(leave.ANNUAL, "2027-06-14", "2027-06-14")["days"], 0)

	def test_contact_at_once_bank_through_hr(self):
		frappe.set_user(LECTURER)
		data = my_hr.save_contact({"cell_number": "+264 81 555 0101", "person_to_be_contacted": "N. Shilongo", "emergency_phone_number": "+264 81 555 0202"})
		self.assertEqual(data["contact"]["cell_number"], "+264 81 555 0101")
		self.assertRaises(frappe.ValidationError, my_hr.save_contact, {"personal_email": "not an email"})
		# a bank change needs the bank's letter, and waits for HR
		self.assertRaises(frappe.ValidationError, details.request, self._employee(LECTURER), details.BANK, {"bank_name": "Bank Windhoek", "bank_ac_no": "8001234567"})
		change = details.request(self._employee(LECTURER), details.BANK, {"bank_name": "Bank Windhoek", "bank_ac_no": "8001234567"}, (get_pdf("<p>Bank letter</p>"), "letter.pdf"))
		self.assertNotEqual(frappe.db.get_value("Employee", self._employee(LECTURER), "bank_ac_no"), "8001234567")

		frappe.set_user(LECTURER)
		self.assertRaises(frappe.PermissionError, staff_leave.decide_change, change.name, 1)
		frappe.set_user(HR)
		self.assertRaises(frappe.ValidationError, staff_leave.decide_change, change.name, 0, "")
		staff_leave.decide_change(change.name, 1)
		self.assertEqual(frappe.db.get_value("Employee", self._employee(LECTURER), "bank_ac_no"), "8001234567")
		frappe.set_user(LECTURER)
		self.assertEqual(my_hr.overview()["bank"]["bank_ac_no"], "•••• 4567")

	def test_hr_never_verifies_their_own_change_and_a_qualification_joins_the_record(self):
		frappe.set_user(HR)
		own = details.request(self._employee(HR), details.IDENTITY, {"educore_national_id": "84031000123"})
		self.assertRaises(frappe.PermissionError, staff_leave.decide_change, own.name, 1)
		frappe.set_user(MATHS)
		q = details.request(
			self._employee(MATHS), details.QUALIFICATION,
			{"qualification": "Doctor of Philosophy", "school_univ": "University of Pretoria", "level": "Post Graduate", "year_of_passing": 2025},
			(get_pdf("<p>Certificate</p>"), "certificate.pdf"),
		)
		frappe.set_user(HR)
		staff_leave.decide_change(q.name, 1)
		self.assertIn("Doctor of Philosophy", [r.qualification for r in frappe.get_doc("Employee", self._employee(MATHS)).education])

	def test_only_ones_own_payslip(self):
		frappe.set_user(LECTURER)
		# the demo's approved months (educore.tests.test_payroll covers the payroll itself)
		self.assertEqual({p["start_date"] for p in my_hr.overview()["payslips"]}, {"2026-10-01", "2026-11-01"})
		self.assertRaises(frappe.PermissionError, my_hr.payslip, "not-a-payslip")
		frappe.set_user("Administrator")
		self.assertEqual(my_hr.overview()["employee"], None)  # no staff record: nothing to show


class TestMaternityPerConfinement(IntegrationTestCase):
	"""Maternity leave per confinement, free to cross 31 December (educore.staff.leave.PER_EVENT)"""

	def setUp(self):
		self.employee = frappe.db.get_value("Employee", {"gender": "Female", "status": "Active"})
		if not self.employee:
			self.skipTest("run the demo setup first")
		frappe.set_user("Administrator")
		frappe.db.savepoint("maternity_test")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="maternity_test")

	def test_twelve_weeks_from_november_run_into_the_new_year_on_one_allocation(self):
		self.assertTrue(leave.per_event(leave.MATERNITY))
		# looking at the balance starts no event
		before = frappe.db.count("Leave Allocation", {"employee": self.employee, "leave_type": leave.MATERNITY, "docstatus": 1})
		row = next(b for b in leave.balances(self.employee, "2027-10-01") if b["leave_type"] == leave.MATERNITY)
		self.assertEqual(row["left"], leave.entitlement(leave.MATERNITY))
		self.assertEqual(frappe.db.count("Leave Allocation", {"employee": self.employee, "leave_type": leave.MATERNITY, "docstatus": 1}), before)

		leave.apply(self.employee, leave.MATERNITY, "2027-11-01", "2028-01-23", "Confinement")
		start, end = leave.cycle(self.employee, leave.MATERNITY, "2027-11-01")
		self.assertEqual((str(start), str(end)), ("2027-11-01", "2028-10-31"))
		# a second part of the same confinement uses the same allocation: no fresh twelve weeks in the new year
		self.assertEqual(leave.cycle(self.employee, leave.MATERNITY, "2028-03-01"), (start, end))
		self.assertEqual(
			frappe.db.count("Leave Allocation", {"employee": self.employee, "leave_type": leave.MATERNITY, "docstatus": 1, "to_date": (">=", "2027-11-01")}), 1
		)
		# not beyond twelve months of the first day
		self.assertRaises(frappe.ValidationError, leave.apply, self.employee, leave.MATERNITY, "2028-10-20", "2028-11-05", "")

	def test_by_calendar_year_where_the_university_chooses_it(self):
		frappe.db.set_single_value("Staff Leave Settings", "maternity_by_calendar_year", 1)
		self.assertFalse(leave.per_event(leave.MATERNITY))
		self.assertRaises(frappe.ValidationError, leave.apply, self.employee, leave.MATERNITY, "2027-11-01", "2028-01-23", "")
