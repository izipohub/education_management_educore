"""A staff member's own details (educore.api.v1.my_hr).

- Contact details (phone, personal email, addresses, emergency contact) change at once.
- A bank account, an ID number or a new qualification is a request HR verifies first, with a supporting document;
  then it is written to the staff record. HR never verifies their own.
"""

import json

import frappe
from frappe import _
from frappe.utils import cint, nowdate

REQUESTED, APPROVED, REJECTED, WITHDRAWN = "Requested", "Approved", "Rejected", "Withdrawn"
BANK, IDENTITY, QUALIFICATION = "Bank account", "Identity", "Qualification"

#: changed at once by the staff member
CONTACT = ("cell_number", "personal_email", "current_address", "permanent_address", "person_to_be_contacted", "emergency_phone_number", "relation")
#: kind: (fields of the request, the required ones)
KINDS = {
	BANK: (("bank_name", "bank_ac_no"), ("bank_name", "bank_ac_no")),
	IDENTITY: (("educore_national_id", "passport_number"), ()),
	QUALIFICATION: (("qualification", "school_univ", "level", "year_of_passing", "maj_opt_subj"), ("qualification", "school_univ", "year_of_passing")),
}
LEVELS = ("Under Graduate", "Graduate", "Post Graduate")


#: what HR verifies before it changes: the bank account payroll pays into, and identity numbers
VERIFIED_FIELDS = ("bank_name", "bank_ac_no", "iban", "educore_national_id", "passport_number")


def no_self_verified_changes(doc, method=None):
	"""Employee validate: nobody changes the bank account or identity numbers on their own staff record, whatever
	their role (an HR officer or payroll officer could otherwise redirect their own pay through Frappe's REST API).
	They ask for it on My details, and another member of HR verifies it (decide)."""
	if doc.is_new() or frappe.session.user == "Administrator" or doc.user_id != frappe.session.user:
		return
	changed = [f for f in VERIFIED_FIELDS if doc.meta.has_field(f) and doc.has_value_changed(f)]
	if changed:
		frappe.throw(
			_("Ask for a change to your own bank account or identity numbers on My details; another member of HR verifies it"),
			frappe.PermissionError,
		)


def save_contact(employee: str, values: dict):
	doc = frappe.get_doc("Employee", employee)
	for field in CONTACT:
		if field in values:
			doc.set(field, (values.get(field) or "").strip() or None)
	if doc.personal_email:
		frappe.utils.validate_email_address(doc.personal_email, throw=True)
	doc.flags.ignore_permissions = True
	doc.save()
	return doc


def request(employee: str, kind: str, values: dict, upload: tuple[bytes, str] | None = None):
	"""A change for HR to verify; upload: (content, filename) of the supporting document"""
	from educore.academics.service_requests import _check_file

	if kind not in KINDS:
		frappe.throw(_("Choose what to change"))
	fields, required = KINDS[kind]
	changes = {f: (str(values.get(f)).strip() if values.get(f) not in (None, "") else None) for f in fields}
	missing = [f for f in required if not changes.get(f)]
	if missing or not any(changes.values()):
		frappe.throw(_("Fill in the new details"))
	if kind == QUALIFICATION:
		if changes.get("level") and changes["level"] not in LEVELS:
			frappe.throw(_("Choose the level from the list"))
		year = cint(changes.get("year_of_passing"))
		if not 1950 <= year <= frappe.utils.getdate().year:
			frappe.throw(_("Give the year the qualification was awarded"))
	if kind in (BANK, QUALIFICATION) and not upload:
		frappe.throw(_("Attach the supporting document: a bank letter or the certificate"))
	if frappe.db.exists("Staff Detail Change", {"employee": employee, "kind": kind, "status": REQUESTED}) and kind != QUALIFICATION:
		frappe.throw(_("A change of this kind is already waiting for HR"))
	_check_file(upload)
	doc = frappe.get_doc(
		{
			"doctype": "Staff Detail Change",
			"employee": employee,
			"kind": kind,
			"changes": json.dumps(changes),
			"status": REQUESTED,
			"requested_by": frappe.session.user,
			"requested_on": nowdate(),
		}
	)
	doc.insert(ignore_permissions=True)
	if upload:
		doc.db_set("document", _file(upload, doc.name))
	return doc


def _file(upload: tuple[bytes, str], name: str, doctype: str = "Staff Detail Change") -> str:
	import os

	content, filename = upload
	return frappe.get_doc(
		{
			"doctype": "File",
			"file_name": f"{name}-{frappe.generate_hash(length=6)}{os.path.splitext(filename or '')[1].lower()}",
			"attached_to_doctype": doctype,
			"attached_to_name": name,
			"is_private": 1,
			"content": content,
		}
	).insert(ignore_permissions=True).file_url


def withdraw(name: str, employee: str):
	doc = frappe.get_doc("Staff Detail Change", name)
	if doc.employee != employee or doc.status != REQUESTED:
		frappe.throw(_("Only your own change still waiting for HR can be withdrawn"))
	doc.db_set("status", WITHDRAWN)
	return doc


def decide(name: str, approve: bool, note: str | None = None):
	from educore.staff import leave, notify

	if not leave.is_hr():
		frappe.throw(_("HR verifies changes to staff details"), frappe.PermissionError)
	doc = frappe.get_doc("Staff Detail Change", name)
	if doc.status != REQUESTED:
		frappe.throw(_("This change is {0} already").format(doc.status.lower()))
	if frappe.db.get_value("Employee", doc.employee, "user_id") == frappe.session.user:
		frappe.throw(_("Another member of HR verifies your own details"), frappe.PermissionError)
	note = (note or "").strip()
	if not approve and not note:
		frappe.throw(_("Say why the change is not made"))
	if approve:
		changes = json.loads(doc.changes)
		employee = frappe.get_doc("Employee", doc.employee)
		if doc.kind == QUALIFICATION:
			employee.append("education", {k: v for k, v in changes.items() if v is not None})
		else:
			for field, value in changes.items():
				if value is not None:
					employee.set(field, value)
		employee.flags.ignore_permissions = True
		employee.save()
	doc.status = APPROVED if approve else REJECTED
	doc.decided_by = frappe.session.user
	doc.decided_on = nowdate()
	doc.decision_note = note or None
	doc.save(ignore_permissions=True)
	notify.change_decided(doc)
	return doc
