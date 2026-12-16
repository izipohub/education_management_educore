import frappe
from frappe import _
from frappe.model.document import Document

#: who it goes to; the Registry may correct these while the request waits
CORRECTABLE = ("recipient", "email", "postal_address")


class TranscriptRequest(Document):
	def validate(self):
		"""Requests come from educore.academics.transcripts.request() (which invoices the fee) and are issued or
		declined by issue()/decline() (which check the fee and clearance). A save, from the screens or Frappe's REST
		API that every signed-in user can call, may only correct where a waiting transcript goes."""
		from educore.academics.transcripts import REQUESTED

		if self.flags.educore_decision:
			return
		if self.is_new():
			if not self.flags.educore_request:
				frappe.throw(_("A transcript is asked for on My studies"), frappe.PermissionError)
			return
		changed = [f.fieldname for f in self.meta.fields if f.fieldname and self.has_value_changed(f.fieldname)]
		if any(f not in CORRECTABLE for f in changed) or (changed and self.status != REQUESTED):
			frappe.throw(_("A transcript is issued or declined by the Registry on the Transcripts screen"), frappe.PermissionError)
