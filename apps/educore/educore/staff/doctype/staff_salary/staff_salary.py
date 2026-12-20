from frappe.model.document import Document


class StaffSalary(Document):
	def validate(self):
		from educore.staff import payroll

		payroll.validate_salary(self)

	def on_update(self):
		from educore.staff import payroll

		payroll.on_salary_change(self)
