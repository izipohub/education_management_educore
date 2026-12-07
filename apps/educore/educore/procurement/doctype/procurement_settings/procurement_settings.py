from frappe.model.document import Document


class ProcurementSettings(Document):
	def validate(self):
		from educore.procurement import requests

		requests.validate_settings(self)
