from frappe.model.document import Document


class CalendarEvent(Document):
	def validate(self):
		from educore.institution.calendar import validate_event

		validate_event(self)
