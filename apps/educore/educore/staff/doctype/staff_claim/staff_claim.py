import frappe
from frappe import _
from frappe.model.document import Document


class StaffClaim(Document):
	def validate(self):
		"""Saved only by EduCore's own functions (educore.staff.claims), which set the flag; not through Frappe's REST API, which
		every signed-in user can call."""
		if not self.flags.educore_write:
			frappe.throw(_("Claims are changed on the Claims screen"), frappe.PermissionError)
