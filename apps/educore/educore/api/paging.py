"""Lists that come a page at a time.

A list used to stop at 500 rows without saying so, so a large university lost the rest. Each list now takes start
and page_length and answers with the total its filters match, so the screen can say "50 of 2,340" and offer more.
"""

import frappe
from frappe.utils import cint

PAGE_LENGTH = 50
MAX_PAGE_LENGTH = 200


def window(start=0, page_length=PAGE_LENGTH) -> tuple[int, int]:
	"""start and page_length as safe whole numbers: start from 0, a page of 1 to MAX_PAGE_LENGTH rows"""
	return max(cint(start), 0), min(max(cint(page_length) or PAGE_LENGTH, 1), MAX_PAGE_LENGTH)


def total(doctype: str, filters=None, or_filters=None, *, ignore_permissions: bool = False) -> int:
	"""How many records the filters match, counted with the same permission rules as the list itself"""
	reader = frappe.get_all if ignore_permissions else frappe.get_list
	return len(reader(doctype, filters=filters, or_filters=or_filters, pluck="name", limit=0))
