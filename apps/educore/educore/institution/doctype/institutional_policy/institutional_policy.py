from frappe.model.document import Document


class InstitutionalPolicy(Document):
	def validate(self):
		from educore.institution.policies import validate_policy

		validate_policy(self)
