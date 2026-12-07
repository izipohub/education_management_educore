from frappe.model.document import Document


class UnitBudget(Document):
	def validate(self):
		from educore.procurement import requests

		requests.validate_budget(self)
