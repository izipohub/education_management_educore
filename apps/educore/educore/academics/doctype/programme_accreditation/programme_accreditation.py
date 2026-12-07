from frappe.model.document import Document


class ProgrammeAccreditation(Document):
	def validate(self):
		from educore.academics.accreditation import validate

		validate(self)
