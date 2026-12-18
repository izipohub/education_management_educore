"""Post requests from heads of department and the shortlisting panel's scores (educore.staff.recruitment)"""

import frappe

from educore.staff import recruitment as r


def _parse(value):
	return frappe.parse_json(value) if isinstance(value, str) else value


@frappe.whitelist(methods=["GET"])
def overview() -> dict:
	return r.overview()


@frappe.whitelist(methods=["GET"])
def shortfall(department: str) -> dict:
	if department not in r.departments_of():
		frappe.throw(frappe._("You see the workload of your own department"), frappe.PermissionError)
	return r.shortfall(department)


@frappe.whitelist(methods=["POST"])
def save(data: dict | str, name: str | None = None) -> dict:
	return r.describe(r.save_draft(_parse(data), name))


@frappe.whitelist(methods=["POST"])
def send(name: str) -> dict:
	return r.send(name)


@frappe.whitelist(methods=["POST"])
def withdraw(name: str) -> dict:
	r.withdraw(name)
	return {"ok": True}


@frappe.whitelist(methods=["POST"])
def support(name: str, note: str = "") -> dict:
	return r.support(name, note)


@frappe.whitelist(methods=["POST"])
def approve(name: str, note: str = "") -> dict:
	return r.approve(name, note)


@frappe.whitelist(methods=["POST"])
def decline(name: str, reason: str) -> dict:
	return r.decline(name, reason)


@frappe.whitelist(methods=["POST"])
def set_panel(name: str, panel: list | str) -> dict:
	return r.set_panel(name, _parse(panel))


@frappe.whitelist(methods=["POST"])
def link_vacancy(name: str, job_opening: str) -> dict:
	return r.link_vacancy(name, job_opening)


@frappe.whitelist(methods=["GET"])
def panel(name: str) -> dict:
	return r.panel(name)


@frappe.whitelist(methods=["POST"])
def score(name: str, job_applicant: str, scores: dict | str, recommendation: str, comment: str = "") -> dict:
	return r.score(name, job_applicant, _parse(scores), recommendation, comment)


@frappe.whitelist(methods=["GET"])
def staff(query: str = "") -> list[dict]:
	return r.staff(query)
