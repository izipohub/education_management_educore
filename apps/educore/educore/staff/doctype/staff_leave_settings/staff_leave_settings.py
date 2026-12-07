from frappe.model.document import Document


class StaffLeaveSettings(Document):
	def validate(self):
		from educore.staff import leave

		leave.validate_settings(self)
