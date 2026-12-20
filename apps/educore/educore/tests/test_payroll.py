"""Namibian payroll (educore.staff.payroll; educore.api.v1.payroll): PAYE, Social Security and pension; the Payroll
Officer prepares, Finance confirms the tax tables, the Bursar approves (never the person who prepared it), then
payslips are released to My HR and the bank payment list is made"""

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import flt

from educore.api.v1 import my_hr
from educore.api.v1 import payroll as api
from educore.staff import final_pay, leave, payroll

D = "@educore.localhost"
PAYROLL = "payroll-officer" + D
BURSAR = "bursar" + D
LECTURER = "lecturer.comp.whk" + D
HOD = "head-of-department.comp" + D
HR_MANAGER = "hr-manager" + D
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


NOVEMBER = "2026-11-01"  # approved by the demo


class TestPayrollCorrections(IntegrationTestCase):
	"""A month once approved is never changed: a backdated salary or late unpaid leave is worked out again and the
	difference paid or deducted in the next payroll; the Payroll Officer's own adjustments and extra payrolls"""

	def setUp(self):
		if frappe.db.get_value("Payroll Run", payroll.run_name(NOVEMBER), "status") != payroll.APPROVED:
			self.skipTest("run the demo setup first")
		frappe.set_user("Administrator")
		frappe.db.savepoint("payroll_corrections_test")
		self.addCleanup(frappe.clear_document_cache, payroll.SETTINGS, payroll.SETTINGS)
		self.addCleanup(frappe.clear_document_cache, "Institution Settings", "Institution Settings")
		if frappe.db.exists("Payroll Run", payroll.run_name(DECEMBER)):
			frappe.delete_doc("Payroll Run", payroll.run_name(DECEMBER), force=True)
		self.lecturer = frappe.db.get_value("Employee", {"user_id": LECTURER})
		self.paid = next(l for l in frappe.get_doc("Payroll Run", payroll.run_name(NOVEMBER)).lines if l.employee == self.lecturer)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="payroll_corrections_test")

	def _waiting(self, month=NOVEMBER):
		return frappe.get_all(
			"Payroll Adjustment",
			filters={"employee": self.lecturer, "for_period": month, "status": payroll.PENDING},
			fields=["name", "amount", "basic_amount", "kind"],
		)

	def _raise(self, by: float, from_date=NOVEMBER):
		salary = payroll.salary_of(self.lecturer, "2026-11-30")
		values = {f: salary.get(f) for f in ("basic", *payroll.ALLOWANCES)}
		values["basic"] = flt(salary.basic) + by
		frappe.set_user(PAYROLL)
		made = payroll.set_salary(self.lecturer, from_date, {**values, "pension_member": salary.pension_member})
		if made.doctype == "Salary Change":  # a second person approves it (Institution Settings, on by default)
			frappe.set_user(HR_MANAGER)
			payroll.decide_change(made.name, True)
		frappe.set_user("Administrator")

	def test_a_backdated_salary_is_paid_as_arrears_once(self):
		self._raise(1_000)
		share = flt(self.paid.paid_days) / flt(self.paid.working_days)
		[waiting] = self._waiting()
		self.assertEqual(waiting.kind, payroll.RECALCULATION)
		self.assertEqual(flt(waiting.amount, 2), flt(1_000 * share, 2))
		self.assertEqual(flt(waiting.basic_amount, 2), flt(1_000 * share, 2))
		# saved again (a correction to the same salary): still one adjustment, for what is still owed
		self._raise(500)  # the salary is now 1,500 above what November paid
		[waiting] = self._waiting()
		self.assertEqual(flt(waiting.amount, 2), flt(1_500 * share, 2))

		# December pays it, with pension on the arrears, and it is paid once December is approved
		frappe.set_user(PAYROLL)
		run = payroll.prepare(DECEMBER)
		line = next(l for l in run.lines if l.employee == self.lecturer)
		self.assertEqual(flt(line.adjustments, 2), flt(waiting.amount, 2))
		self.assertIn("November 2026", line.adjustments_note)
		self.assertEqual(frappe.db.get_value("Payroll Adjustment", waiting.name, "status"), payroll.IN_PAYROLL)
		payroll.submit(run.name)
		frappe.set_user(BURSAR)
		payroll.decide(run.name, True)
		self.assertEqual(frappe.db.get_value("Payroll Adjustment", waiting.name, "status"), payroll.PAID)
		# November worked out again now owes nothing more
		frappe.set_user("Administrator")
		self.assertEqual(payroll.recalculate(self.lecturer, NOVEMBER), [])

	def test_unpaid_leave_decided_after_the_month_was_paid_is_deducted_next_month(self):
		frappe.set_user(LECTURER)
		app = leave.apply(self.lecturer, leave.UNPAID, "2026-11-16", "2026-11-17", "Family matter")
		frappe.set_user(HOD)
		leave.decide(app.name, True)
		[waiting] = self._waiting()
		day = (flt(self.paid.basic) + flt(self.paid.housing_allowance) + flt(self.paid.transport_allowance) + flt(self.paid.other_allowance)) / flt(self.paid.paid_days)
		self.assertAlmostEqual(flt(waiting.amount), -2 * day, delta=0.05)
		# taken back before December is paid: nothing is owed either way
		frappe.set_user("Administrator")
		frappe.get_doc("Leave Application", app.name).cancel()
		self.assertFalse(self._waiting())

	def test_a_month_waiting_for_approval_cannot_change(self):
		frappe.set_user(PAYROLL)
		run = payroll.prepare(DECEMBER)
		payroll.submit(run.name)
		frappe.set_user(LECTURER)
		app = leave.apply(self.lecturer, leave.UNPAID, "2026-12-21", "2026-12-21", "Personal")
		frappe.set_user(HOD)
		self.assertRaises(frappe.ValidationError, leave.decide, app.name, True)

	def test_with_corrections_switched_off_a_paid_month_is_refused(self):
		frappe.db.set_single_value("Institution Settings", "payroll_corrects_paid_months", 0)
		self.assertRaises(frappe.ValidationError, self._raise, 1_000)
		self._raise(1_000, "2026-12-01")  # from a month not yet paid
		self.assertFalse(self._waiting())

	def test_an_adjustment_and_an_extra_payroll(self):
		frappe.set_user(PAYROLL)
		self.assertRaises(frappe.ValidationError, payroll.add_adjustment, self.lecturer, 500, " ")  # says why
		adj = payroll.add_adjustment(self.lecturer, 5_000, "Acting allowance, October and November", "Arrears")
		# the month's payroll must be approved before an extra one, and an extra one says why
		self.assertRaises(frappe.ValidationError, payroll.prepare_off_cycle, DECEMBER, [self.lecturer], "Arrears")
		self.assertRaises(frappe.ValidationError, payroll.prepare_off_cycle, NOVEMBER, [self.lecturer], " ")
		run = payroll.prepare_off_cycle(NOVEMBER, [self.lecturer], "Acting allowance that cannot wait")
		self.assertEqual(run.name, payroll.run_name(NOVEMBER) + "-X1")
		self.assertEqual(run.run_type, payroll.OFF_CYCLE)
		[line] = run.lines
		self.assertEqual(flt(line.basic), 0)  # November's salary was paid already
		self.assertEqual(flt(line.adjustments), 5_000)
		# taxed as a once-off payment on top of November's usual income, not annualised on its own; claims are
		# once-off too, those November paid and any paid with it
		paid_once = flt(self.paid.claims) + flt(self.paid.adjustments)
		usual = flt(self.paid.taxable) - paid_once
		expected = payroll.annual_tax(usual * 12 + paid_once + flt(line.claims) + 5_000) - payroll.annual_tax(usual * 12 + paid_once)
		self.assertAlmostEqual(flt(line.paye), flt(expected, 2), delta=0.05)
		self.assertEqual(frappe.db.get_value("Payroll Adjustment", adj.name, "status"), payroll.IN_PAYROLL)
		payroll.submit(run.name)
		self.assertRaises(frappe.ValidationError, payroll.cancel_adjustment, adj.name)  # waiting for approval
		frappe.set_user(BURSAR)
		payroll.decide(run.name, True)
		self.assertEqual(frappe.db.get_value("Payroll Adjustment", adj.name, "status"), payroll.PAID)
		self.assertEqual(payroll.run_name(NOVEMBER, True), payroll.run_name(NOVEMBER) + "-X2")

	def test_claims_are_taxed_as_once_off_pay(self):
		employee = frappe._dict(next(e for e in payroll.staff_for(DECEMBER) if e.name == self.lecturer))
		plain = payroll.line_for(employee, DECEMBER)
		line = payroll.line_for(employee, DECEMBER, claims=30_000)
		usual = flt(plain["taxable"])
		self.assertEqual(flt(line["taxable"]), flt(usual + 30_000, 2))
		expected = payroll.annual_tax(usual * 12) / 12 + payroll.annual_tax(usual * 12 + 30_000) - payroll.annual_tax(usual * 12)
		self.assertAlmostEqual(flt(line["paye"]), flt(expected, 2), delta=0.02)
		# not as if N$30,000 more were earned every month
		self.assertLess(flt(line["paye"]), flt(payroll.annual_tax((usual + 30_000) * 12) / 12, 2))

	def test_a_leavers_approved_claim_is_paid_in_the_next_payroll(self):
		frappe.db.set_value("Employee", self.lecturer, {"status": "Left", "relieving_date": "2026-11-20"})
		claim = frappe.get_doc(
			{
				"doctype": "Staff Claim",
				"name": "TEST-LEAVER-CLAIM",
				"claimant": self.lecturer,
				"employee": self.lecturer,
				"kind": frappe.get_meta("Staff Claim").get_field("kind").options.split("\n")[0],
				"period": "2026-11-01",
				"status": "Approved",
				"total": 2_400,
			}
		)
		claim.db_insert()
		frappe.set_user(PAYROLL)
		run = payroll.prepare(DECEMBER)
		line = next((l for l in run.lines if l.employee == self.lecturer), None)
		self.assertIsNotNone(line)
		self.assertEqual(flt(line.claims), 2_400)
		self.assertEqual(flt(line.basic), 0)  # left in November: no December salary
		self.assertEqual(frappe.db.get_value("Staff Claim", claim.name, "payroll_run"), run.name)

	def test_cancelling_an_adjustment_in_a_draft_works_the_draft_out_again(self):
		frappe.set_user(PAYROLL)
		adj = payroll.add_adjustment(self.lecturer, 750, "Overtime marking", "Other")
		run = payroll.prepare(DECEMBER)
		self.assertEqual(flt(next(l for l in run.lines if l.employee == self.lecturer).adjustments), 750)
		payroll.cancel_adjustment(adj.name)
		run = frappe.get_doc("Payroll Run", run.name)
		self.assertEqual(flt(next(l for l in run.lines if l.employee == self.lecturer).adjustments), 0)


