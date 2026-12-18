import frappe
from frappe import _
from frappe.model.document import Document


class BursaryApplication(Document):
	def validate(self):
		"""Saved only by EduCore's own functions (educore.finance.bursaries), which set the flag; not through Frappe's REST API, which
		every signed-in user can call."""
		if not self.flags.educore_write:
			frappe.throw(_("Bursaries are changed on the Bursaries screen"), frappe.PermissionError)
