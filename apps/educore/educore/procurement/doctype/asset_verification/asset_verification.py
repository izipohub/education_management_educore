from frappe.model.document import Document


class AssetVerification(Document):
	def validate(self):
		from educore.procurement import assets

		assets.validate_verification(self)

	def before_submit(self):
		from educore.procurement import assets

		assets.check_answered(self)

	def on_submit(self):
		from educore.procurement import assets

		assets.verification_submitted(self)
