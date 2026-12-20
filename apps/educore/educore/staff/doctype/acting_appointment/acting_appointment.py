import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import getdate


class ActingAppointment(Document):
	def validate(self):
		if getdate(self.to_date) < getdate(self.from_date):
			frappe.throw(_("The last day is before the first"))
		if self.acting == self.acts_for:
			frappe.throw(_("Someone else acts for them"))
