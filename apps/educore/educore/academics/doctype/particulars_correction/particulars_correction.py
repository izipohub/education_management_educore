import frappe
from frappe import _
from frappe.model.document import Document


class ParticularsCorrection(Document):
	def validate(self):
		"""Saved only by EduCore's own functions (educore.academics.particulars.correct), which set the flag; not through Frappe's REST API, which
		every signed-in user can call."""
		if not self.flags.educore_write:
			frappe.throw(_("Particulars are corrected by the Registry on the student's record"), frappe.PermissionError)
