"""Reading a spreadsheet back (educore.api.v1.export.rows_of): for importing marks; nothing is stored"""

import frappe
from frappe.tests import IntegrationTestCase

from educore.api.v1 import export


class TestReadSheet(IntegrationTestCase):
	def test_an_excel_file_reads_as_text_rows(self):
		content = export.workbook([{"name": "Marks", "columns": ["Student number", "CA", "Examination"], "rows": [["EDU-STU-1", "64", "71.5"], ["EDU-STU-2", "", "ABS"]]}])
		rows = export.rows_of("marks.xlsx", content)
		self.assertEqual(rows[0], ["Student number", "CA", "Examination"])
		self.assertEqual(rows[1], ["EDU-STU-1", "64", "71.5"])
		self.assertEqual(rows[2][2], "ABS")

	def test_a_csv_file_reads_too_and_blank_lines_go(self):
		rows = export.rows_of("marks.csv", "\ufeffStudent number,Examination\r\n\r\nEDU-STU-1,58\r\n".encode())
		self.assertEqual(rows, [["Student number", "Examination"], ["EDU-STU-1", "58"]])

	def test_other_files_are_refused(self):
		self.assertRaises(frappe.ValidationError, export.rows_of, "marks.pdf", b"%PDF")
		self.assertRaises(frappe.ValidationError, export.rows_of, "marks.xlsx", b"not a workbook")
