"""Holds placed before holds had an office were all Finance's"""

import frappe


def execute():
	frappe.db.sql("update `tabStudent Hold` set office = 'Finance' where coalesce(office, '') = ''")
