from frappe.model.document import Document

from educore_theme import branding


class EduCoreBranding(Document):
	def validate(self):
		for field in ("primary_color", "accent_color", "background_color"):
			value = self.get(field)
			if value and not branding.is_hex_colour(value):
				from frappe import _, throw

				throw(_("{0} must be a colour code such as #1E3A8A").format(self.meta.get_label(field)))
		primary = self.get("primary_color")
		if primary and branding.is_hex_colour(primary) and branding.contrast_on_white(primary) < 4.5:
			from frappe import _, msgprint

			# links and focus rings are drawn in it: too light, and people with low vision cannot read them
			msgprint(
				_("The primary colour has a contrast of {0}:1 with white; links and focus rings need 4.5:1 to be readable. A darker shade is advised.").format(
					round(branding.contrast_on_white(primary), 2)
				),
				indicator="orange",
				alert=True,
			)

	def on_update(self):
		branding.apply()
