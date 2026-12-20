"""Student cards (educore.academics.cards), a student's own contact details (educore.academics.contact_details) and
the log of who opened a student record (educore.access.record_access)"""

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import flt

from educore.academics import cards
from educore.api.v1 import access_audit, documents, student, student_records

MARTHA = "student1.osh@educore.localhost"


def _as(login: str):
	frappe.set_user(f"{login}@educore.localhost")


class TestCardsAndDetails(IntegrationTestCase):
	def setUp(self):
		self.martha = frappe.db.get_value("Student", {"user": MARTHA})
		if not self.martha:
			self.skipTest("run the demo setup first")
		frappe.db.savepoint("cards_test")
		frappe.set_user("Administrator")
		frappe.db.set_value("Student", self.martha, "image", "/files/no-such-photo.jpg")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="cards_test")
		frappe.local.flags.commit = False

	# --- cards ------------------------------------------------------------------------------------------------

	def test_printing_again_reprints_the_same_card(self):
		frappe.db.set_single_value("Registration Settings", "card_replacement_fee", 150)
		_as("registrar")
		documents.student_card(self.martha)
		first = cards.active(self.martha)
		# printed before: only again with a reason, and each print is kept
		self.assertRaises(frappe.ValidationError, documents.student_card, self.martha)
		documents.student_card(self.martha, "Printer jam")
		again = cards.active(self.martha)
		self.assertEqual(first.name, again.name)
		self.assertEqual(again.printed, 2)
		self.assertEqual([p.reason for p in again.prints], [None, "Printer jam"])
		self.assertFalse(again.prints[1].fee_invoice)  # the first reprint is free (free_card_reprints, default 1)
		self.assertTrue(frappe.local.response.filecontent.startswith(b"%PDF"))
		documents.student_card(self.martha, "Faded print")
		third = cards.active(self.martha).prints[2]
		self.assertEqual(flt(frappe.db.get_value("Sales Invoice", third.fee_invoice, "grand_total")), 150)

	def test_a_card_is_withdrawn_when_studies_end_or_the_student_is_expelled(self):
		_as("registrar")
		card = cards.issue(self.martha).name
		frappe.set_user("Administrator")
		student = frappe.get_doc("Student", self.martha)
		student.educore_completed_on = frappe.utils.nowdate()
		student.save(ignore_permissions=True)
		self.assertEqual(frappe.db.get_value("Student Card", card, "status"), cards.WITHDRAWN)
		frappe.db.set_value("Student", self.martha, "educore_completed_on", None)
		_as("registrar")
		card = cards.issue(self.martha).name
		frappe.set_user("Administrator")
		frappe.db.set_value("Student Card", card, "valid_until", frappe.utils.add_days(frappe.utils.nowdate(), 30))
		# a suspension in force: the card does not confirm, and no new card is issued
		frappe.get_doc(
			{
				"doctype": "Disciplinary Case", "student": self.martha, "incident_date": frappe.utils.nowdate(), "incident": "Test",
				"status": "Decided", "sanction": "Suspension", "suspended_from": frappe.utils.add_days(frappe.utils.nowdate(), -1),
				"suspended_until": frappe.utils.add_days(frappe.utils.nowdate(), 10),
			}
		).insert(ignore_permissions=True)
		frappe.set_user("Guest")
		documents.verify(card=card, code=documents._code(card))
		self.assertEqual(frappe.local.response.pop("http_status_code", None), 410)
		frappe.set_user("Administrator")
		frappe.db.set_value("Student Card", card, "status", cards.REPLACED)
		_as("registrar")
		self.assertRaises(frappe.ValidationError, cards.issue, self.martha)

	def test_a_lost_card_is_replaced_and_the_fee_invoiced(self):
		frappe.db.set_single_value("Registration Settings", "card_replacement_fee", 150)
		_as("registrar")
		old = cards.issue(self.martha)
		record = student_records.replace_card(self.martha, "Lost on campus", 1)
		self.assertEqual(frappe.db.get_value("Student Card", old.name, "status"), cards.LOST)
		new = cards.active(self.martha)
		self.assertEqual(new.replaces, old.name)
		self.assertEqual(flt(frappe.db.get_value("Sales Invoice", new.fee_invoice, "grand_total")), 150)
		self.assertEqual([c["status"] for c in record["cards"]], ["Active", "Lost"])

	def test_cards_are_the_registrys_and_need_a_photograph(self):
		_as("bursar")
		self.assertRaises(frappe.PermissionError, documents.student_card, self.martha)
		_as("examinations-officer")
		self.assertIsNone(student_records.student(self.martha)["cards"])
		frappe.set_user("Administrator")
		frappe.db.set_value("Student", self.martha, "image", None)
		_as("registrar")
		self.assertRaises(frappe.ValidationError, documents.student_card, self.martha)
		self.assertIn(self.martha, [r["name"] for r in cards.waiting()["no_photo"]])

	def test_a_batch_prints_one_card_each(self):
		_as("registrar")
		ready = [r["name"] for r in cards.waiting()["ready"]]
		self.assertIn(self.martha, ready)
		documents.student_cards(self.martha)
		self.assertEqual(len(cards.active(self.martha).prints), 1)
		self.assertNotIn(self.martha, [r["name"] for r in cards.waiting()["ready"]])

	# --- the student's own contact details ----------------------------------------------------------------------

	def test_a_student_updates_their_contact_details_and_next_of_kin(self):
		_as("student1.osh")
		out = student.update_my_details({"student_mobile_number": "+264 81 555 0101", "educore_kin_phone": "+264 81 555 0202", "educore_kin_name": "Ndeshi Shilongo"})
		self.assertIn("Mobile number", out["changed"])
		self.assertEqual(frappe.db.get_value("Student", self.martha, "student_mobile_number"), "+264 81 555 0101")
		row = frappe.get_doc("Student", self.martha).guardians[0]
		self.assertEqual(frappe.db.get_value("Guardian", row.guardian, "mobile_number"), "+264 81 555 0202")
		_as("registrar")
		history = student_records.student(self.martha)["history"]
		self.assertTrue(any(e["event"] == "Contact details updated" for e in history))

	def test_identity_stays_with_the_registry_and_values_are_checked(self):
		_as("student1.osh")
		out = student.update_my_details({"student_name": "Someone Else", "date_of_birth": "2000-01-01"})
		self.assertEqual(out["changed"], [])
		self.assertNotEqual(frappe.db.get_value("Student", self.martha, "student_name"), "Someone Else")
		self.assertRaises(frappe.ValidationError, student.update_my_details, {"student_mobile_number": "call me"})
		self.assertRaises(frappe.ValidationError, student.update_my_details, {"educore_kin_email": "not-an-email"})
		# a next of kin on record may be changed, not removed
		self.assertRaises(frappe.ValidationError, student.update_my_details, {"educore_kin_name": ""})
		_as("registrar")
		self.assertRaises(frappe.PermissionError, student.update_my_details, {"student_mobile_number": "+264 81 000 0000"})

	# --- who opened the record ------------------------------------------------------------------------------------

	def test_opening_a_record_is_logged_once_an_hour_for_the_auditor(self):
		_as("examinations-officer")
		student_records.student(self.martha)
		student_records.student(self.martha)
		rows = frappe.get_all("Student Record Access", filters={"student": self.martha, "viewer": "examinations-officer@educore.localhost"}, fields=["parts"])
		self.assertEqual(len(rows), 1)
		self.assertEqual(rows[0].parts, "attendance, results")
		_as("internal-auditor")
		row = next(r for r in access_audit.events()["rows"] if r["kind"] == "Student records" and r["by"] == "examinations-officer@educore.localhost")
		self.assertIn(self.martha, row["detail"])
