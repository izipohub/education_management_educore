"""Purchasing and assets (educore.procurement; educore.api.v1.purchase_requests): the budget holder approves (the
Bursar too over the limit or the budget), never one's own; Procurement orders only from an approved request with
its quotations; assets are acknowledged, handed over before leaving, and disposed of only once approved"""

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, nowdate

from educore.api.v1 import my_hr, purchase_requests
from educore.procurement import assets, orders, requests

D = "@educore.localhost"
OFFICER = "registry-officer.whk" + D
DIRECTOR = "campus-director.whk" + D
REGISTRAR = "registrar" + D
BURSAR = "bursar" + D
STORES = "stores-officer.whk" + D
COMPANY = "EduCore Demo University"


class TestProcurement(IntegrationTestCase):
	def setUp(self):
		if not frappe.db.exists("Item", "PAPER-A4"):
			self.skipTest("run the procurement demo first (educore.setup.demo_procurement)")
		frappe.set_user("Administrator")
		frappe.db.savepoint("procurement_test")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="procurement_test")
		frappe.clear_document_cache(requests.SETTINGS, requests.SETTINGS)

	def _send(self, user, total, unit="Registry - EDU", purpose="Test purchase"):
		frappe.set_user(user)
		data = purchase_requests.send({"department": unit, "campus": "Windhoek Campus", "purpose": purpose, "items": [{"description": "Things", "qty": 1, "rate": total}]})
		return data["mine"][0]

	def _order(self, request, supplier="Namib Office Supplies", rate=100, qty=1, item="PAPER-A4", submit=True):
		po = frappe.get_doc(
			{
				"doctype": "Purchase Order", "supplier": supplier, "company": COMPANY, "educore_purchase_request": request,
				"transaction_date": nowdate(), "schedule_date": add_days(nowdate(), 7),
				"items": [{"item_code": item, "qty": qty, "rate": rate, "uom": "Nos", "conversion_factor": 1, "schedule_date": add_days(nowdate(), 7), "warehouse": "Windhoek Campus Stores - EDU"}],
			}
		).insert(ignore_permissions=True)
		if submit:
			po.submit()
		return po

	def _quote(self, request, supplier, rate=100, item="PAPER-A4"):
		frappe.get_doc(
			{"doctype": "Supplier Quotation", "supplier": supplier, "company": COMPANY, "educore_purchase_request": request, "items": [{"item_code": item, "qty": 1, "rate": rate, "uom": "Nos", "conversion_factor": 1}]}
		).insert(ignore_permissions=True).submit()

	def test_unit_budgets_are_for_staff_only(self):
		frappe.set_user(OFFICER)
		self.assertIn("left", purchase_requests.budget("Registry - EDU"))
		frappe.set_user("student1.whk" + D)
		self.assertRaises(frappe.PermissionError, purchase_requests.budget, "Registry - EDU")

	def test_the_budget_holder_approves_returns_or_refuses(self):
		row = self._send(OFFICER, 900)
		self.assertEqual((row["status"], row["budget_holder_name"], row["quotes_needed"]), (requests.HOLDER, "Bernadette Kruger", requests.ONE))
		self.assertFalse(row["can_decide"])  # never one's own
		left = requests.budget("Registry - EDU")["left"]

		frappe.set_user(REGISTRAR)  # not the budget holder
		self.assertRaises(frappe.PermissionError, purchase_requests.decide, row["name"], "approve")
		frappe.set_user(DIRECTOR)
		self.assertIn(row["name"], [r["name"] for r in purchase_requests.overview()["to_decide"]])
		self.assertRaises(frappe.ValidationError, purchase_requests.decide, row["name"], "return")  # says why
		purchase_requests.decide(row["name"], "return", "Get the toner from central stores")

		frappe.set_user(OFFICER)
		mine = next(r for r in purchase_requests.overview()["mine"] if r["name"] == row["name"])
		self.assertTrue(mine["can_change"])
		purchase_requests.send({"department": "Registry - EDU", "purpose": "Paper only", "items": [{"description": "Paper", "qty": 5, "rate": 95}]}, row["name"])
		frappe.set_user(DIRECTOR)
		purchase_requests.decide(row["name"], "approve")
		self.assertEqual(frappe.db.get_value(requests.DOCTYPE, row["name"], "status"), requests.APPROVED)
		self.assertEqual(requests.budget("Registry - EDU")["left"], left - 475)

	def test_the_bursar_approves_over_the_limit_or_the_budget(self):
		row = self._send(OFFICER, 60_000)  # over N$50,000
		frappe.set_user(DIRECTOR)
		purchase_requests.decide(row["name"], "approve")
		self.assertEqual(frappe.db.get_value(requests.DOCTYPE, row["name"], "status"), requests.BURSAR)
		frappe.set_user(DIRECTOR)
		self.assertRaises(frappe.PermissionError, purchase_requests.decide, row["name"], "approve")
		frappe.set_user(BURSAR)
		purchase_requests.decide(row["name"], "approve")
		self.assertEqual(frappe.db.get_value(requests.DOCTYPE, row["name"], "status"), requests.APPROVED)

		# over what is left of the budget: the budget holder says why, then the Bursar decides
		frappe.db.set_value("Unit Budget", {"department": "Registry - EDU", "year": frappe.utils.getdate().year}, "amount", 61_000)
		row = self._send(OFFICER, 2_000)
		self.assertTrue(row["over_budget"])
		frappe.set_user(DIRECTOR)
		self.assertRaises(frappe.ValidationError, purchase_requests.decide, row["name"], "approve")
		purchase_requests.decide(row["name"], "approve", "The counter cannot run without it")
		self.assertEqual(frappe.db.get_value(requests.DOCTYPE, row["name"], "status"), requests.BURSAR)

		# the Bursar's own request: someone else approves it
		row = self._send(BURSAR, 70_000, unit="Finance - EDU")
		frappe.set_user("Administrator")
		frappe.db.set_value(requests.DOCTYPE, row["name"], "status", requests.BURSAR)
		frappe.set_user(BURSAR)
		self.assertRaises(frappe.PermissionError, purchase_requests.decide, row["name"], "approve")

	def test_orders_need_an_approved_request_and_its_quotations(self):
		frappe.set_user("Administrator")
		self.assertRaises(frappe.ValidationError, self._order, None)
		row = self._send(OFFICER, 9_000)  # three quotations
		frappe.set_user("Administrator")
		self.assertRaises(frappe.ValidationError, self._order, row["name"])  # not approved yet
		frappe.set_user(DIRECTOR)
		purchase_requests.decide(row["name"], "approve")
		frappe.set_user("Administrator")
		self._quote(row["name"], "Namib Office Supplies", 8_900)
		self._quote(row["name"], "Windhoek Computer Centre", 9_100)
		self.assertRaises(frappe.ValidationError, self._order, row["name"], rate=8_900)  # two of three
		self._quote(row["name"], "Swakop Seating", 9_200)
		self.assertEqual(orders.quotations(row["name"]), 3)
		self.assertRaises(frappe.ValidationError, self._order, row["name"], rate=9_950)  # over the 10% tolerance
		po = self._order(row["name"], rate=8_900)
		self.assertEqual(frappe.db.get_value(requests.DOCTYPE, row["name"], "status"), requests.ORDERED)

		receipt = frappe.get_doc("Purchase Order", po.name)
		from erpnext.buying.doctype.purchase_order.purchase_order import make_purchase_receipt

		pr = make_purchase_receipt(receipt.name)
		pr.insert(ignore_permissions=True)
		pr.submit()
		self.assertEqual(frappe.db.get_value(requests.DOCTYPE, row["name"], "status"), requests.RECEIVED)

	def test_above_the_three_quotation_limit_the_bid_committee_decides(self):
		row = self._send(OFFICER, 110_000)
		frappe.set_user(DIRECTOR)
		purchase_requests.decide(row["name"], "approve", "Needed")
		frappe.set_user(BURSAR)
		purchase_requests.decide(row["name"], "approve")
		self.assertEqual(frappe.db.get_value(requests.DOCTYPE, row["name"], "quotes_needed"), requests.BID)
		frappe.set_user("Administrator")
		self.assertRaises(frappe.ValidationError, self._order, row["name"], rate=105_000)
		frappe.get_doc(
			{
				"doctype": "Committee Resolution", "committee": "Bid Committee", "reference": "BC 1/2099", "resolved_on": nowdate(), "title": "Award to Namib Office Supplies",
				"decision": "Awarded to the lowest compliant bid.", "reference_doctype": requests.DOCTYPE, "reference_name": row["name"],
			}
		).insert(ignore_permissions=True)
		self._order(row["name"], rate=105_000)
		self.assertEqual(frappe.db.get_value(requests.DOCTYPE, row["name"], "status"), requests.ORDERED)

	def test_custody_hand_over_and_disposal(self):
		laptop = frappe.db.get_value("Asset", {"asset_name": "Laptop, Registry counter"})
		officer = frappe.db.get_value("Employee", {"user_id": OFFICER})
		frappe.set_user(OFFICER)
		mine = next(a for a in my_hr.overview()["assets"] if a["name"] == laptop)
		self.assertIsNone(mine["acknowledged_on"])
		mine = next(a for a in my_hr.acknowledge_asset(laptop)["assets"] if a["name"] == laptop)
		self.assertTrue(mine["acknowledged_on"])
		frappe.set_user(REGISTRAR)
		self.assertRaises(frappe.PermissionError, my_hr.acknowledge_asset, laptop)

		# not marked as having left while the laptop is in their custody
		frappe.set_user("Administrator")
		employee = frappe.get_doc("Employee", officer)
		employee.status, employee.relieving_date = "Left", nowdate()
		self.assertRaises(frappe.ValidationError, employee.save)

		# written off only once approved, and not by the person who asked
		frappe.set_user(STORES)
		disposal = frappe.get_doc({"doctype": "Asset Disposal", "asset": laptop, "method": "Write-off", "reason": "Screen broken"}).insert()
		frappe.set_user("Administrator")
		self.assertRaises(frappe.ValidationError, assets.scrap_asset, laptop)
		frappe.set_user(STORES)
		self.assertRaises(frappe.PermissionError, purchase_requests.decide_disposal, disposal.name, 1)
		frappe.set_user(BURSAR)
		self.assertIn(disposal.name, [d["name"] for d in purchase_requests.overview()["disposals"]])
		purchase_requests.decide_disposal(disposal.name, 1)
		frappe.set_user(STORES)
		self.assertRaises(frappe.PermissionError, assets.scrap_asset, laptop)  # Finance writes it off, not the requester
		frappe.set_user("Administrator")
		assets.scrap_asset(laptop)
		self.assertEqual(frappe.db.get_value("Asset", laptop, "status"), "Scrapped")
		self.assertEqual(frappe.db.get_value("Asset Disposal", disposal.name, "status"), assets.DONE)

	def test_the_yearly_verification(self):
		frappe.set_user(STORES)
		doc = frappe.get_doc({"doctype": "Asset Verification", "campus": "Windhoek Campus", "year": 2099}).insert()
		self.assertGreaterEqual(len(doc.lines), 4)
		self.assertRaises(frappe.ValidationError, doc.submit)  # each asset answered first
		doc = frappe.get_doc("Asset Verification", doc.name)
		hall = frappe.db.get_value("Room", {"room_name": "Main Hall", "campus": "Windhoek Campus"})
		for line in doc.lines:
			line.found = "Where recorded"
		doc.lines[0].found, doc.lines[0].actual_room = "In another room", hall
		doc.lines[1].found = "Not found"
		doc.save()
		doc.submit()
		self.assertEqual(doc.not_found, 1)
		self.assertEqual(frappe.db.get_value("Asset", doc.lines[0].asset, "educore_room"), hall)
		self.assertIsNone(frappe.db.get_value("Asset", doc.lines[1].asset, "educore_last_verified"))
