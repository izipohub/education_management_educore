"""Signed events to and from connected systems (educore.learning.events)"""

import json
import time
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from educore.learning import events

SECRET = "test-secret-0123456789"


class Answer:
	def __init__(self, code):
		self.status_code = code


class TestIntegrationEvents(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		for doctype in ("Integration Event", "External Result", "Integration Endpoint"):
			frappe.db.delete(doctype)
		self.all = self._endpoint("Everything", "")
		self.some = self._endpoint("Results only", "results.published")

	def _endpoint(self, name, listed, receives=0):
		return frappe.get_doc(
			{
				"doctype": "Integration Endpoint",
				"endpoint_name": name,
				"enabled": 1,
				"url": "https://example.invalid/hook",
				"secret": SECRET,
				"events": listed,
				"receives": receives,
			}
		).insert(ignore_permissions=True)

	def test_signature(self):
		body = '{"a":1}'
		header = events.sign(SECRET, body)
		self.assertTrue(events.verify(SECRET, body, header))
		self.assertFalse(events.verify("other", body, header))
		self.assertFalse(events.verify(SECRET, body + " ", header))
		# an old signature is refused, so a captured request cannot be replayed later
		old = events.sign(SECRET, body, int(time.time()) - 3600)
		self.assertFalse(events.verify(SECRET, body, old))
		self.assertFalse(events.verify(SECRET, body, None))

	def test_each_system_gets_what_it_wants(self):
		events.emit("student.created", {"student": "X"})
		self.assertEqual(frappe.get_all("Integration Event", pluck="endpoint"), [self.all.name])
		events.emit("results.published", {"mark_sheet": "Y"})
		got = frappe.get_all("Integration Event", filters={"event": "results.published"}, fields=["endpoint", "event_id", "payload"])
		self.assertEqual({g.endpoint for g in got}, {self.all.name, self.some.name})
		# one event_id across systems, so a system that hears it twice drops the repeat
		self.assertEqual(len({g.event_id for g in got}), 1)
		body = json.loads(got[0].payload)
		self.assertEqual((body["event"], body["version"], body["data"]), ("results.published", "1", {"mark_sheet": "Y"}))

	def test_retries_then_failed(self):
		(name,) = events.emit("student.created", {"student": "X"})
		with patch("requests.post", return_value=Answer(500)) as post:
			for _ in range(len(events.RETRY_MINUTES) + 1):
				events.deliver(name)
		ev = frappe.get_doc("Integration Event", name)
		self.assertEqual((ev.status, ev.attempts, ev.response_code), ("Failed", len(events.RETRY_MINUTES) + 1, 500))
		headers = post.call_args.kwargs["headers"]
		self.assertTrue(events.verify(SECRET, ev.payload, headers["X-EduCore-Signature"]))
		self.assertEqual(headers["X-EduCore-Event-Id"], ev.event_id)
		# ICT sends it again
		with patch("requests.post", return_value=Answer(204)):
			self.assertTrue(events.send_again(name))
		self.assertEqual(frappe.db.get_value("Integration Event", name, "status"), "Sent")

	def test_a_waiting_try_is_set(self):
		(name,) = events.emit("student.created", {"student": "X"})
		with patch("requests.post", return_value=Answer(503)):
			self.assertFalse(events.deliver(name))
		ev = frappe.get_doc("Integration Event", name)
		self.assertEqual(ev.status, "Pending")
		self.assertTrue(ev.next_try_on)

	def _marks_system(self):
		ep = self._endpoint("KodeBook", "", receives=1)
		ep.db_set("api_user", "Administrator")
		return ep

	def _event(self, student, course, event_id="ev-1", score=17, maximum=20):
		return json.dumps(
			{
				"event": "assessment.completed",
				"version": "1",
				"event_id": event_id,
				"data": {"student_id": student, "course_id": course, "assessment_id": "LAB-001", "score": score, "maximum_score": maximum},
			}
		)

	def _class(self):
		for g in frappe.get_all("Student Group", filters={"group_based_on": "Course", "disabled": 0}, fields=["name", "course"], limit=50):
			students = frappe.get_all("Student Group Student", filters={"parent": g.name, "active": 1}, pluck="student")
			if g.course and students:
				return g, students
		self.skipTest("no class with students in the demo data")

	def test_marks_come_in_once_and_scale(self):
		self._marks_system()
		group, students = self._class()
		body = self._event(students[0], group.course)
		out = events.receive(body, events.sign(SECRET, body), "Administrator")
		self.assertTrue(out["result"])
		# a repeat is acknowledged and not taken twice
		self.assertTrue(events.receive(body, events.sign(SECRET, body), "Administrator")["duplicate"])
		self.assertEqual(frappe.db.count("External Result"), 1)
		got = events.scores_for(group.name, "LAB-001", 50)
		self.assertEqual(got["scores"], {students[0]: 42.5})
		self.assertEqual(got["not_graded"], len(students) - 1)

	def test_unsigned_or_unknown_is_refused(self):
		self._marks_system()
		group, students = self._class()
		body = self._event(students[0], group.course)
		with self.assertRaises(frappe.AuthenticationError):
			events.receive(body, events.sign("wrong", body), "Administrator")
		with self.assertRaises(frappe.PermissionError):
			events.receive(body, events.sign(SECRET, body), "Guest")
		bad = self._event(students[0], group.course, event_id="ev-2", score=30)
		with self.assertRaises(frappe.ValidationError):
			events.receive(bad, events.sign(SECRET, bad), "Administrator")
		self.assertEqual(frappe.db.count("External Result"), 0)


class TestKodeBook(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		for doctype in ("External Result", "Integration Event", "Integration Endpoint"):
			frappe.db.delete(doctype)
		self.kb = frappe.get_doc(
			{
				"doctype": "Integration Endpoint",
				"endpoint_name": "KodeBook",
				"kind": "KodeBook",
				"enabled": 1,
				"receives": 1,
				"kodebook_url": "https://kodebook.example.invalid",
				"kodebook_key": "kb_test_key",
				"webhook_secret": SECRET,
			}
		).insert(ignore_permissions=True)

	def test_webhook_signature(self):
		from educore.learning import kodebook

		body = '{"event":"ping"}'
		import hashlib
		import hmac

		good = "sha256=" + hmac.new(SECRET.encode(), body.encode(), hashlib.sha256).hexdigest()
		self.assertEqual(kodebook.webhook(self.kb.name, body, good), {"ok": True})
		with self.assertRaises(frappe.AuthenticationError):
			kodebook.webhook(self.kb.name, body, "sha256=00")
		with self.assertRaises(frappe.AuthenticationError):
			kodebook.webhook("No such system", body, good)

	def test_released_grades_kept_and_updated(self):
		from educore.learning import kodebook

		group = None
		for g in frappe.get_all("Student Group", filters={"group_based_on": "Course", "disabled": 0}, fields=["name", "course"], limit=50):
			students = frappe.get_all("Student Group Student", filters={"parent": g.name, "active": 1}, pluck="student")
			if g.course and students:
				group, student = g, students[0]
				break
		if not group:
			self.skipTest("no class with students in the demo data")

		def page(final, practical):
			return {
				"data": [
					{"courseId": "c-1", "courseCode": group.course, "studentId": "s-1", "studentNumber": student, "final": final, "termName": "2027 S1",
					 "categories": [{"category": "Practical", "percent": practical}, {"category": "Test", "percent": None}]},
					{"courseId": "c-1", "courseCode": "NOT-A-COURSE", "studentId": "s-2", "studentNumber": student, "final": 50, "categories": []},
				],
				"page": 1, "pageSize": 200, "total": 2,
			}

		with patch("educore.learning.kodebook._get", return_value=page(70, 80)):
			self.assertEqual(kodebook.fetch(self.kb.name), {"new": 1, "changed": 0, "skipped": 1})
		self.assertEqual(frappe.db.count("External Result"), 2)
		self.assertEqual(events.scores_for(group.name, "Practical", 20)["scores"], {student: 16.0})
		# released again with a corrected mark: updated, not doubled
		with patch("educore.learning.kodebook._get", return_value=page(70, 90)):
			self.assertEqual(kodebook.fetch(self.kb.name)["changed"], 1)
		self.assertEqual(frappe.db.count("External Result"), 2)
		self.assertEqual(events.scores_for(group.name, "Practical", 20)["scores"], {student: 18.0})
		self.assertEqual(events.scores_for(group.name, "final", 100)["scores"], {student: 70.0})
