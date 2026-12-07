from frappe.model.document import Document


class StaffPayrollSettings(Document):
	def validate(self):
		from educore.staff import payroll

		payroll.validate_settings(self)
