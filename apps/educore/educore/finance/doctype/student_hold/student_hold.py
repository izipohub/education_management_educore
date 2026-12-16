import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import nowdate


class StudentHold(Document):
	def validate(self):
		"""Each office places and lifts only its own holds (educore.finance.clearance). The screens check it; this
		checks a save too, from Frappe's REST API, which every signed-in user can call."""
		from educore.finance.clearance import ACTIVE, FINANCE, LIFTED, OFFICE_ROLES

		user = frappe.session.user
		if self.is_new():
			self.office = self.office or FINANCE
			office = self.office
		else:
			office = self.get_doc_before_save().office or FINANCE
			if (self.office or FINANCE) != office:
				frappe.throw(_("A hold stays with the office that placed it"), frappe.PermissionError)
		if self.office not in OFFICE_ROLES:
			frappe.throw(_("Unknown office {0}").format(self.office))
		if not set(frappe.get_roles(user)) & set(OFFICE_ROLES[office]):
			frappe.throw(_("Only {0} places and lifts this hold").format(_(office)), frappe.PermissionError)

		if self.is_new():
			self.status = ACTIVE
			self.lifted_by = self.lifted_on = self.lift_note = None
			# the demo data sets an earlier placer and date; anyone else places it in their own name, today
			if user != "Administrator" or not self.placed_by:
				self.placed_by, self.placed_on = user, nowdate()
			return
		for field in ("placed_by", "placed_on"):
			if self.has_value_changed(field):
				frappe.throw(_("Who placed the hold is kept as it was"), frappe.PermissionError)
		if self.has_value_changed("status"):
			if self.status != LIFTED:
				frappe.throw(_("A lifted hold is placed again as a new hold"), frappe.PermissionError)
			self.lifted_by, self.lifted_on = user, self.lifted_on or nowdate()
			if not (self.lift_note or "").strip():
				frappe.throw(_("Say why the hold is lifted"))
		elif self.status == LIFTED and any(self.has_value_changed(f) for f in ("lifted_by", "lifted_on", "lift_note", "reason", "student")):
			frappe.throw(_("A lifted hold is kept as it was"), frappe.PermissionError)
		elif self.status == ACTIVE and any(self.has_value_changed(f) for f in ("lifted_by", "lifted_on", "lift_note")):
			frappe.throw(_("A hold is lifted with a note"), frappe.PermissionError)
