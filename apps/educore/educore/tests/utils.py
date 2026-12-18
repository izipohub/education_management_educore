"""Shared helpers for EduCore's tests"""

import frappe
from frappe.model.workflow import apply_workflow


def submitted(applicant):
	"""An application starts as a Draft; staff capturing a paper application submit it (workflow "Submit")"""
	return apply_workflow(applicant, "Submit")


def school_route() -> str | None:
	"""The university's route for school leavers (judged on school results), whatever it calls it: the first
	open one in its order"""
	return next(
		iter(
			frappe.get_all(
				"Admission Pathway",
				filters={"active": 1, "evidence": "School results", "level": "Undergraduate"},
				pluck="name",
				order_by="sort_order asc, name asc",
			)
		),
		None,
	)



def no_ca_deadline(case):
	"""Mark entry as it was before the CA closed by the examination date: these tests enter CA and examination
	marks together, whatever the demo's examination timetable says (Examination Settings, ca_close_days)"""
	before = frappe.db.get_single_value("Examination Settings", "ca_close_days")

	def restore():
		frappe.db.set_single_value("Examination Settings", "ca_close_days", before)
		frappe.clear_document_cache("Examination Settings", "Examination Settings")

	frappe.db.set_single_value("Examination Settings", "ca_close_days", 0)
	frappe.clear_document_cache("Examination Settings", "Examination Settings")
	case.addCleanup(restore)
