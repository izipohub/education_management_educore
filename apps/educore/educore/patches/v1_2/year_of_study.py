"""Enrolments made on admission had no year of study: it is the number of earlier years the student registered for,
plus one"""

import frappe


def execute():
	from educore.registration.rules import year_of_study

	for e in frappe.get_all(
		"Program Enrollment", filters={"docstatus": ("<", 2), "educore_year_of_study": ("in", (0, None))}, fields=["name", "student", "academic_year"]
	):
		if e.student and e.academic_year:
			frappe.db.set_value("Program Enrollment", e.name, "educore_year_of_study", year_of_study(e.student, e.academic_year), update_modified=False)
