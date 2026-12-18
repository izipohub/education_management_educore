import frappe
from frappe import _
from frappe.model.document import Document


class PaymentArrangement(Document):
	def validate(self):
		"""Saved only by EduCore's own functions (educore.finance.corrections), which set the flag; not through Frappe's REST API, which
		every signed-in user can call."""
		if not self.flags.educore_write:
			frappe.throw(_("Use EduCore's fees office screens"), frappe.PermissionError)
