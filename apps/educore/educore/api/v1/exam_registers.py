"""Sitting registers: the attendance and incident sheet for each examination paper (educore.academics.integrity),
kept by its invigilators and the campus's Examinations Officer"""

import frappe

from educore.academics import integrity


@frappe.whitelist(methods=["GET"])
def overview() -> dict:
	return {
		**integrity.papers_to_register(),
		"is_exams_officer": integrity._has(integrity.EXAMS),
		"attendance": list(integrity.ATTENDANCE),
		"incidents": list(integrity.INCIDENTS),
		"suspected_of": list(integrity.EXAM_KINDS),
	}


@frappe.whitelist(methods=["GET"])
def register(name: str) -> dict:
	doc = frappe.get_doc(integrity.REGISTER, name)
	if not integrity.can_file(frappe.get_doc("Examination Paper", doc.paper)):
		frappe.throw(frappe._("Only the paper's invigilators or the campus's Examinations Officer keep its register"), frappe.PermissionError)
	return integrity.describe_register(doc)


@frappe.whitelist(methods=["POST"])
def open_register(paper: str) -> dict:
	return integrity.describe_register(integrity.open_register(paper))


@frappe.whitelist(methods=["POST"])
def save(name: str, entries: list | str | None = None, incidents: list | str | None = None, remarks: str | None = None) -> dict:
	return integrity.describe_register(integrity.save_register(name, entries, incidents, remarks))


@frappe.whitelist(methods=["POST"])
def file(name: str) -> dict:
	out = integrity.file_register(name)
	return {**integrity.describe_register(out["register"]), "marked_absent": out["marked_absent"], "cases": out["cases"]}


@frappe.whitelist(methods=["POST"])
def reopen(name: str, note: str) -> dict:
	return integrity.describe_register(integrity.reopen_register(name, note))
