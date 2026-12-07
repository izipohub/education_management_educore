from frappe.model.document import Document


class Committee(Document):
	def validate(self):
		from educore.institution.committees import validate_committee

		validate_committee(self)
