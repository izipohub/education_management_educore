"""Academic misconduct: suspected cheating or plagiarism in an assessment, decided by the faculty
(educore.academics.integrity)"""

import frappe
from frappe import _

from educore.academics import integrity


@frappe.whitelist(methods=["GET"])
def overview(tab: str = "all") -> dict:
	if tab not in ("all", "decide", "apply"):
		tab = "all"
	return {
		"cases": integrity.cases(tab),
		"to_decide": integrity.to_decide(),
		"to_apply": integrity.to_apply(),
		"is_exams_officer": integrity._has(integrity.EXAMS),
		"kinds": list(integrity.KINDS),
		"sanctions": integrity.sanctions(),
	}


@frappe.whitelist(methods=["GET"])
def case(name: str) -> dict:
	doc = integrity._case(name)
	if not integrity.can_see(doc):
		frappe.throw(_("This case is not yours to see"), frappe.PermissionError)
	return integrity.describe(doc)


@frappe.whitelist(methods=["GET"])
def classes() -> list:
	return integrity.classes_to_report()


@frappe.whitelist(methods=["GET"])
def students(student_group: str) -> list:
	return integrity.class_students(student_group)


@frappe.whitelist(methods=["POST"])
def report(student: str, student_group: str, assessment: str, kind: str, description: str, incident_date: str) -> dict:
	return integrity.describe(integrity.report(student, student_group, assessment, kind, description, incident_date))


@frappe.whitelist(methods=["POST"])
def investigate(name: str, note: str | None = None, student_response: str | None = None) -> dict:
	return integrity.describe(integrity.investigate(name, note, student_response))


@frappe.whitelist(methods=["POST"])
def decide(name: str, finding: str, reasons: str, sanction: str | None = None) -> dict:
	return integrity.describe(integrity.decide(name, finding, sanction, reasons))


@frappe.whitelist(methods=["POST"])
def mark_applied(name: str, note: str) -> dict:
	return integrity.describe(integrity.mark_applied(name, note))


@frappe.whitelist(methods=["POST"])
def raise_amendment(name: str) -> dict:
	return integrity.describe(integrity.raise_amendment(name))
