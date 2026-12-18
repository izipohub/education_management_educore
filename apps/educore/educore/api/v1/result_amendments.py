"""Changes to published results (educore.academics.amendments): raised by the class's lecturer or the examinations
office, recommended by the department (a moderator who does not teach the class), approved on the examination
board's decision by the holder of the "result_amendment" approval (the Registrar by default). Nobody decides a
change they raised or recommended."""

import frappe
from frappe import _

from educore.academics import amendments
from educore.access import approvals
from educore.api.v1.examinations import EXAM_ROLES, MODERATION, RESULTS, _has, _in_scope, _sheet, _teaches

AMENDMENT = "result_amendment"


def _can_raise(group: str) -> bool:
	return _teaches(group) or ((_has(EXAM_ROLES) or approvals.can(RESULTS)) and _in_scope(group))


def _can_recommend(doc) -> bool:
	return (
		doc.status == amendments.REQUESTED
		and approvals.can(MODERATION)
		and _in_scope(doc.student_group)
		and not _teaches(doc.student_group)
		and doc.requested_by != frappe.session.user
	)


def _can_decide(doc) -> bool:
	return (
		doc.status == amendments.RECOMMENDED
		and approvals.can(AMENDMENT)
		and _in_scope(doc.student_group)
		and frappe.session.user not in (doc.requested_by, doc.recommended_by)
	)


def _row(doc) -> dict:
	return {**amendments.out(doc), "can_recommend": _can_recommend(doc), "can_decide": _can_decide(doc)}


def _published(group: str):
	doc = _sheet(group)
	if not doc or doc.status != "Published":
		frappe.throw(_("The results of this class are not published"))
	return doc


@frappe.whitelist(methods=["GET"])
def of_class(group: str) -> dict:
	"""The changes to a class's published results, and what this person may do with them"""
	if not (_can_raise(group) or _in_scope(group) and (approvals.can(MODERATION) or approvals.can(AMENDMENT))):
		frappe.throw(_("Not permitted"), frappe.PermissionError)
	sheet = _sheet(group)
	rows = frappe.get_all("Result Amendment", filters={"student_group": group}, pluck="name", order_by="creation desc")
	return {
		"amendments": [_row(frappe.get_doc("Result Amendment", n)) for n in rows],
		"can_raise": bool(sheet and sheet.status == "Published") and _can_raise(group),
		"sittings": {e.student: amendments.sittings_of(e) for e in sheet.entries} if sheet and sheet.status == "Published" else {},
	}


@frappe.whitelist(methods=["GET"])
def waiting() -> list[dict]:
	"""The changes waiting for this person: to recommend (department) or to approve (examination board)"""
	rows = frappe.get_all("Result Amendment", filters={"status": ("in", amendments.OPEN)}, pluck="name", order_by="creation asc")
	out = []
	for name in rows:
		doc = frappe.get_doc("Result Amendment", name)
		if _can_recommend(doc) or _can_decide(doc):
			out.append({**_row(doc), "group": doc.student_group, "course": doc.course})
	return out


@frappe.whitelist(methods=["POST"])
def raise_amendment(
	group: str, student: str, kind: str, reason: str, sitting: str | None = None, ca_mark=None, exam_mark=None, service_request: str | None = None
) -> dict:
	if not _can_raise(group):
		frappe.throw(_("Changes to results are raised by the class's lecturer or the examinations office"), frappe.PermissionError)
	sheet = _published(group)
	doc = amendments.request(sheet, student, kind, sitting or amendments.MAIN, reason, ca_mark, exam_mark, service_request)
	sheet.add_comment("Workflow", _("{0} of {1}'s result raised: {2}").format(_(kind), doc.student_name, doc.reason))
	return of_class(group)


def _amendment(name: str):
	doc = frappe.get_doc("Result Amendment", name)
	if not _in_scope(doc.student_group):
		frappe.throw(_("This class is not in your department, faculty or campus"), frappe.PermissionError)
	return doc


@frappe.whitelist(methods=["POST"])
def recommend(name: str, ca_mark=None, exam_mark=None, note: str | None = None) -> dict:
	doc = _amendment(name)
	if not _can_recommend(doc):
		frappe.throw(_("The department recommends a change, never on a class its moderator teaches or one they raised"), frappe.PermissionError)
	amendments.recommend(doc, _published(doc.student_group), ca_mark, exam_mark, note)
	return of_class(doc.student_group)


@frappe.whitelist(methods=["POST"])
def reject(name: str, note: str) -> dict:
	doc = _amendment(name)
	if not (_can_recommend(doc) or _can_decide(doc)):
		frappe.throw(_("Not permitted"), frappe.PermissionError)
	amendments.reject(doc, note)
	return of_class(doc.student_group)


@frappe.whitelist(methods=["POST"])
def approve(name: str, board_reference: str, note: str | None = None) -> dict:
	doc = _amendment(name)
	if not _can_decide(doc):
		frappe.throw(_("The examination board's decision is recorded by someone who neither raised nor recommended the change"), frappe.PermissionError)
	amendments.approve(doc, _published(doc.student_group), board_reference, note)
	return of_class(doc.student_group)
