from frappe.model.document import Document


class ApprovalMatrix(Document):
	def validate(self):
		from educore.access import approvals

		approvals.validate_matrix(self)

	def on_update(self):
		from educore.access import approvals

		approvals.after_save()
