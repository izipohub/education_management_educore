"""Campus facilities (educore.facilities): a room is booked only when no class, examination, closure or other
booking has it; rooms marked for approval wait for the campus's Facilities Manager, never the booker; vehicles go
out and come back with the odometer; outside hire leaves Finance a draft invoice; faults are assigned, fixed and
reopened by the reporter within the days allowed"""

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, add_to_date, get_datetime, getdate, now_datetime, nowdate

from educore.facilities import bookings, maintenance, rooms

D = "@educore.localhost"
OFFICER = "registry-officer.whk" + D
REGISTRAR = "registrar" + D
MANAGER = "facilities-manager.whk" + D
OTHER_MANAGER = "facilities-manager.osh" + D
STUDENT = "student1.whk" + D


def _day(offset: int, weekday: int | None = None):
	day = getdate(add_days(nowdate(), offset))
	while (weekday is None and day.weekday() >= 5) or (weekday is not None and day.weekday() != weekday):
		day = add_days(day, 1)
	return day


class TestFacilities(IntegrationTestCase):
	def setUp(self):
		if not frappe.db.exists("Maintenance Request", {"title": "Broken window"}):
			self.skipTest("run the facilities demo first (educore.setup.demo_facilities)")
		frappe.set_user("Administrator")
		self.room = {r.room_name: r.name for r in frappe.get_all("Room", filters={"campus": "Windhoek Campus"}, fields=["name", "room_name"])}
		self.hilux = frappe.db.get_value("Asset", {"asset_name": "Toyota Hilux N 4417 W"})
		frappe.db.savepoint("facilities_test")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="facilities_test")

	def _book(self, user, room, day, start="10:00", end="11:00", **more):
		frappe.set_user(user)
		return bookings.book({"kind": "Room", "room": self.room[room], "title": more.pop("title", "Test meeting"), "starts_on": f"{day} {start}:00", "ends_on": f"{day} {end}:00", **more})

	def _slot(self, room, day, start, end):
		"""A copy of a demo class moved into 2027 Semester 1"""
		campus = frappe.db.get_value("Room", room, "campus")
		same = frappe.db.sql("select s.name from `tabTimetable Slot` s join `tabRoom` r on r.name = s.room where r.campus = %s limit 1", campus)
		slot = frappe.copy_doc(frappe.get_doc("Timetable Slot", same[0][0]))
		slot.update({"academic_year": "2027", "semester": "Semester 1", "room": room, "day": day, "start_time": start, "end_time": end})
		return slot

	def test_a_room_is_booked_only_when_free(self):
		day = _day(2)
		first = self._book(OFFICER, "Lecture Room 1", day)
		self.assertEqual(first.status, bookings.CONFIRMED)  # an ordinary room is confirmed at once
		self.assertRaises(frappe.ValidationError, self._book, REGISTRAR, "Lecture Room 1", day, "10:30", "11:30")
		self._book(REGISTRAR, "Lecture Room 1", day, "11:00", "12:00")  # back to back is fine

		# closed for repairs
		frappe.set_user("Administrator")
		frappe.get_doc({"doctype": "Room Closure", "room": self.room["Lecture Room 2"], "from_date": day, "to_date": day, "reason": "Painting"}).insert(ignore_permissions=True)
		self.assertRaises(frappe.ValidationError, self._book, OFFICER, "Lecture Room 2", day)

		# a class on Mondays next semester, but not on another day
		self._slot(self.room["Lecture Room 2"], "Monday", "08:00:00", "10:00:00").db_insert()
		self.assertTrue(rooms.clashes(self.room["Lecture Room 2"], "2027-02-08 09:00:00", "2027-02-08 09:30:00"))
		self.assertFalse(rooms.clashes(self.room["Lecture Room 2"], "2027-02-09 09:00:00", "2027-02-09 09:30:00"))

		# an examination in the room
		paper = frappe.db.sql(
			"select p.exam_date, p.start_time, r.room from `tabExamination Paper` p join `tabExamination Paper Room` r on r.parent = p.name limit 1", as_dict=True
		)[0]
		at = add_to_date(f"{paper.exam_date} 00:00:00", seconds=paper.start_time.total_seconds())
		self.assertTrue(any("examination" in c for c in rooms.clashes(paper.room, at, add_to_date(at, minutes=30))))

		# too many people, and the laboratory's safety rules
		self.assertRaises(frappe.ValidationError, self._book, OFFICER, "Lecture Room 2", _day(3), attendees=80)
		self.assertRaises(frappe.ValidationError, self._book, OFFICER, "Science Laboratory", _day(3))
		lab = self._book(OFFICER, "Science Laboratory", _day(3), safety_confirmed=1)
		self.assertEqual(lab.status, bookings.WAITING)

	def test_rooms_needing_approval_wait_for_the_facilities_manager(self):
		booking = self._book(MANAGER, "Main Hall", _day(4), "16:00", "18:00", attendees=150)
		self.assertEqual(booking.status, bookings.WAITING)
		self.assertFalse(bookings.can_decide(booking, MANAGER))  # never one's own
		booking = self._book(OFFICER, "Main Hall", _day(12), "16:00", "18:00", attendees=150)
		self.assertTrue(bookings.can_decide(booking, MANAGER))
		self.assertFalse(bookings.can_decide(booking, OTHER_MANAGER))  # another campus
		frappe.set_user(OTHER_MANAGER)
		self.assertRaises(frappe.PermissionError, bookings.decide, booking.name, True)

		self.assertRaises(frappe.ValidationError, self._book, REGISTRAR, "Main Hall", _day(12), "17:00", "19:00")  # a waiting booking holds the hall
		frappe.set_user(MANAGER)
		bookings.decide(booking.name, True)
		self.assertEqual(frappe.db.get_value("Facility Booking", booking.name, "status"), bookings.CONFIRMED)

		# the booker cancels before the start
		frappe.set_user(OFFICER)
		bookings.cancel(booking.name)
		self.assertEqual(frappe.db.get_value("Facility Booking", booking.name, "status"), bookings.CANCELLED)

	def test_a_pool_vehicle_goes_out_and_comes_back(self):
		day = _day(6)
		frappe.set_user(OFFICER)
		values = {"kind": "Vehicle", "asset": self.hilux, "title": "Bank run", "starts_on": f"{day} 08:00:00", "ends_on": f"{day} 12:00:00"}
		self.assertRaises(frappe.ValidationError, bookings.book, values)  # destination and driver
		driver = frappe.db.get_value("Employee", {"user_id": OFFICER})
		trip = bookings.book({**values, "destination": "Windhoek CBD", "driver": driver})
		self.assertEqual(trip.status, bookings.WAITING)

		frappe.set_user(MANAGER)
		self.assertRaises(frappe.ValidationError, bookings.hand_out, trip.name, 52_000)  # not yet approved
		bookings.decide(trip.name, True)
		self.assertRaises(frappe.ValidationError, bookings.hand_out, trip.name)  # the odometer
		bookings.hand_out(trip.name, 52_000)
		self.assertRaises(frappe.ValidationError, bookings.take_back, trip.name, 51_000, "Good")
		self.assertRaises(frappe.ValidationError, bookings.take_back, trip.name, 52_090, "Damaged")  # says what
		trip = bookings.take_back(trip.name, 52_090, "Damaged", "Cracked windscreen")
		self.assertEqual((trip.status, trip.distance), (bookings.RETURNED, 90))
		fault = frappe.get_all("Maintenance Request", filters={"asset": self.hilux, "status": maintenance.REPORTED}, fields=["priority", "title"])
		self.assertEqual(fault[0].priority, "High")

		# the vehicle is now out of order for others
		self.assertNotIn(self.hilux, [a["name"] for a in bookings.free_assets("Vehicle", "Windhoek Campus", f"{_day(8)} 08:00:00", f"{_day(8)} 09:00:00")])

	def test_outside_hire_leaves_finance_a_draft_invoice(self):
		day = _day(9, weekday=5)
		values = {
			"room": self.room["Main Hall"], "title": "Wedding reception", "starts_on": f"{day} 10:00:00", "ends_on": f"{day} 13:15:00",
			"organisation": "Test Events CC", "contact_name": "J. Nangolo",
		}
		frappe.set_user(OFFICER)
		self.assertRaises(frappe.PermissionError, bookings.outside_hire, values)
		frappe.set_user(MANAGER)
		self.assertRaises(frappe.ValidationError, bookings.outside_hire, {**values, "room": self.room["Lecture Room 1"]})  # not for hire
		hire = bookings.outside_hire(values)
		self.assertEqual((hire.status, hire.fee), (bookings.CONFIRMED, 450 * 3.5))  # to the half hour
		invoice = frappe.get_doc("Sales Invoice", hire.sales_invoice)
		self.assertEqual((invoice.docstatus, invoice.grand_total >= 1575, invoice.items[0].item_code), (0, True, bookings.HIRE_ITEM))
		bookings.cancel(hire.name, "Event called off")
		self.assertFalse(frappe.db.exists("Sales Invoice", invoice.name))  # the draft goes with it

	def test_examinations_and_classes_respect_bookings(self):
		frappe.set_user("Administrator")
		paper = frappe.get_doc("Examination Paper", frappe.get_all("Examination Paper Room", pluck="parent", limit=1)[0])
		room = paper.rooms[0].room
		day = _day(5)
		frappe.get_doc(
			{"doctype": "Facility Booking", "kind": "Room", "room": room, "campus": frappe.db.get_value("Room", room, "campus"), "title": "Workshop", "status": bookings.CONFIRMED,
			 "starts_on": f"{day} 08:00:00", "ends_on": f"{day} 17:00:00", "booked_by": OFFICER, "booker_name": "Registry Officer"}
		).insert(ignore_permissions=True)
		paper.exam_date = day
		self.assertRaises(frappe.ValidationError, rooms.check_paper, paper)

		wednesday = getdate("2027-02-03")
		frappe.get_doc(
			{"doctype": "Facility Booking", "kind": "Room", "room": room, "campus": frappe.db.get_value("Room", room, "campus"), "title": "Orientation", "status": bookings.CONFIRMED,
			 "starts_on": f"{wednesday} 09:00:00", "ends_on": f"{wednesday} 12:00:00", "booked_by": OFFICER, "booker_name": "Registry Officer"}
		).insert(ignore_permissions=True)
		self.assertRaises(frappe.ValidationError, rooms.check_slot, self._slot(room, "Wednesday", "10:00:00", "12:00:00"))
		rooms.check_slot(self._slot(room, "Wednesday", "13:00:00", "15:00:00"))
		rooms.check_slot(self._slot(room, "Thursday", "10:00:00", "12:00:00"))

	def test_a_fault_is_assigned_fixed_and_reopened(self):
		frappe.set_user(STUDENT)
		self.assertRaises(frappe.ValidationError, maintenance.report, {"campus": "Windhoek Campus", "title": "Leak"})  # says what
		fault = maintenance.report(
			{"campus": "Windhoek Campus", "room": self.room["Lecture Room 2"], "title": "Leaking tap", "description": "The tap by the door drips."},
			photo=(b"\x89PNG\r\n\x1a\n" + b"0" * 64, "tap.png"),
		)
		self.assertEqual((fault.reporter_kind, fault.priority, fault.status), ("Student", "Normal", maintenance.REPORTED))
		self.assertTrue(frappe.db.get_value("Maintenance Request", fault.name, "photo"))
		self.assertRaises(frappe.PermissionError, maintenance.assign, fault.name, "High", contractor="Coastal Air Conditioning")

		frappe.db.set_single_value("Facilities Settings", "fault_clock", maintenance.ALL_HOURS)
		frappe.clear_document_cache("Facilities Settings", "Facilities Settings")
		frappe.set_user(MANAGER)
		technician = frappe.db.get_value("Employee", {"user_id": REGISTRAR})
		self.assertRaises(frappe.ValidationError, maintenance.assign, fault.name, "High", technician, "Coastal Air Conditioning")  # one or the other
		fault = maintenance.assign(fault.name, "Urgent", technician=technician)
		self.assertEqual(fault.technician_user, REGISTRAR)
		self.assertLessEqual(fault.due_by, add_to_date(now_datetime(), hours=4, as_datetime=True))

		frappe.set_user(OFFICER)  # neither technician nor manager
		self.assertRaises(frappe.PermissionError, maintenance.done, fault.name, "Fixed")
		frappe.set_user(REGISTRAR)
		self.assertRaises(frappe.ValidationError, maintenance.done, fault.name, "")
		maintenance.done(fault.name, "Replaced the washer")

		frappe.set_user(OFFICER)  # only the reporter reopens
		self.assertRaises(frappe.PermissionError, maintenance.reopen, fault.name, "Still drips")
		frappe.set_user(STUDENT)
		fault = maintenance.reopen(fault.name, "Still drips")
		self.assertEqual((fault.status, fault.reopened), (maintenance.ASSIGNED, 1))

		frappe.set_user(REGISTRAR)
		maintenance.done(fault.name, "Replaced the tap")
		frappe.db.set_value("Maintenance Request", fault.name, "done_on", add_days(now_datetime(), -8))
		frappe.set_user(STUDENT)
		self.assertRaises(frappe.PermissionError, maintenance.reopen, fault.name, "Again")  # more than a week later

	def test_working_hours_hold_and_escalation(self):
		from educore.institution import working_time

		# a Friday at 16:00 plus 4 working hours (08:00 to 17:00, no weekend): Monday 11:00, unless Monday is a holiday
		friday = get_datetime("2027-03-05 16:00:00")
		due = working_time.add_working_hours(friday, 4, "08:00:00", "17:00:00")
		self.assertGreater(due, get_datetime("2027-03-08 10:59:00"))
		self.assertEqual(due.strftime("%H:%M"), "11:00")
		self.assertAlmostEqual(working_time.working_hours_between(friday, due, "08:00:00", "17:00:00"), 4)

		frappe.db.set_single_value("Facilities Settings", "fault_clock", maintenance.ALL_HOURS)
		frappe.clear_document_cache("Facilities Settings", "Facilities Settings")
		frappe.set_user(STUDENT)
		fault = maintenance.report({"campus": "Windhoek Campus", "title": "No power", "description": "Sockets in Lecture Room 2."})
		frappe.set_user(MANAGER)
		technician = frappe.db.get_value("Employee", {"user_id": REGISTRAR})
		fault = maintenance.assign(fault.name, "Urgent", technician=technician)
		# on hold: not overdue while held, and the target moves on
		frappe.set_user(OFFICER)
		self.assertRaises(frappe.PermissionError, maintenance.hold, fault.name, "Parts")
		frappe.set_user(REGISTRAR)
		self.assertRaises(frappe.ValidationError, maintenance.hold, fault.name, "")
		fault = maintenance.hold(fault.name, "Waiting for a breaker")
		frappe.db.set_value("Maintenance Request", fault.name, {"due_by": add_to_date(now_datetime(), hours=-1), "held_since": add_to_date(now_datetime(), hours=-30)})
		self.assertFalse(maintenance.overdue(frappe.get_doc("Maintenance Request", fault.name)))
		fault = maintenance.resume(fault.name)
		self.assertEqual(fault.status, maintenance.ASSIGNED)
		self.assertGreater(get_datetime(fault.due_by), now_datetime())

		# past the target: the Facilities Managers, then past twice the target their line managers
		frappe.set_user("Administrator")
		frappe.db.set_value("Maintenance Request", fault.name, "due_by", add_to_date(now_datetime(), hours=-1))
		maintenance.escalate()
		self.assertEqual(frappe.db.get_value("Maintenance Request", fault.name, "escalated"), 1)
		frappe.db.set_value("Maintenance Request", fault.name, "due_by", add_to_date(now_datetime(), hours=-10))
		maintenance.escalate()
		self.assertEqual(frappe.db.get_value("Maintenance Request", fault.name, "escalated"), 2)

		# reopened: a new target from the reopen, not the old one
		frappe.set_user(REGISTRAR)
		maintenance.done(fault.name, "New breaker")
		frappe.set_user(STUDENT)
		fault = maintenance.reopen(fault.name, "Off again")
		self.assertGreater(get_datetime(fault.due_by), now_datetime())
		self.assertEqual(fault.escalated, 0)

	def test_overdue_faults_are_flagged(self):
		frappe.set_user(STUDENT)
		fault = maintenance.report({"campus": "Windhoek Campus", "title": "Lift stuck", "description": "Between floors 1 and 2."})
		self.assertFalse(maintenance.overdue(fault))
		fault.due_by = add_to_date(now_datetime(), hours=-1)
		self.assertTrue(maintenance.overdue(fault))
		frappe.set_user("Administrator")
		settings = frappe.get_doc("Facilities Settings")
		settings.urgent_hours = 100  # slower than High
		self.assertRaises(frappe.ValidationError, settings.save)
