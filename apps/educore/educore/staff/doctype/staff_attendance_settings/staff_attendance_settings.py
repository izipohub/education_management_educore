from frappe.model.document import Document


class StaffAttendanceSettings(Document):
	def validate(self):
		from educore.staff import attendance

		attendance.validate_settings(self)
