from frappe.model.document import Document


class PayrollRun(Document):
	def autoname(self):
		from educore.staff import payroll

		self.name = payroll.run_name(self.period, self.run_type == payroll.OFF_CYCLE)
