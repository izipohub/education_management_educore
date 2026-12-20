import frappe
from frappe import _
from frappe.model.document import Document


class SittingException(Document):
	def validate(self):
		"""Granted only by EduCore's own function (educore.academics.exam_permits.grant), and kept as the record"""
		if not self.flags.educore_write or not self.is_new():
			frappe.throw(_("Use EduCore's examinations screens"), frappe.PermissionError)
