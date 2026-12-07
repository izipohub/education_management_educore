from frappe.model.document import Document


class AssetDisposal(Document):
	def validate(self):
		from educore.procurement import assets

		assets.validate_disposal(self)

	def after_insert(self):
		from educore.procurement import assets

		assets.disposal_requested(self)
