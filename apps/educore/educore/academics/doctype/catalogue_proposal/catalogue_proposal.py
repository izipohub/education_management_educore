import frappe
from frappe import _
from frappe.model.document import Document


class CatalogueProposal(Document):
	def validate(self):
		"""Saved only by EduCore's own functions (educore.academics.catalogue_setup), which set the flag; not through Frappe's REST API, which
		every signed-in user can call."""
		if not self.flags.educore_write:
			frappe.throw(_("Course and programme proposals are made in EduCore's catalogue screen"), frappe.PermissionError)
