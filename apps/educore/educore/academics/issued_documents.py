"""The register of documents the university issues: proofs of registration, academic records and award certificates.

Each document's QR code names its own entry in the register, so a scan confirms that document and what it says,
not only that the student exists. A forged certificate for a real student, a certificate the student reported lost
and was given again, or one the Registrar revoked no longer shows a green page. Student cards are kept the same way
in Student Card (educore.academics.cards).
"""

import frappe
from frappe import _
from frappe.utils import now_datetime

DOCTYPE = "Issued Document"
VALID, REPLACED, REVOKED = "Valid", "Replaced", "Revoked"
PROOF, RECORD, INTERIM, CERTIFICATE = "Proof of registration", "Academic record", "Interim academic record", "Award certificate"
#: a reprint of these replaces the earlier copy: there is one original
ONE_ORIGINAL = (CERTIFICATE,)
#: who revokes a document
REVOKE_ROLES = ("Registrar",)


def issue(document_type: str, student: str, reference: str | None, summary: str) -> str:
	"""Put a document in the register as it is printed, and answer its register number (what its QR names)"""
	doc = frappe.get_doc(
		{
			"doctype": DOCTYPE,
			"document_type": document_type,
			"student": student,
			"reference": reference,
			"summary": summary,
			"status": VALID,
			"issued_by": frappe.session.user,
			"issued_on": now_datetime(),
		}
	).insert(ignore_permissions=True)
	if document_type in ONE_ORIGINAL:
		for earlier in frappe.get_all(DOCTYPE, filters={"student": student, "document_type": document_type, "status": VALID, "name": ("!=", doc.name)}, pluck="name"):
			frappe.db.set_value(DOCTYPE, earlier, {"status": REPLACED, "replaced_by": doc.name})
	# documents are fetched with GET: keep the entry
	frappe.local.flags.commit = True
	return doc.name


def revoke(name: str, reason: str) -> None:
	if not set(frappe.get_roles()) & set(REVOKE_ROLES):
		frappe.throw(_("Only the Registrar revokes a document"), frappe.PermissionError)
	reason = (reason or "").strip()
	if not reason:
		frappe.throw(_("Say why the document is revoked"))
	doc = frappe.get_doc(DOCTYPE, name)
	frappe.get_doc("Student", doc.student).check_permission("read")
	if doc.status == REVOKED:
		frappe.throw(_("This document is revoked already"))
	doc.db_set({"status": REVOKED, "revoked_reason": reason, "revoked_by": frappe.session.user, "revoked_on": now_datetime()})


def for_student(student: str) -> list[dict]:
	return frappe.get_all(
		DOCTYPE,
		filters={"student": student},
		fields=["name", "document_type", "reference", "summary", "status", "issued_by", "issued_on", "replaced_by", "revoked_reason", "revoked_on"],
		order_by="issued_on desc",
	)


def still_true(entry) -> str | None:
	"""Why a document that is Valid in the register no longer holds, or None: the registration was cancelled,
	or the award was withdrawn or is under review"""
	if entry.document_type == PROOF and entry.reference:
		if frappe.db.get_value("Program Enrollment", entry.reference, "docstatus") != 1:
			return _("This registration has since been cancelled.")
	if entry.document_type in (CERTIFICATE, RECORD):
		completed, review = frappe.db.get_value("Student", entry.student, ["educore_completed_on", "educore_completion_review"]) or (None, None)
		if not completed:
			return _("The award on this document is no longer on the student's record.")
		if review:
			return _("The award on this document is under review.")
	return None
