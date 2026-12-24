"""OneRoster 1.1 CSV out and results in (educore.learning.oneroster)"""

import csv
import io
import zipfile

import frappe
from frappe.tests import IntegrationTestCase

from educore.learning import events, oneroster


def _files(content: bytes) -> dict[str, list[dict]]:
	z = zipfile.ZipFile(io.BytesIO(content))
	return {n[:-4]: list(csv.DictReader(io.StringIO(z.read(n).decode()))) for n in z.namelist()}


class TestOneRoster(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")

	def _year(self):
		for year in frappe.get_all("Student Group", filters={"group_based_on": "Course", "disabled": 0}, pluck="academic_year", distinct=True):
			if year and frappe.get_all("Student Group Student", filters={"active": 1, "parent": ("in", frappe.get_all("Student Group", filters={"academic_year": year, "group_based_on": "Course", "disabled": 0, "course": ("is", "set")}, pluck="name"))}, limit=1):
				return year
		self.skipTest("no classes with students in the demo data")

	def test_export_is_a_consistent_bulk_roster(self):
		year = self._year()
		files = _files(oneroster.zip_of(oneroster.roster(year)))
		manifest = {r["propertyName"]: r["value"] for r in files["manifest"]}
		self.assertEqual(manifest["oneroster.version"], "1.1")
		self.assertEqual(manifest["file.users"], "bulk")
		self.assertEqual(list(files["users"][0].keys()), oneroster.COLUMNS["users"])
		orgs = {o["sourcedId"] for o in files["orgs"]}
		classes = {c["sourcedId"] for c in files["classes"]}
		users = {u["sourcedId"] for u in files["users"]}
		courses = {c["sourcedId"] for c in files["courses"]}
		self.assertTrue(classes and users)
		# every reference points at a row that is in the export
		for c in files["classes"]:
			self.assertIn(c["courseSourcedId"], courses)
			self.assertIn(c["schoolSourcedId"], orgs)
		for e in files["enrollments"]:
			self.assertIn(e["classSourcedId"], classes)
			self.assertIn(e["userSourcedId"], users)
			self.assertIn(e["role"], ("student", "teacher"))
		# results only from published mark sheets
		published = set(frappe.get_all("Mark Sheet", filters={"status": "Published"}, pluck="student_group"))
		for item in files["lineItems"]:
			self.assertIn(item["classSourcedId"], published)

	def test_results_come_in_as_evidence_once(self):
		group = next(
			(
				g
				for g in frappe.get_all("Student Group", filters={"group_based_on": "Course", "disabled": 0}, fields=["name", "course"], limit=50)
				if g.course and frappe.db.exists("Student Group Student", {"parent": g.name, "active": 1})
			),
			None,
		)
		if not group:
			self.skipTest("no class with students in the demo data")
		student = frappe.get_all("Student Group Student", filters={"parent": group.name, "active": 1}, pluck="student", limit=1)[0]
		for doctype in ("External Result", "Integration Event", "Integration Endpoint"):
			frappe.db.delete(doctype)
		frappe.get_doc({"doctype": "Integration Endpoint", "endpoint_name": "Canvas", "kind": "Learning platform", "enabled": 1, "receives": 1}).insert()

		def pack(score):
			buf = io.BytesIO()
			with zipfile.ZipFile(buf, "w") as z:
				z.writestr("lineItems.csv", f"sourcedId,title,classSourcedId,resultValueMax\nquiz-1,Quiz 1,{group.name},20\n")
				z.writestr(
					"results.csv",
					f"sourcedId,lineItemSourcedId,studentSourcedId,score\nr-1,quiz-1,{student},{score}\nr-2,quiz-1,NOT-A-STUDENT,5\n",
				)
			return buf.getvalue()

		self.assertEqual(oneroster.take_results("Canvas", pack(15)), {"new": 1, "changed": 0, "skipped": 1})
		self.assertEqual(oneroster.take_results("Canvas", pack(18))["changed"], 1)
		self.assertEqual(frappe.db.count("External Result"), 1)
		self.assertEqual(events.scores_for(group.name, "quiz-1", 10)["scores"], {student: 9.0})
		with self.assertRaises(frappe.ValidationError):
			oneroster.take_results("Canvas", b"not a zip")
