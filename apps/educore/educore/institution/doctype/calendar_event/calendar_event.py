import frappe
from frappe.model.document import Document


class CalendarEvent(Document):
	def validate(self):
		from educore.institution.calendar import validate_event

		validate_event(self)

	def on_update(self):
		# staff leave counts working days: the university's holidays are kept in the staff holiday list
		if (self.category == "Holiday" or self.has_value_changed("category")) and not frappe.flags.educore_defer_holidays:
			from educore.staff import leave

			leave.sync_holidays()
