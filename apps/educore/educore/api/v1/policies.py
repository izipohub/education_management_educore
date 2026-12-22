"""The policy register (educore.institution.policies): staff read every policy, students and applicants (and the
applicant site) the ones marked for them; the Registrar's office and Quality Assurance keep it."""

import os

import frappe
from frappe import _
from frappe.utils import cint, nowdate

from educore.institution import policies as pol

CATEGORIES = (
	"Academic", "Student affairs", "Admissions", "Assessment and examinations", "Finance", "Human resources", "Governance",
	"Quality assurance", "Information and technology", "Other",
)
FIELDS = ("title", "code", "category", "owner_office", "approving_committee", "for_students", "acknowledged_by", "next_review", "summary")


def _require_keep():
	if not pol.can_keep():
		frappe.throw(_("The policy register is kept by the Registrar's office and Quality Assurance"), frappe.PermissionError)


def _policy(name: str):
	doc = frappe.get_doc("Institutional Policy", name)
	if not pol.readable(doc):
		frappe.throw(_("This policy is not available to you"), frappe.PermissionError)
	return doc


def _version(v) -> dict:
	return {
		"name": v.name,
		"version": v.version,
		"approved_on": str(v.approved_on) if v.approved_on else None,
		"effective_from": str(v.effective_from) if v.effective_from else None,
		"resolution": v.resolution,
		"resolution_reference": frappe.db.get_value("Committee Resolution", v.resolution, "reference") if v.resolution else None,
		"has_document": bool(v.document),
		"changes": v.changes,
		"corrections": v.get("corrections"),
	}


def _row(doc) -> dict:
	now = pol.current(doc)
	return {
		"name": doc.name,
		"title": doc.title,
		"code": doc.code,
		"category": doc.category,
		"owner_office": doc.owner_office,
		"approving_committee": doc.approving_committee,
		"status": doc.status,
		"for_students": bool(doc.for_students),
		"version": now.version if now else None,
		"effective_from": str(now.effective_from) if now and now.effective_from else None,
		"next_review": str(doc.next_review) if doc.next_review else None,
		"review": pol.review_state(doc.next_review, doc.status),
		"has_document": bool(now and now.document),
		# the only version is still to come: shown as "takes effect on", not as in force
		"not_yet_in_force": bool(now) and pol.in_force(doc) is None,
		"acknowledged_by": doc.get("acknowledged_by") or pol.NOBODY,
	}


@frappe.whitelist(allow_guest=True, methods=["GET"])
def policies() -> dict:
	"""The register: everything for staff; the active policies marked for students to everyone else"""
	keep = pol.can_keep()
	staff = bool(set(frappe.get_roles()) & {"University Staff"})
	filters = {} if staff else {"status": pol.ACTIVE, "for_students": 1}
	rows = [_row(frappe.get_doc("Institutional Policy", name)) for name in frappe.get_all("Institutional Policy", filters=filters, pluck="name", order_by="title asc")]
	return {
		"rows": rows,
		"categories": list(CATEGORIES),
		"can_edit": keep,
		"staff": staff,
		"notice_months": pol.notice_months(),
	}


@frappe.whitelist(allow_guest=True, methods=["GET"])
def policy(name: str) -> dict:
	doc = _policy(name)
	staff = bool(set(frappe.get_roles()) & {"University Staff"})
	return {
		**_row(doc),
		"summary": doc.summary,
		"withdrawn_on": str(doc.withdrawn_on) if doc.withdrawn_on else None,
		# students see the version in force only
		"versions": [_version(v) for v in sorted(doc.versions, key=lambda v: str(v.effective_from), reverse=True)] if staff else [_version(pol.current(doc))] if pol.current(doc) else [],
		"current": pol.current(doc).name if pol.current(doc) else None,
		"categories": list(CATEGORIES),
		"can_edit": pol.can_keep(),
		# who has accepted the version in force (where the policy asks for it): for those who keep the register
		"acceptance": pol.acceptance(doc) if pol.can_keep() else None,
	}


@frappe.whitelist(methods=["POST"])
def save_policy(name: str | None = None, **values) -> dict:
	"""A policy's details, new or changed (its versions are added one by one)"""
	_require_keep()
	doc = frappe.get_doc("Institutional Policy", name) if name else frappe.new_doc("Institutional Policy")
	for field in FIELDS:
		if field in values:
			value = values[field]
			if field == "for_students":
				value = 1 if frappe.parse_json(value) else 0
			elif isinstance(value, str):
				value = value.strip() or None
			doc.set(field, value)
	if doc.category not in CATEGORIES:
		frappe.throw(_("Choose the category from the list"))
	if doc.approving_committee and not frappe.db.exists("Committee", doc.approving_committee):
		frappe.throw(_("Choose the approving committee from the list"))
	doc.flags.ignore_permissions = True
	doc.save()
	return policy(doc.name)


def _upload() -> tuple[bytes, str] | None:
	upload = frappe.request.files.get("file") if frappe.request and frappe.request.files else None
	return (upload.stream.read(), upload.filename) if upload and upload.filename else None


