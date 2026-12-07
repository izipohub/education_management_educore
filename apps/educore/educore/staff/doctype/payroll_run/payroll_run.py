from frappe.model.document import Document


class PayrollRun(Document):
	def autoname(self):
		self.name = f"PAY-{str(self.period)[:7]}"
