"""Staff self-service (educore.staff; educore.api.v1.my_hr and staff_leave): leave under the Labour Act decided by
the line manager (HR without one, never one's own), contact details changed at once, bank and ID through HR"""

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
		annual = next(b for b in leave.balances(self._employee(LECTURER), "2027-03-01") if b["leave_type"] == leave.ANNUAL)
		self.assertEqual(annual["allocated"], 20)
		self.assertEqual(annual["taken"], 2)
		# the demo's application in January is still waiting
		self.assertEqual(annual["pending"], 3)
		self.assertEqual(annual["left"], 15)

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
		self.assertRaises(frappe.ValidationError, my_hr.apply_leave, leave.ANNUAL, "2027-12-30", "2028-01-04", "")  # two leave years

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