class TestSalaryChanges(IntegrationTestCase):
	"""Nobody changes their own salary, and a salary change is made only once someone other than the person who asked
	approves it (Institution Settings, on by default); the approver of a payroll sees what changed since last month"""

	def setUp(self):
		if frappe.db.get_value("Payroll Run", payroll.run_name(NOVEMBER), "status") != payroll.APPROVED:
			self.skipTest("run the demo setup first")
		frappe.set_user("Administrator")
		frappe.db.savepoint("salary_changes_test")
		self.addCleanup(frappe.clear_document_cache, "Institution Settings", "Institution Settings")
		if frappe.db.exists("Payroll Run", payroll.run_name(DECEMBER)):
			frappe.delete_doc("Payroll Run", payroll.run_name(DECEMBER), force=True)
		self.lecturer = frappe.db.get_value("Employee", {"user_id": LECTURER})
		self.officer = frappe.db.get_value("Employee", {"user_id": PAYROLL})
		self.salary = payroll.salary_of(self.lecturer, "2026-11-30")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="salary_changes_test")

	def _values(self, by: float = 5_000, note: str = "Promoted to senior lecturer"):
		values = {f: self.salary.get(f) for f in ("basic", *payroll.ALLOWANCES)}
		return {**values, "basic": flt(self.salary.basic) + by, "pension_member": self.salary.pension_member, "note": note}

	def test_a_salary_change_waits_for_a_second_person(self):
		frappe.set_user(PAYROLL)
		change = payroll.set_salary(self.lecturer, DECEMBER, self._values())
		self.assertEqual((change.doctype, change.status), ("Salary Change", payroll.CHANGE_PENDING))
		self.assertEqual(flt(change.current_basic), flt(self.salary.basic))
		self.assertEqual(payroll.salary_of(self.lecturer, "2026-12-31").name, self.salary.name)  # not made yet
		# one change at a time, and the person who asked does not approve it
		self.assertRaises(frappe.ValidationError, payroll.set_salary, self.lecturer, DECEMBER, self._values(6_000))
		self.assertRaises(frappe.PermissionError, payroll.decide_change, change.name, True)
		# nor can they make the salary some other way (Frappe's REST API, the Desk)
		direct = frappe.get_doc({"doctype": "Staff Salary", "employee": self.lecturer, "from_date": DECEMBER, "basic": 90_000})
		self.assertRaises(frappe.PermissionError, direct.insert, ignore_permissions=True)
		rows = {r["employee"]: r for r in api.salaries()["rows"]}
		self.assertEqual(rows[self.lecturer]["waiting"]["name"], change.name)

		frappe.set_user(HR_MANAGER)
		self.assertTrue(api.overview()["salary_changes_to_decide"])
		self.assertRaises(frappe.ValidationError, payroll.decide_change, change.name, False, " ")  # a decline says why
		payroll.decide_change(change.name, True)
		made = payroll.salary_of(self.lecturer, "2026-12-31")
		self.assertEqual(flt(made.basic), flt(self.salary.basic) + 5_000)
		self.assertEqual(frappe.db.get_value("Salary Change", change.name, ["status", "staff_salary"]), (payroll.CHANGE_APPROVED, made.name))

	def test_a_declined_or_withdrawn_change_makes_no_salary(self):
		frappe.set_user(PAYROLL)
		change = payroll.set_salary(self.lecturer, DECEMBER, self._values())
		frappe.set_user(HR_MANAGER)
		payroll.decide_change(change.name, False, "The promotion starts in January")
		self.assertEqual(frappe.db.get_value("Salary Change", change.name, "status"), payroll.CHANGE_DECLINED)
		frappe.set_user(PAYROLL)
		again = payroll.set_salary(self.lecturer, "2027-01-01", self._values())
		payroll.withdraw_change(again.name)
		self.assertEqual(frappe.db.get_value("Salary Change", again.name, "status"), payroll.CHANGE_WITHDRAWN)
		self.assertEqual(payroll.salary_of(self.lecturer, "2027-01-31").name, self.salary.name)

	def test_nobody_changes_their_own_salary(self):
		own = payroll.salary_of(self.officer, "2026-11-30")
		values = {"basic": flt(own.basic) + 10_000 if own else 90_000, "pension_member": 1}
		frappe.set_user(PAYROLL)
		self.assertRaises(frappe.PermissionError, payroll.set_salary, self.officer, DECEMBER, values)
		self.assertTrue(next(r for r in api.salaries()["rows"] if r["employee"] == self.officer)["own"])
		# not even with the second person switched off, nor through the Desk
		frappe.set_user("Administrator")
		frappe.db.set_single_value("Institution Settings", "salary_changes_need_approval", 0)
		frappe.set_user(PAYROLL)
		self.assertRaises(frappe.PermissionError, payroll.set_salary, self.officer, DECEMBER, values)
		direct = frappe.get_doc({"doctype": "Staff Salary", "employee": self.officer, "from_date": DECEMBER, **values})
		self.assertRaises(frappe.PermissionError, direct.insert, ignore_permissions=True)
		# with it off, a change to someone else's salary is made at once
		made = payroll.set_salary(self.lecturer, DECEMBER, self._values())
		self.assertEqual(made.doctype, "Staff Salary")

	def test_the_approver_sees_what_changed_since_last_month(self):
		frappe.db.set_single_value("Institution Settings", "salary_changes_need_approval", 0)
		frappe.set_user(PAYROLL)
		payroll.set_salary(self.lecturer, DECEMBER, self._values(20_000))
		run = api.prepare(DECEMBER)
		changes = {(c["employee"], c["kind"]) for c in run["changes"]}
		self.assertIn((self.lecturer, "salary"), changes)
		frappe.set_user("Administrator")
		frappe.db.set_single_value("Institution Settings", "payroll_change_flag_percent", 0)
		frappe.set_user(PAYROLL)
		self.assertFalse(any(c["kind"] == "net" for c in api.run(run["name"])["changes"]))


