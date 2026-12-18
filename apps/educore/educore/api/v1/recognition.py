"""Results recognised without a class mark sheet (educore.academics.recognition): exemptions and credit transfers,
requested by the registry, a faculty office or the examinations office and approved by the holder of the
"recognition" approval (the Registrar by default), who does not approve their own request; and the earlier results
the Registrar loads when the university starts on EduCore."""

import frappe
from frappe import _

from educore.academics import recognition
from educore.access import approvals

#: who requests an exemption or credit transfer, and sees a student's recognised results
REQUEST_ROLES = ("Registrar", "Registry Officer", "Faculty Officer", "Examinations Officer", "Dean", "Head of Department")


def _has(roles) -> bool:
	return bool(set(frappe.get_roles()) & set(roles))


def _student(student: str):
	doc = frappe.get_doc("Student", student)
	doc.check_permission("read")
	return doc


def _can_decide(doc) -> bool:
	return doc.status == recognition.REQUESTED and approvals.can(recognition.APPROVAL) and doc.requested_by != frappe.session.user


def _row(doc) -> dict:
	return {**recognition.out(doc), "can_decide": _can_decide(doc)}


@frappe.whitelist(methods=["GET"])
def of_student(student: str) -> dict:
	if not (_has(REQUEST_ROLES) or approvals.can(recognition.APPROVAL)):
		frappe.throw(_("Not permitted"), frappe.PermissionError)
	_student(student)
	names = frappe.get_all(recognition.DOCTYPE, filters={"student": student}, pluck="name", order_by="creation desc")
	return {
		"rows": [_row(frappe.get_doc(recognition.DOCTYPE, n)) for n in names],
		"can_request": _has(REQUEST_ROLES),
		"courses": frappe.get_all("Course", fields=["name", "educore_course_code as code"], order_by="name asc", limit=0),
	}


@frappe.whitelist(methods=["GET"])
def waiting() -> list[dict]:
	"""Exemptions and credit transfers waiting for this person's approval"""
	if not approvals.can(recognition.APPROVAL):
		return []
	names = frappe.get_all(recognition.DOCTYPE, filters={"status": recognition.REQUESTED}, pluck="name", order_by="creation asc")
	rows = [frappe.get_doc(recognition.DOCTYPE, n) for n in names]
	return [_row(d) for d in rows if frappe.has_permission("Student", "read", d.student)]


@frappe.whitelist(methods=["POST"])
def request(student: str, course: str, kind: str, reason: str, from_institution: str | None = None, from_module: str | None = None, from_year: str | None = None) -> dict:
	if not _has(REQUEST_ROLES):
		frappe.throw(_("Exemptions and credit transfers are requested by the registry, the faculty or the examinations office"), frappe.PermissionError)
	_student(student)
	recognition.request(
		{"student": student, "course": course, "kind": kind, "reason": reason, "from_institution": from_institution, "from_module": from_module, "from_year": from_year}
	)
	return of_student(student)


def _decided(name: str):
	doc = frappe.get_doc(recognition.DOCTYPE, name)
	approvals.require(recognition.APPROVAL)
	_student(doc.student)
	if doc.requested_by == frappe.session.user:
		frappe.throw(_("Someone else decides what you requested"), frappe.PermissionError)
	return doc


@frappe.whitelist(methods=["POST"])
def approve(name: str, board_reference: str, note: str | None = None) -> dict:
	doc = _decided(name)
	recognition.approve(doc, board_reference, note)
	return of_student(doc.student)


@frappe.whitelist(methods=["POST"])
def reject(name: str, note: str) -> dict:
	doc = _decided(name)
	recognition.reject(doc, note)
	return of_student(doc.student)


@frappe.whitelist(methods=["POST"])
def import_history(rows: list | str, reference: str) -> dict:
	"""Earlier results, loaded all together or not at all"""
	approvals.require(recognition.APPROVAL, _("Earlier results are loaded by the Registrar"))
	rows = frappe.parse_json(rows) if isinstance(rows, str) else rows
	if not rows:
		frappe.throw(_("No results to load"))
	if len(rows) > 20000:
		frappe.throw(_("Load at most 20 000 results at a time"))
	return recognition.import_history(rows, reference)
