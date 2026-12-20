"""The access audit for the Internal Auditor (educore.access.audit)"""

import json

import frappe
from frappe.tests import IntegrationTestCase

from educore.api.v1 import access_audit as api

AUDITOR = "internal-auditor@educore.localhost"
ICT = "ict-administrator@educore.localhost"
REGISTRAR = "registrar@educore.localhost"


def _version(doctype: str, name: str, **data):
	"""What Frappe keeps when a tracked document is saved (it keeps none while tests run)"""
	frappe.get_doc({"doctype": "Version", "ref_doctype": doctype, "docname": name, "data": json.dumps(data)}).insert(ignore_permissions=True)


class TestAccessAudit(IntegrationTestCase):
	def setUp(self):
		if not frappe.db.exists("User", AUDITOR):
			self.skipTest("run the demo setup first")
		frappe.db.savepoint("audit_test")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="audit_test")
		frappe.clear_cache(user=ICT)

	def test_ict_giving_itself_a_role_is_flagged(self):
		frappe.set_user(ICT)
		_version(
			"User",
			ICT,
			added=[["roles", {"role": "Bursar"}], ["roles", {"role": "Employee"}]],
			removed=[["roles", {"role": "Lecturer"}], ["roles", {"role": "Lecturer"}]],
			changed=[["role_profile_name", "ICT Administrator", "Bursar"]],
		)
		frappe.set_user(AUDITOR)
		rows = {r["what"]: r for r in api.events()["rows"] if r["whom"] == ICT and r["by"] == ICT}
		# Employee is added by ERPNext itself: not a decision anyone made
		self.assertEqual(rows["Roles given"]["detail"], "Bursar")
		self.assertEqual(rows["Roles taken away"]["detail"], "Lecturer")
		self.assertEqual(rows["Position changed"]["detail"], "ICT Administrator → Bursar")
		self.assertTrue(all(r["own"] and not r["setup"] for r in rows.values()))

	def test_positions_and_scope_are_listed(self):
		frappe.set_user(ICT)
		_version("User", REGISTRAR, added=[["role_profiles", {"role_profile": "Bursar"}]], removed=[["role_profiles", {"role_profile": "Registrar"}]])
		campus = frappe.get_all("Campus", pluck="name", limit=1)[0]
		perm = frappe.get_doc({"doctype": "User Permission", "user": REGISTRAR, "allow": "Campus", "for_value": campus, "apply_to_all_doctypes": 1}).insert(ignore_permissions=True)
		left = frappe.db.count("User Permission", {"user": REGISTRAR, "allow": "Campus"}) - 1
		frappe.set_user(AUDITOR)
		rows = [r for r in api.events()["rows"] if r["whom"] == REGISTRAR and r["by"] == ICT]
		whats = {r["what"]: r["detail"] for r in rows}
		self.assertEqual(whats["Position given"], "Bursar")
		self.assertEqual(whats["Position taken away"], "Registrar")
		self.assertEqual(whats["Scope narrowed to campus"], campus)
		# the scope taken away again is listed from the deleted record
		frappe.set_user(ICT)
		frappe.delete_doc("User Permission", perm.name, ignore_permissions=True)
		frappe.set_user(AUDITOR)
		out = api.events()
		rows = [r for r in out["rows"] if r["whom"] == REGISTRAR and r["by"] == ICT]
		taken = next(r for r in rows if r["kind"] == "Scope" and r["what"].startswith("Scope taken away"))
		self.assertEqual(taken["detail"], campus)
		if not left:
			self.assertIn("every campus", taken["what"])
		self.assertIn("cut", out)

	def test_approval_matrix_changes_are_listed(self):
		frappe.set_user(REGISTRAR)
		_version(
			"Approval Matrix",
			"Approval Matrix",
			added=[["rights", {"approval": "graduation", "role": "Dean"}], ["rights", {"approval": "graduation", "role": "Registrar"}]],
			removed=[["rights", {"approval": "graduation", "role": "Registrar"}]],
		)
		frappe.set_user(AUDITOR)
		rows = [r for r in api.events()["rows"] if r["kind"] == "Approvals" and r["by"] == REGISTRAR]
		self.assertEqual(rows[0]["what"], "Approval given")
		self.assertEqual(rows[0]["detail"], "Graduation to Dean")
		# a row rewritten in the same save is no change
		self.assertFalse(any(r["at"] == rows[0]["at"] and r["detail"].endswith("Registrar") for r in rows))

	def test_only_the_internal_auditor_reads_it(self):
		for user in (ICT, REGISTRAR, "bursar@educore.localhost"):
			frappe.set_user(user)
			self.assertRaises(frappe.PermissionError, api.events)
