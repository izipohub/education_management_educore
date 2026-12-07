from frappe.model.document import Document


class RoomClosure(Document):
	def validate(self):
		from educore.facilities import rooms

		rooms.validate_closure(self)