class TestFinalPay(IntegrationTestCase):
	"""A leaver's annual leave paid with their last payroll (educore.staff.final_pay)"""

	def setUp(self):
		if not frappe.db.exists("Payroll Run", "PAY-2026-11"):
			self.skipTest("run the demo setup first")
		frappe.set_user("Administrator")
		frappe.db.savepoint("final_pay_test")
		self.addCleanup(frappe.clear_document_cache, payroll.SETTINGS, payroll.SETTINGS)
		if frappe.db.exists("Payroll Run", payroll.run_name(DECEMBER)):
			frappe.delete_doc("Payroll Run", payroll.run_name(DECEMBER), force=True)
		self.lecturer = frappe.db.get_value("Employee", {"user_id": LECTURER})
		frappe.db.set_value("Employee", self.lecturer, {"status": "Left", "relieving_date": "2026-12-15"})

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="final_pay_test")

	def test_a_leaver_is_paid_their_leave_once_hr_confirms_the_days(self):
		days = final_pay.leave_owed(self.lecturer, "2026-12-15")
		rate = final_pay.day_rate(self.lecturer, "2026-12-15")
		if days <= 0 or rate <= 0:
			self.skipTest("the demo lecturer has no leave left")
		frappe.set_user(PAYROLL)
		run = payroll.prepare(DECEMBER)
		name = final_pay.existing(self.lecturer)
		adjustment = frappe.get_doc("Payroll Adjustment", name)
		self.assertEqual((adjustment.kind, adjustment.status, adjustment.payroll_run), (final_pay.KIND, payroll.IN_PAYROLL, run.name))
		self.assertEqual(flt(adjustment.amount), flt(days * rate, 2))
		line = next(l for l in run.lines if l.employee == self.lecturer)
		self.assertGreaterEqual(flt(line.adjustments), flt(adjustment.amount))

		# the payroll waits for HR, and the Payroll Officer is not HR
		self.assertRaisesRegex(frappe.ValidationError, "leave days", payroll.submit, run.name)
		self.assertRaises(frappe.PermissionError, final_pay.confirm, name, 1)
		frappe.set_user(HR_MANAGER)
		final_pay.confirm(name, 2)
		self.assertEqual(flt(frappe.db.get_value("Payroll Adjustment", name, "amount")), flt(2 * rate, 2))
		self.assertEqual(final_pay.unconfirmed(run.name), [])
		line = next(l for l in frappe.get_doc("Payroll Run", run.name).lines if l.employee == self.lecturer)
		self.assertIn("2 days", line.adjustments_note)

		# worked out again: still one payout
		frappe.set_user(PAYROLL)
		payroll.prepare(DECEMBER)
		self.assertEqual(frappe.db.count("Payroll Adjustment", {"employee": self.lecturer, "kind": final_pay.KIND, "status": ("!=", payroll.CANCELLED)}), 1)

	def test_the_day_rate_cap_and_payout_are_the_universitys_rules(self):
		basic = flt(payroll.salary_of(self.lecturer, "2026-12-15").basic)
		frappe.db.set_single_value("Institution Settings", final_pay.DAY_RATE, "30 days a month")
		self.assertEqual(final_pay.day_rate(self.lecturer, "2026-12-15"), flt(basic / 30, 2))
		frappe.db.set_single_value("Institution Settings", final_pay.CAP, 1)
		self.assertLessEqual(final_pay.leave_owed(self.lecturer, "2026-12-15"), 1)
		frappe.db.set_single_value("Institution Settings", final_pay.PRO_RATA, 0)
		frappe.db.set_single_value("Institution Settings", final_pay.CAP, 0)
		whole = final_pay.leave_owed(self.lecturer, "2026-12-15")
		frappe.db.set_single_value("Institution Settings", final_pay.PRO_RATA, 1)
		self.assertLessEqual(final_pay.leave_owed(self.lecturer, "2026-12-15"), whole)

		frappe.db.set_single_value("Institution Settings", final_pay.PAY, 0)
		frappe.set_user(PAYROLL)
		payroll.prepare(DECEMBER)
		self.assertIsNone(final_pay.existing(self.lecturer))


