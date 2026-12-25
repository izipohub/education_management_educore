"""ICT's system health (educore.access.health) and the audit's connection changes and CSV (educore.access.audit)"""

import hashlib

import frappe
from frappe.tests import IntegrationTestCase

from educore.access import audit, health


class TestOperations(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")

	def test_health_reports_every_check(self):
		got = health.report()
		self.assertEqual([c["key"] for c in got["checks"]], [k for k, _l, _f in health.CHECKS])
		for c in got["checks"]:
			self.assertIn(c["status"], (health.OK, health.WARN, health.FAIL))
			# a check that is not ok says what to do
			if c["status"] != health.OK:
				self.assertTrue(c["advice"])
		self.assertIn(got["status"], (health.OK, health.WARN, health.FAIL))
		self.assertIn("educore", got["versions"])

	def test_a_check_that_breaks_is_shown_not_raised(self):
		def broken():
			raise RuntimeError("no redis")

		c = health._check("x", "X", broken)
		self.assertEqual((c["status"], c["advice"]), (health.WARN, "no redis"))

	def test_connection_changes_are_audited_and_the_csv_checks_out(self):
		frappe.db.delete("Integration Endpoint", {"endpoint_name": "Audit test"})
		ep = frappe.get_doc({"doctype": "Integration Endpoint", "endpoint_name": "Audit test", "enabled": 1}).insert()
		audit.note("Integration Endpoint", ep.name, "API key issued")
		rows = audit.events()["rows"]
		self.assertTrue(any(r["kind"] == audit.CONNECTIONS and r["what"] == "API key issued" and r["detail"] == ep.name for r in rows))
		name, content = audit.export_csv()
		self.assertTrue(name.endswith(".csv"))
		text = content.decode().lstrip("\ufeff")
		body, tail = text[: text.rindex("SHA-256")], text[text.rindex("SHA-256") :]
		self.assertIn(hashlib.sha256(body.encode()).hexdigest(), tail)
