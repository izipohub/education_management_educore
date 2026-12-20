"""Staff check-in (educore.staff.attendance; educore.api.v1.staff_attendance): administrative staff check in on
campus (away only with a reason), each working day is judged against HR's hours, and the line manager decides a
flagged day; only an absence they confirm becomes unpaid leave, and not once the month's payroll is submitted"""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import get_datetime

from educore.api.v1 import session, staff_attendance
from educore.staff import attendance, leave

D = "@educore.localhost"
CASHIER = "cashier.osh" + D
DIRECTOR = "campus-director.osh" + D
REGISTRAR = "registrar" + D
LECTURER = "lecturer.comp.whk" + D
HR = "hr-manager" + D
OSHAKATI = (-17.7883, 15.7044)


class TestStaffAttendance(IntegrationTestCase):
	def setUp(self):
		if not frappe.db.exists("Employee", {"user_id": CASHIER}):
			self.skipTest("run the demo setup first")
		frappe.set_user("Administrator")
		frappe.db.savepoint("attendance_test")
		self.cashier = frappe.db.get_value("Employee", {"user_id": CASHIER})
		frappe.db.set_value("Campus", "Oshakati Campus", {"latitude": OSHAKATI[0], "longitude": OSHAKATI[1], "check_in_radius": 300})
		frappe.db.set_single_value(attendance.SETTINGS, "checking_from", "2026-11-23")
		frappe.clear_document_cache(attendance.SETTINGS, attendance.SETTINGS)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="attendance_test")
		frappe.clear_document_cache(attendance.SETTINGS, attendance.SETTINGS)

	def _logs(self, day, *pairs):
		frappe.db.delete("Employee Checkin", {"employee": self.cashier, "time": ("between", (f"{day} 00:00:00", f"{day} 23:59:59"))})
		for kind, at in pairs:
			doc = frappe.get_doc({"doctype": "Employee Checkin", "employee": self.cashier, "log_type": kind, "time": get_datetime(f"{day} {at}")})
			doc.flags.ignore_permissions = True
			doc.insert()

	def test_who_checks_in(self):
		frappe.set_user(CASHIER)
		self.assertTrue(session.me()["checks_in"])
		frappe.set_user(LECTURER)
		self.assertFalse(session.me()["checks_in"])
		self.assertEqual(staff_attendance.mine(), {"checks_in": False})
		self.assertRaises(frappe.PermissionError, staff_attendance.check, *OSHAKATI)
		# HR takes the lecturers off the exempt positions: they check in too
		frappe.set_user(HR)
		setup = staff_attendance.setup()
		staff_attendance.save_setup({**setup, "exempt": [p for p in setup["exempt"] if p != "Lecturer"]})
		frappe.set_user(LECTURER)
		self.assertTrue(staff_attendance.mine()["checks_in"])

	def test_on_campus_or_away_with_a_reason(self):
		today = frappe.utils.nowdate()
		self._logs(today)
		frappe.set_user(CASHIER)
		with patch("educore.staff.attendance.now_datetime", return_value=get_datetime(f"{today} 07:55:00")):
			data = staff_attendance.check(OSHAKATI[0] + 0.001, OSHAKATI[1], 15)  # about 110 metres away: on campus
		self.assertEqual((data["log_type"], data["off_campus"], data["next"]), ("IN", False, "OUT"))
		with patch("educore.staff.attendance.now_datetime", return_value=get_datetime(f"{today} 07:55:30")):
			self.assertRaises(frappe.ValidationError, staff_attendance.check, *OSHAKATI)  # a moment ago
		with patch("educore.staff.attendance.now_datetime", return_value=get_datetime(f"{today} 11:00:00")):
			# Ondangwa, 30 km from the campus: away, so a reason first; a device without a location is away too
			asked = staff_attendance.check(-17.912, 15.952, 20)
			self.assertTrue(asked["needs_reason"])
			self.assertEqual(asked["campus"], "Oshakati Campus")  # the nearest located campus
			self.assertTrue(staff_attendance.check(None, None)["needs_reason"])
			data = staff_attendance.check(-17.912, 15.952, 20, "Meeting at the regional office")
		self.assertEqual((data["log_type"], data["off_campus"]), ("OUT", True))
		self.assertEqual(data["today"]["away"], ["Meeting at the regional office"])

	def test_a_rough_location_does_not_confirm_the_campus(self):
		today = frappe.utils.nowdate()
		self._logs(today)
		frappe.set_user(CASHIER)
		with patch("educore.staff.attendance.now_datetime", return_value=get_datetime(f"{today} 07:55:00")):
			# inside the circle, but accurate only to 5 km
			self.assertTrue(staff_attendance.check(OSHAKATI[0], OSHAKATI[1], 5000)["needs_reason"])

	def test_days_are_judged_and_the_manager_decides(self):
		# grace 15 minutes on 08:00 to 17:00
		self._logs("2026-11-23", ("IN", "08:20:00"), ("OUT", "17:00:00"))  # late
		self._logs("2026-11-24", ("IN", "08:00:00"), ("OUT", "16:30:00"))  # left early
		self._logs("2026-11-25", ("IN", "08:00:00"))  # no check-out
		self._logs("2026-11-26")  # absent
		self._logs("2026-11-27", ("IN", "08:10:00"), ("OUT", "16:50:00"))  # within the grace
		self._logs("2026-11-30", ("IN", "08:00:00"), ("OUT", "17:00:00"))  # on time: the month's report doesn't hang on the demo's dates
		self._logs("2026-12-03")  # absent
		week = attendance.days([self.cashier], "2026-11-21", "2026-11-27")[self.cashier]
		self.assertEqual([d["flags"] for d in week], [[], [], ["Late"], ["Left early"], ["No check-out"], ["Absent"], []])
		self.assertFalse(week[0]["judged"])  # Saturday

		frappe.set_user(CASHIER)
		staff_attendance.explain("2026-11-26", "My child was ill")
		self.assertRaises(frappe.ValidationError, staff_attendance.explain, "2026-11-27", "Nothing to explain")
		self.assertRaises(frappe.PermissionError, staff_attendance.team)

		frappe.set_user(REGISTRAR)  # not their manager
		self.assertRaises(frappe.PermissionError, attendance.decide, self.cashier, "2026-11-26", attendance.EXCUSED)

		frappe.set_user(DIRECTOR)
		data = staff_attendance.team()
		absent = next(r for r in data["review"] if r["employee"] == self.cashier and r["date"] == "2026-11-26")
		self.assertEqual(absent["explanation"], "My child was ill")
		self.assertRaises(frappe.ValidationError, staff_attendance.decide, self.cashier, "2026-11-24", attendance.NOT_EXCUSED)  # says why
		self.assertRaises(frappe.ValidationError, staff_attendance.decide, self.cashier, "2026-11-23", attendance.UNPAID, "Late")  # only absence
		# November's payroll is approved: unpaid leave there only where the university corrects paid months
		frappe.db.set_single_value("Institution Settings", "payroll_corrects_paid_months", 0)
		self.assertRaises(frappe.ValidationError, staff_attendance.decide, self.cashier, "2026-11-26", attendance.UNPAID, "No leave applied for")
		frappe.db.set_single_value("Institution Settings", "payroll_corrects_paid_months", 1)
		staff_attendance.decide(self.cashier, "2026-11-26", attendance.EXCUSED)
		data = staff_attendance.decide(self.cashier, "2026-12-03", attendance.UNPAID, "No word from you all day")
		self.assertFalse(any(r["employee"] == self.cashier and r["date"] in ("2026-11-26", "2026-12-03") for r in data["review"]))
		note = frappe.get_doc(attendance.NOTE, {"employee": self.cashier, "date": "2026-12-03"})
		self.assertEqual(note.flagged, "Absent")
		self.assertEqual(frappe.db.get_value("Leave Application", note.leave_application, ["leave_type", "status", "docstatus"]), (leave.UNPAID, leave.APPROVED, 1))
		self.assertRaises(frappe.ValidationError, staff_attendance.decide, self.cashier, "2026-12-03", attendance.EXCUSED)  # decided

		report = next(r for r in staff_attendance.report("2026-11-01")["rows"] if r["employee"] == self.cashier)
		self.assertEqual((report["late"], report["left_early"], report["no_check_out"], report["absent"]), (1, 1, 1, 1))

	def test_settings_and_campus_points(self):
		frappe.set_user("hr-officer" + D)
		self.assertRaises(frappe.PermissionError, staff_attendance.save_campus, "Oshakati Campus", 1, 1, 300)
		frappe.set_user(HR)
		setup = staff_attendance.setup()
		self.assertRaises(frappe.ValidationError, staff_attendance.save_setup, {**setup, "starts_at": "17:00", "ends_at": "08:00"})
		self.assertRaises(frappe.ValidationError, staff_attendance.save_campus, "Oshakati Campus", -17.7, None, 300)
		self.assertRaises(frappe.ValidationError, staff_attendance.save_campus, "Oshakati Campus", -17.7, 15.7, 10)
		data = staff_attendance.save_campus("Oshakati Campus", -17.79, 15.70, 500)
		osh = next(c for c in data["campuses"] if c["name"] == "Oshakati Campus")
		self.assertEqual((osh["latitude"], osh["check_in_radius"]), (-17.79, 500))