class TestPayrollRules(IntegrationTestCase):
	"""Salary dates, the weekend, dated tax tables and the bank payment list (Institution Settings, payroll)"""

	def setUp(self):
		if not frappe.db.exists("Payroll Run", "PAY-2026-11"):
			self.skipTest("run the demo setup first")
		frappe.set_user("Administrator")
		frappe.db.savepoint("payroll_rules_test")
		self.addCleanup(frappe.clear_document_cache, payroll.SETTINGS, payroll.SETTINGS)
		if frappe.db.exists("Payroll Run", payroll.run_name(DECEMBER)):
			frappe.delete_doc("Payroll Run", payroll.run_name(DECEMBER), force=True)
		self.lecturer = frappe.db.get_value("Employee", {"user_id": LECTURER})

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="payroll_rules_test")

	def test_a_salary_starts_on_the_1st_unless_the_university_allows_any_day(self):
		salary = payroll.salary_of(self.lecturer, "2026-12-31")
		values = {"basic": flt(salary.basic) * 2, "pension_member": salary.pension_member}
		frappe.set_user(PAYROLL)
		self.assertRaisesRegex(frappe.ValidationError, "1st", payroll.set_salary, self.lecturer, "2026-12-16", values)
		frappe.db.set_single_value("Institution Settings", "salary_changes_any_day", 1)
		frappe.db.set_single_value("Institution Settings", "salary_changes_need_approval", 0)
		payroll.set_salary(self.lecturer, "2026-12-16", values)
		line = payroll.line_for(frappe._dict(payroll._employee_rows([self.lecturer])[0]), DECEMBER)
		# half the month at each rate: more than the old salary, less than the new
		self.assertGreater(line["basic"], flt(salary.basic) * line["paid_days"] / line["working_days"])
		self.assertLess(line["basic"], flt(salary.basic) * 2)

	def test_the_weekend_is_the_universitys(self):
		from educore.institution import rules

		self.assertEqual(rules.weekend(), {5, 6})
		frappe.db.set_single_value("Institution Settings", "weekend_days", "Friday, Saturday")
		self.assertEqual(rules.weekend(), {4, 5})
		days = payroll._working("2026-12-01", "2026-12-31", set())
		self.assertFalse([d for d in days if d.weekday() in (4, 5)])
		self.assertTrue([d for d in days if d.weekday() == 6])

	def test_tables_for_another_year_stop_the_payroll(self):
		frappe.db.set_single_value(payroll.SETTINGS, {"tables_valid_from": "2026-03-01", "tables_valid_to": "2026-11-30"})
		frappe.clear_document_cache(payroll.SETTINGS, payroll.SETTINGS)
		frappe.set_user(PAYROLL)
		run = payroll.prepare(DECEMBER)
		self.assertRaisesRegex(frappe.ValidationError, "tax tables apply", payroll.submit, run.name)

	def test_only_finance_downloads_the_payment_list_and_again_needs_a_reason(self):
		doc = frappe.get_doc("Payroll Run", "PAY-2026-11")
		rows = payroll.payment_list(doc) if doc.status == payroll.APPROVED else []
		frappe.set_user(PAYROLL)
		self.assertRaises(frappe.PermissionError, payroll.record_export, doc, rows, b"x")
		frappe.set_user(BURSAR)
		if doc.prepared_by == BURSAR:
			self.skipTest("the demo payroll was prepared by the Bursar")
		payroll.record_export(doc, rows, b"x")
		doc.reload()
		self.assertIn(BURSAR, doc.exports)
		self.assertRaises(frappe.ValidationError, payroll.record_export, doc, rows, b"x")
		payroll.record_export(doc, rows, b"x", "The bank rejected the first file")
		self.assertTrue(all(r["account"] for r in rows))
