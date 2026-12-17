import frappe
from frappe import _
from frappe.model.document import Document


class StaffAccessRequest(Document):
	def validate(self):
		"""Saved only by EduCore's own functions (educore.staff.access), which set the flag; not through Frappe's REST API, which
		every signed-in user can call."""
		if not self.flags.educore_write:
			frappe.throw(_("Staff access is asked for and confirmed on EduCore's staff access screen"), frappe.PermissionError)
