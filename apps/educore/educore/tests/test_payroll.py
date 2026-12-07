"""Namibian payroll (educore.staff.payroll; educore.api.v1.payroll): PAYE, Social Security and pension; the Payroll
Officer prepares, Finance confirms the tax tables, the Bursar approves (never the person who prepared it), then
payslips are released to My HR and the bank payment list is made"""

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import flt

from educore.api.v1 import my_hr
from educore.api.v1 import payroll as api
from educore.staff import leave, payroll

D = "@educore.localhost"
PAYROLL = "payroll-officer" + D
BURSAR = "bursar" + D
LECTURER = "lecturer.comp.whk" + D
HOD = "head-of-department.comp" + D
DECEMBER = "2026-12-01"


class TestPayroll(IntegrationTestCase):
	def setUp(self):
		if not frappe.db.exists("Payroll Run", "PAY-2026-11"):
			self.skipTest("run the demo setup first")
		frappe.set_user("Administrator")
		frappe.db.savepoint("payroll_test")
		self.addCleanup(frappe.clear_document_cache, payroll.SETTINGS, payroll.SETTINGS)
		if frappe.db.exists("Payroll Run", payroll.run_name(DECEMBER)):
			frappe.delete_doc("Payroll Run", payroll.run_name(DECEMBER), force=True)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="payroll_test")

	def _employee(self, user):
		return frappe.db.get_value("Employee", {"user_id": user})

	def test_the_statutory_tables(self):
		self.assertEqual(payroll.annual_tax(100_000), 0)
		self.assertEqual(payroll.annual_tax(150_000), 9_000)
		self.assertEqual(payroll.annual_tax(350_000), 59_000)
		self.assertEqual(payroll.annual_tax(1_550_000), 429_000)
		# the Social Security ceiling steps up as gazetted
		self.assertEqual(payroll.ssc_ceiling("2026-08-01"), 11_000)
		self.assertEqual(payroll.ssc_ceiling("2026-09-01"), 12_500)
		self.assertEqual(payroll.ssc_ceiling("2027-03-01"), 14_000)

	def test_a_months_pay(self):
		employee = frappe._dict(payroll.staff_for(DECEMBER)[0])
		salary = payroll.salary_of(employee.name, "2026-12-31")
		line = payroll.line_for(employee, DECEMBER)
		self.assertEqual(line["paid_days"], line["working_days"])
		self.assertEqual(line["gross"], flt(salary.basic + salary.housing_allowance + salary.transport_allowance + salary.other_allowance, 2))
		self.assertEqual(line["pension_employee"], flt(salary.basic * 0.07, 2))
		self.assertEqual(line["pension_employer"], flt(salary.basic * 0.16, 2))
		self.assertEqual(line["ssc_employee"], flt(min(salary.basic, 12_500) * 0.009, 2))
		# the pension contribution is deducted before PAYE; Social Security is not
		taxable = line["gross"] - line["pension_employee"]
		self.assertEqual(line["taxable"], flt(taxable, 2))
		self.assertEqual(line["paye"], flt(payroll.annual_tax(taxable * 12) / 12, 2))
		self.assertEqual(line["net"], flt(line["gross"] - line["pension_employee"] - line["ssc_employee"] - line["paye"], 2))

	def test_unpaid_leave_is_not_paid(self):
		employee = self._employee(LECTURER)
		frappe.set_user(LECTURER)
		app = leave.apply(employee, leave.UNPAID, "2026-12-14", "2026-12-15", "Personal")
		frappe.set_user(HOD)
		leave.decide(app.name, True)
		frappe.set_user("Administrator")
		row = next(e for e in payroll.staff_for(DECEMBER) if e.name == employee)
		line = payroll.line_for(row, DECEMBER)
		self.assertEqual(line["unpaid_leave_days"], 2)
		self.assertEqual(line["paid_days"], line["working_days"] - 2)
		basic = payroll.salary_of(employee, "2026-12-31").basic
		self.assertEqual(line["basic"], flt(basic * line["paid_days"] / line["working_days"], 2))

	def test_prepared_confirmed_approved_released(self):
		frappe.set_user(LECTURER)
		self.assertRaises(frappe.PermissionError, api.prepare, DECEMBER)
		self.assertRaises(frappe.PermissionError, api.overview)

		frappe.set_user(PAYROLL)
		run = api.prepare(DECEMBER)
		self.assertEqual(run["status"], payroll.DRAFT)
		self.assertGreater(run["staff_count"], 0)
		self.assertEqual(run["without_salary"], [])
		# the Payroll Officer changes a rate: Finance must confirm the tables again before it can go for approval
		api.save_settings({"pension_employee_rate": 7.5})
		self.assertFalse(payroll.confirmed())
		self.assertRaises(frappe.ValidationError, api.submit, run["name"])
		frappe.set_user(BURSAR)
		self.assertTrue(api.confirm_settings()["confirmed"])
		frappe.set_user(PAYROLL)
		run = api.prepare(DECEMBER)
		run = api.submit(run["name"])
		self.assertEqual(run["status"], payroll.SUBMITTED)
		self.assertRaises(frappe.ValidationError, api.prepare, DECEMBER)  # no longer recalculated
		self.assertRaises(frappe.PermissionError, api.decide, run["name"], 1)  # the Payroll Officer does not approve
		lecturer = self._employee(LECTURER)
		self.assertRaises(frappe.ValidationError, payroll.set_salary, lecturer, "2026-12-15", {"basic": 40_000})

		frappe.set_user(LECTURER)
		self.assertFalse(any(p["start_date"] == DECEMBER for p in my_hr.overview()["payslips"]))
		frappe.set_user(BURSAR)
		self.assertTrue(api.overview()["to_decide"])
		self.assertRaises(frappe.ValidationError, api.payment_list, run["name"])  # not before approval
		self.assertRaises(frappe.ValidationError, api.decide, run["name"], 0, " ")  # a return says why
		run = api.decide(run["name"], 1)
		self.assertEqual(run["status"], payroll.APPROVED)
		rows = payroll.payment_list(frappe.get_doc("Payroll Run", run["name"]))
		self.assertEqual(flt(sum(r["amount"] for r in rows), 2), run["total_net"])
		bank = rows[0]["bank"]
		self.assertTrue(all(r["bank"] == bank for r in payroll.payment_list(frappe.get_doc("Payroll Run", run["name"]), bank)))

		frappe.set_user(LECTURER)
		slip = next(p for p in my_hr.overview()["payslips"] if p["start_date"] == DECEMBER)
		my_hr.payslip(slip["name"])
		self.assertTrue(frappe.local.response.filecontent.startswith(b"%PDF"))
		other = next(l.name for l in frappe.get_doc("Payroll Run", run["name"]).lines if l.employee != lecturer)
		self.assertRaises(frappe.PermissionError, my_hr.payslip, other)

	def test_nobody_approves_the_payroll_they_prepared(self):
		# the System Manager may both prepare and approve, but never the same month
		run = payroll.prepare(DECEMBER)
		payroll.submit(run.name)
		self.assertFalse(payroll.can_decide(frappe.get_doc("Payroll Run", run.name)))
		self.assertRaises(frappe.PermissionError, payroll.decide, run.name, True)
		frappe.set_user(BURSAR)
		payroll.decide(run.name, False, "The new lecturer's salary is missing")
		self.assertEqual(frappe.db.get_value("Payroll Run", run.name, "status"), payroll.RETURNED)
		frappe.set_user("Administrator")
		self.assertEqual(payroll.prepare(DECEMBER).status, payroll.RETURNED)  # corrected and recalculated
