import frappe
from frappe import _
from frappe.model.document import Document


class SponsorRemittance(Document):
	def validate(self):
		"""Saved only by EduCore's own function (educore.finance.remittance.record), which sets the money against the
		invoices first; not through Frappe's REST API. A remittance is a record of money already set: it is not changed
		afterwards (Payment Reconciliation's unreconcile in Desk undoes the allocation)."""
		if not self.flags.educore_write or not self.is_new():
			frappe.throw(_("Use EduCore's sponsor screen"), frappe.PermissionError)

	def on_trash(self):
		if not self.flags.educore_write:
			frappe.throw(_("A sponsor remittance is kept as the record of how its payment was set"), frappe.PermissionError)
