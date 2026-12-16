"""A student keeps their own contact details and next of kin up to date.

What a student changes themselves takes effect at once and is noted in their record's history: mobile and alternative
number, residential and postal address, and their next of kin. Their name, identity number and date of birth are the
Registry's to change, with the documents (a student asks through Student enquiries).
"""

import re

import frappe
from frappe import _

#: the student's own contact fields (Student) and what they are called
CONTACT = {
	"student_mobile_number": _("Mobile number"),
	"educore_alternative_phone": _("Alternative number"),
	"address_line_1": _("Residential address"),
	"address_line_2": _("Residential address (line 2)"),
	"city": _("Town or city"),
	"educore_postal_address": _("Postal address"),
}
#: the next of kin, as kept on the student (and on their Guardian)
KIN = {
	"educore_kin_name": _("Next of kin"),
	"educore_kin_relationship": _("Relationship"),
	"educore_kin_phone": _("Next of kin's phone"),
	"educore_kin_email": _("Next of kin's email"),
	"educore_kin_address": _("Next of kin's address"),
}
RELATIONSHIPS = ("Mother", "Father", "Guardian", "Spouse or partner", "Other")
PHONE = re.compile(r"^\+?[0-9 ()-]{7,20}$")
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def of(student: str) -> dict:
	values = frappe.db.get_value("Student", student, [*CONTACT, *KIN], as_dict=True) or {}
	return {"values": {k: values.get(k) or "" for k in (*CONTACT, *KIN)}, "relationships": list(RELATIONSHIPS)}


def _clean(values: dict) -> dict:
	out = {}
	for field in (*CONTACT, *KIN):
		if field in values:
			out[field] = (values.get(field) or "").strip()
	for field in ("student_mobile_number", "educore_alternative_phone", "educore_kin_phone"):
		if out.get(field) and not PHONE.match(out[field]):
			frappe.throw(_("{0} is not a phone number").format(out[field]))
	if out.get("educore_kin_email") and not EMAIL.match(out["educore_kin_email"]):
		frappe.throw(_("{0} is not an email address").format(out["educore_kin_email"]))
	if out.get("educore_kin_relationship") and out["educore_kin_relationship"] not in RELATIONSHIPS:
		frappe.throw(_("Choose the relationship from the list"))
	return out


def update(student: str, values: dict) -> list[str]:
	"""Saves what changed; returns what was changed, in words"""
	from educore.academics.students import GUARDIAN_RELATIONS

	new = _clean(values)
	old = frappe.db.get_value("Student", student, list(new), as_dict=True) or {}
	# a mobile number or next of kin on record may be changed, not removed
	if old.get("student_mobile_number") and "student_mobile_number" in new and not new["student_mobile_number"]:
		frappe.throw(_("A mobile number is required"))
	if old.get("educore_kin_name") and "educore_kin_name" in new and not new["educore_kin_name"]:
		frappe.throw(_("A next of kin is required"))
	changed = {k: v for k, v in new.items() if (old.get(k) or "") != v}
	if not changed:
		return []
	frappe.db.set_value("Student", student, changed)

	if set(changed) & set(KIN):
		doc = frappe.get_doc("Student", student)
		kin = {k: frappe.db.get_value("Student", student, k) for k in KIN}
		row = doc.guardians[0] if doc.guardians else None
		guardian = frappe.get_doc("Guardian", row.guardian) if row else frappe.new_doc("Guardian")
		guardian.update(
			{
				"guardian_name": kin["educore_kin_name"],
				"mobile_number": kin["educore_kin_phone"],
				"email_address": kin["educore_kin_email"],
				"work_address": kin["educore_kin_address"],
			}
		)
		guardian.save(ignore_permissions=True)
		relation = GUARDIAN_RELATIONS.get(kin["educore_kin_relationship"], "Others")
		if row:
			update = {"guardian_name": guardian.guardian_name, "relation": relation}
			if "educore_kin_name" in changed and row.get("educore_shares_records"):
				# another person: what the student shared with the last one is not shared with them
				update.update({"educore_shares_records": 0, "educore_shared_on": frappe.utils.now_datetime()})
			frappe.db.set_value(row.doctype, row.name, update)
		else:
			doc.append("guardians", {"guardian": guardian.name, "guardian_name": guardian.guardian_name, "relation": relation})
			doc.save(ignore_permissions=True)

	what = [str(label) for field, label in {**CONTACT, **KIN}.items() if field in changed]
	frappe.get_doc(
		{
			"doctype": "Comment",
			"comment_type": "Info",
			"reference_doctype": "Student",
			"reference_name": student,
			"comment_email": frappe.session.user,
			"content": _("Contact details updated by the student: {0}").format(", ".join(what)),
		}
	).insert(ignore_permissions=True)
	return what
