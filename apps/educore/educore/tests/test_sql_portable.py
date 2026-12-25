"""EduCore's own SQL stays portable to PostgreSQL (for when ERPNext supports it): no MariaDB-only functions or syntax
in raw queries. Frappe's PostgreSQL layer turns backticks into quotes and locate() into strpos(); the rest is ours."""

import pathlib
import re

from frappe.tests import IntegrationTestCase

import educore

#: MariaDB-only spellings, with the portable one to use
NOT_PORTABLE = {
	r"\bifnull\s*\(": "coalesce(",
	r"\bgroup_concat\s*\(": "string_agg or a second query",
	r"\bdate_format\s*\(": "format the date in Python",
	r"\b(timestampdiff|datediff)\s*\(": "work the difference out in Python",
	r"\bcurdate\s*\(": "frappe.utils.nowdate()",
	r"\bon\s+duplicate\s+key\b": "check, then insert or update",
	r"\bfind_in_set\s*\(": "split in Python",
	r"\blimit\s+\d+\s*,\s*\d+": "limit … offset …",
	r"\bif\s*\(": "case when … then … else … end",
}
SQL = re.compile(r"frappe\.db\.sql\(\s*(?:[fr]?\"\"\"(.*?)\"\"\"|[fr]?\"(.*?)\")", re.S)


class TestSqlPortable(IntegrationTestCase):
	def test_raw_sql_has_no_mariadb_only_functions(self):
		root = pathlib.Path(educore.__file__).parent
		found = []
		for path in root.rglob("*.py"):
			if "tests" in path.parts:
				continue
			for m in SQL.finditer(path.read_text()):
				query = m.group(1) or m.group(2) or ""
				for pattern, use in NOT_PORTABLE.items():
					if re.search(pattern, query, re.I):
						found.append(f"{path.relative_to(root)}: {pattern} (use {use})")
		self.assertEqual(found, [])
