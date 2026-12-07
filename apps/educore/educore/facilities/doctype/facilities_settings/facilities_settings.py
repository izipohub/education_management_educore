from frappe.model.document import Document


class FacilitiesSettings(Document):
	def validate(self):
		from educore.facilities import maintenance

		maintenance.validate_settings(self)
