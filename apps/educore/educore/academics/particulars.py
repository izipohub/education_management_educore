"""The Registry corrects a student's particulars: name, date of birth, gender and identity number.

A student changes their own contact details (educore.academics.contact_details); who they are is the Registry's to
correct, and only with the document it rests on (a birth certificate, identity document, marriage certificate or court
order). Each correction is kept as a Particulars Correction with the reason, the document and every value before and
after, so the record's history and the auditor can see what changed and why. The student is told. Transcripts and
certificates issued before the correction still carry the old particulars: the correction lists them, so the Registry
can reissue them.

Corrected by the Registry Officer or the Registrar, within their campus scope (the student's own write permission).
"""

import os

import frappe
from frappe import _
from frappe.utils import getdate, now_datetime, nowdate

DOCTYPE = "Particulars Correction"
CORRECT_ROLES = ("Registrar", "Registry Officer")
#: the particulars the Registry corrects, and what they are called
FIELDS = {
	"first_name": _("First name"),
	"middle_name": _("Middle name"),
	"last_name": _("Last name"),
	"date_of_birth": _("Date of birth"),
	"gender": _("Gender"),
	"educore_national_id": _("National ID number"),
	"educore_passport_number": _("Passport number"),
}
REQUIRED = ("first_name", "last_name")
ALLOWED_FILE_TYPES = (".pdf", ".jpg", ".jpeg", ".png")
MAX_FILE_MB = 5


def can_correct(user: str | None = None) -> bool:
	return bool(set(frappe.get_roles(user)) & set(CORRECT_ROLES))


def current(student: str) -> dict:
	values = frappe.db.get_value("Student", student, list(FIELDS), as_dict=True) or {}
	return {k: str(values.get(k)) if values.get(k) is not None else "" for k in FIELDS}


def _clean(changes: dict) -> dict:
	out = {}
	for field, value in (changes or {}).items():
		if field not in FIELDS:
			frappe.throw(_("{0} is not corrected here").format(field))
		out[field] = (str(value) if value is not None else "").strip()
	for field in REQUIRED:
		if field in out and not out[field]:
			frappe.throw(_("{0} is required").format(FIELDS[field]))
	if out.get("date_of_birth"):
		try:
			born = getdate(out["date_of_birth"])
		except Exception:
			frappe.throw(_("{0} is not a date").format(out["date_of_birth"]))
		if born >= getdate(nowdate()):
			frappe.throw(_("The date of birth must be in the past"))
		out["date_of_birth"] = str(born)
	if out.get("gender") and not frappe.db.exists("Gender", out["gender"]):
		frappe.throw(_("Choose the gender from the list"))
	return out


def _check_file(upload: tuple[bytes, str] | None):
	if not upload:
		frappe.throw(_("Attach the document the correction rests on"))
	content, filename = upload
	if os.path.splitext(filename or "")[1].lower() not in ALLOWED_FILE_TYPES:
		frappe.throw(_("The document must be a PDF, JPG or PNG"))
	if not content:
		frappe.throw(_("The file is empty"))
	if len(content) > MAX_FILE_MB * 1024 * 1024:
		frappe.throw(_("The file is larger than {0} MB").format(MAX_FILE_MB))


def issued_documents(student: str) -> list[str]:
	"""Transcripts and certificates already issued, which carry the particulars as they were"""
	out = []
	for t in frappe.get_all(
		"Transcript Request", filters={"student": student, "status": "Issued"}, fields=["name", "modified"], order_by="modified desc"
	):
		out.append(_("Transcript {0}, issued {1}").format(t.name, frappe.utils.formatdate(t.modified)))
	completed = frappe.db.get_value("Student", student, "educore_completed_on") if frappe.get_meta("Student").has_field("educore_completed_on") else None
	if completed:
		out.append(_("Award certificate (programme completed {0})").format(frappe.utils.formatdate(completed)))
	return out


def correct(student: str, changes: dict, reason: str, upload: tuple[bytes, str] | None):
	"""Applies the correction to the student (and their login and fee account names); returns the correction"""
	if not can_correct():
		frappe.throw(_("Particulars are corrected by the Registry"), frappe.PermissionError)
	doc = frappe.get_doc("Student", student)
	doc.check_permission("write")  # campus scope
	reason = (reason or "").strip()
	if not reason:
		frappe.throw(_("Give the reason for the correction"))
	new = _clean(changes)
	old = current(student)
	changed = {k: v for k, v in new.items() if old.get(k, "") != v}
	if not changed:
		frappe.throw(_("Nothing is different from the record"))
	_check_file(upload)

	correction = frappe.get_doc(
		{
			"doctype": DOCTYPE,
			"student": student,
			"student_name": doc.student_name,
			"campus": doc.get("campus"),
			"reason": reason,
			"corrected_by": frappe.session.user,
			"corrected_on": now_datetime(),
			"reissue": "\n".join(issued_documents(student)),
			"changes": [{"field": k, "label": FIELDS[k], "before": old.get(k, ""), "after": v} for k, v in changed.items()],
		}
	)
	correction.flags.educore_write = True
	correction.insert(ignore_permissions=True)
	content, filename = upload
	file = frappe.get_doc(
		{
			"doctype": "File",
			"file_name": f"{correction.name}{os.path.splitext(filename)[1].lower()}",
			"attached_to_doctype": DOCTYPE,
			"attached_to_name": correction.name,
			"is_private": 1,
			"content": content,
		}
	).insert(ignore_permissions=True)
	correction.db_set("document", file.file_url, update_modified=False)

	# the student, with the officer's own rights (identity numbers are a confidential level the Registry writes)
	for field, value in changed.items():
		doc.set(field, value or None)
	doc.save()
	correction.db_set("student_name", doc.student_name, update_modified=False)
	_follow_name(doc, changed)
	doc.add_comment("Info", _("Particulars corrected ({0}): {1}").format(correction.name, ", ".join(FIELDS[k] for k in changed)))

	from educore.academics import notify

	notify.send(
		student,
		"particulars_corrected",
		correction,
		changes="; ".join(f"{FIELDS[k]}: {v or _('removed')}" for k, v in changed.items()),
	)
	return correction


def _follow_name(student, changed: dict):
	"""The student's login and fee account carry their name: they follow a corrected name"""
	if not set(changed) & {"first_name", "middle_name", "last_name"}:
		return
	if student.user and frappe.db.exists("User", student.user):
		frappe.db.set_value(
			"User",
			student.user,
			{"first_name": student.first_name, "middle_name": student.middle_name, "last_name": student.last_name, "full_name": student.student_name},
		)
	customer = student.get("customer")
	if customer and frappe.db.exists("Customer", customer):
		frappe.db.set_value("Customer", customer, "customer_name", student.student_name)


def history(student: str) -> list[dict]:
	rows = frappe.get_all(
		DOCTYPE,
		filters={"student": student},
		fields=["name", "reason", "corrected_by", "corrected_on", "reissue", "document"],
		order_by="corrected_on desc",
	)
	for row in rows:
		row["changes"] = frappe.get_all(
			"Particulars Correction Change", filters={"parent": row.name, "parenttype": DOCTYPE}, fields=["label", "before", "after"], order_by="idx asc"
		)
		row["corrected_by_name"] = frappe.utils.get_fullname(row.corrected_by)
		row["has_document"] = bool(row.pop("document"))
	return rows
