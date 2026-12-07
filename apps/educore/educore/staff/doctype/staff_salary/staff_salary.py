from frappe.model.document import Document


class StaffSalary(Document):
	def validate(self):
		from educore.staff import payroll

		payroll.validate_salary(self)