def _store(policy_name: str, upload: tuple[bytes, str]) -> str:
	content, filename = upload
	extension = os.path.splitext(filename or "")[1].lower()
	if extension not in pol.DOCUMENT_TYPES:
		frappe.throw(_("Upload a PDF or Word document"))
	if not content:
		frappe.throw(_("The file is empty"))
	if len(content) > pol.MAX_DOCUMENT_MB * 1024 * 1024:
		frappe.throw(_("The file is larger than {0} MB").format(pol.MAX_DOCUMENT_MB))
	return frappe.get_doc(
		{
			"doctype": "File",
			"file_name": f"{policy_name}-{frappe.generate_hash(length=6)}{extension}",
			"attached_to_doctype": "Institutional Policy",
			"attached_to_name": policy_name,
			"is_private": 1,
			"content": content,
		}
	).insert(ignore_permissions=True).file_url


@frappe.whitelist(methods=["POST"])
def save_version(policy_name: str, version: str, effective_from: str, approved_on: str | None = None, resolution: str | None = None,
				 changes: str | None = None, row: str | None = None, editorial: str | None = None) -> dict:
	"""A version approved (multipart, with the document as "file"), or one corrected. An approved version's document
	is replaced only as an editorial correction (a typo, a broken link), with the earlier file kept and noted; a
	changed text is a new version, approved again"""
	_require_keep()
	doc = frappe.get_doc("Institutional Policy", policy_name)
	values = {
		"version": (version or "").strip(),
		"effective_from": effective_from or None,
		"approved_on": approved_on or None,
		"resolution": resolution or None,
		"changes": (changes or "").strip() or None,
	}
	if not values["effective_from"]:
		frappe.throw(_("Give the date the version takes effect"))
	if row:
		target = next((v for v in doc.versions if v.name == row), None)
		if not target:
			frappe.throw(_("{0} is not a version of {1}").format(row, policy_name))
		target.update(values)
	else:
		target = doc.append("versions", {**values, "recorded_by": frappe.session.user})
	upload = _upload()
	if upload and row and target.document:
		if not frappe.parse_json(editorial or "0"):
			frappe.throw(_("A changed document is a new version. To replace the file of an approved version, mark it an editorial correction."))
		note = _("{0}, {1}: document replaced as an editorial correction; earlier file {2}").format(nowdate(), frappe.session.user, target.document)
		target.corrections = "\n".join(filter(None, [target.get("corrections"), note]))
	if upload:
		target.document = _store(doc.name, upload)
	elif not row:
		frappe.throw(_("Attach the approved document"))
	doc.flags.ignore_permissions = True
	doc.save()
	return policy(policy_name)


@frappe.whitelist(methods=["POST"])
def set_status(policy_name: str, status: str) -> dict:
	"""Withdrawn (no longer in force; kept in the register), or in force again"""
	_require_keep()
	if status not in (pol.ACTIVE, pol.WITHDRAWN):
		frappe.throw(_("Choose Active or Withdrawn"))
	doc = frappe.get_doc("Institutional Policy", policy_name)
	doc.status = status
	doc.save(ignore_permissions=True)
	return policy(policy_name)


@frappe.whitelist(allow_guest=True, methods=["GET"])
def document(policy_name: str, row: str | None = None):
	"""A version's document (the one in force when no row is given)"""
	doc = _policy(policy_name)
	staff = bool(set(frappe.get_roles()) & {"University Staff"})
	version = next((v for v in doc.versions if v.name == row), None) if row and staff else pol.current(doc)
	if not version or not version.document:
		frappe.throw(_("No document"), frappe.DoesNotExistError)
	file = frappe.get_doc("File", {"file_url": version.document})
	frappe.local.response.filename = f"{doc.code or doc.name} {doc.title} v{version.version}{os.path.splitext(file.file_name)[1]}"
	frappe.local.response.filecontent = file.get_content()
	frappe.local.response.type = "download"


@frappe.whitelist(methods=["GET"])
def get_settings() -> dict:
	if not set(frappe.get_roles()) & {"University Staff"}:
		frappe.throw(_("Not permitted"), frappe.PermissionError)
	return {"notice_months": pol.notice_months(), "can_edit": pol.can_keep()}


@frappe.whitelist(methods=["POST"])
def save_settings(notice_months: int | str) -> dict:
	_require_keep()
	months = cint(notice_months)
	if not 0 <= months <= 24:
		frappe.throw(_("Give between 0 and 24 months"))
	frappe.db.set_single_value("Institution Settings", "policy_review_notice_months", months)
	return get_settings()


@frappe.whitelist(methods=["GET"])
def to_accept() -> dict:
	"""The policies the signed-in person is asked to accept (shown when they sign in)"""
	return {"rows": pol.to_accept()}


@frappe.whitelist(methods=["POST"])
def accept(policy_name: str) -> dict:
	pol.accept(policy_name)
	return {"rows": pol.to_accept()}
