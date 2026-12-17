import frappe
from frappe import _
from frappe.model.document import Document


class Residence(Document):
	def validate(self):
		"""Saved only by EduCore's own functions (educore.facilities.residences), which set the flag; not through Frappe's REST API, which
		every signed-in user can call."""
		if not self.flags.educore_write:
			frappe.throw(_("Residences are kept on EduCore's residences screen"), frappe.PermissionError)
