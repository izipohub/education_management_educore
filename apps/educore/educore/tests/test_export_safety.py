"""Files people open in Excel (educore.api.v1.export.safe_text): a typed name that would run as a formula stays text"""

from frappe.tests import IntegrationTestCase

from educore.api.v1.export import safe_text
from educore.institution import returns


class TestExportSafety(IntegrationTestCase):
	def test_formula_like_text_is_kept_as_text(self):
		for typed in ("=HYPERLINK(\\"http://x\\")", "+1+1", "-2+3", "@SUM(A1)"):
			self.assertEqual(safe_text(typed), "'" + typed)
		self.assertEqual(safe_text("Ndapewa Shikongo"), "Ndapewa Shikongo")
		self.assertEqual(safe_text(-5), -5)  # a number stays a number
		self.assertIsNone(safe_text(None))

	def test_the_regulator_csv_escapes_names(self):
		content = returns.as_csv([{"heading": "Name"}, {"heading": "Count"}], [["=1+1", 3]]).decode("utf-8-sig")
		self.assertIn("'=1+1,3", content)
