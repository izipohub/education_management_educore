"""Excel export of any list or dashboard in the app: the page sends the tables it shows (already filtered, and
already within the person's scope, as the server sent them), and gets them back as one workbook, a sheet per table.

Cells come as the page shows them and are written as what they are: amounts in Namibian dollars, dates
(DD-MM-YYYY, with a time if shown), percentages and numbers as numbers Excel can add up; everything else as text
(a student number, a phone number or a code with a leading zero stays as typed).
"""

import datetime
import json
import re
from io import BytesIO

import frappe
from frappe import _

MAX_CELLS = 500_000


def _symbol() -> str:
	from educore.institution import money

	return money.symbol().replace('"', "")


def _money_pattern():
	"""An amount as the app shows it, in the university's currency: "N$ 1,200.00", "R 950.00" """
	from educore.institution import money

	return re.compile(rf"^(-?){re.escape(money.symbol())}\s?(-?[\d,]+(?:\.\d+)?)$")


def safe_text(value):
	"""A typed text that a spreadsheet would run as a formula (=, +, -, @ first) is written with a leading
	apostrophe, so a name like "=HYPERLINK(...)" stays a name when the file is opened in Excel. Numbers stay numbers."""
	if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
		return "'" + value
	return value


NUMBER = re.compile(r"^-?(?:0|[1-9]\d{0,2}(?:,\d{3})+|[1-9]\d*)(?:\.\d+)?$")
PERCENT = re.compile(r"^(-?\d+(?:\.\d+)?)\s?%$")
DATE = re.compile(r"^(\d{2})-(\d{2})-(\d{4})(?: (\d{2}):(\d{2}))?$")
EMPTY = {"", "—", "-", "–"}


def cell(text: str):
	"""A shown value as (value, format): number, money, percent, date, datetime or text"""
	text = (text or "").strip()
	if text in EMPTY:
		return None, None
	if m := _money_pattern().match(text):
		value = float(m.group(2).replace(",", ""))
		return (-value if m.group(1) else value), "money"
	if m := PERCENT.match(text):
		return float(m.group(1)) / 100, "percent"
	if m := DATE.match(text):
		day, month, year, hour, minute = m.groups()
		try:
			if hour:
				return datetime.datetime(int(year), int(month), int(day), int(hour), int(minute)), "datetime"
			return datetime.date(int(year), int(month), int(day)), "date"
		except ValueError:
			return text, None
	if NUMBER.match(text):
		value = float(text.replace(",", ""))
		return (int(value) if value.is_integer() and "." not in text else value), "number"
	return text, None


def _sheet_name(name: str, taken: set) -> str:
	base = re.sub(r"[\[\]:*?/\\]", " ", name or "").strip()[:31] or "Sheet"
	out, n = base, 2
	while out.lower() in taken:
		suffix = f" ({n})"
		out, n = base[: 31 - len(suffix)] + suffix, n + 1
	taken.add(out.lower())
	return out


def workbook(sheets: list[dict]) -> bytes:
	import xlsxwriter

	buffer = BytesIO()
	book = xlsxwriter.Workbook(buffer, {"in_memory": True, "remove_timezone": True})
	formats = {
		"header": book.add_format({"bold": True, "bottom": 1, "text_wrap": True, "valign": "top"}),
		"money": book.add_format({"num_format": f'"{_symbol()}" #,##0.00'}),
		"percent": book.add_format({"num_format": "0.0%"}),
		"date": book.add_format({"num_format": "dd-mm-yyyy"}),
		"datetime": book.add_format({"num_format": "dd-mm-yyyy hh:mm"}),
		"number": book.add_format({"num_format": "General"}),
		"text": book.add_format({"text_wrap": False}),
	}
	taken: set = set()
	for sheet in sheets:
		ws = book.add_worksheet(_sheet_name(sheet.get("name"), taken))
		columns = [str(c) for c in sheet.get("columns") or []]
		widths = [min(max(len(c), 8), 40) for c in columns]
		for i, label in enumerate(columns):
			ws.write_string(0, i, label, formats["header"])
		for r, row in enumerate(sheet.get("rows") or [], start=1):
			for i, raw in enumerate(row[: len(columns)]):
				value, kind = cell(str(raw) if raw is not None else "")
				if value is None:
					continue
				if kind in ("date", "datetime"):
					ws.write_datetime(r, i, value if kind == "datetime" else datetime.datetime.combine(value, datetime.time()), formats[kind])
				elif kind:
					ws.write_number(r, i, value, formats[kind])
				else:
					ws.write_string(r, i, value, formats["text"])
				widths[i] = min(max(widths[i], len(str(raw)) + 1), 60)
		for i, w in enumerate(widths):
			ws.set_column(i, i, w)
		if columns:
			ws.freeze_panes(1, 0)
			ws.autofilter(0, 0, max(len(sheet.get("rows") or []), 1), len(columns) - 1)
	book.close()
	return buffer.getvalue()


@frappe.whitelist(methods=["POST"])
def xlsx(title: str, sheets: str | list):
	if frappe.session.user == "Guest":
		frappe.throw(_("Sign in"), frappe.PermissionError)
	sheets = json.loads(sheets) if isinstance(sheets, str) else sheets
	if not isinstance(sheets, list) or not sheets:
		frappe.throw(_("Nothing to export"))
	cells = sum(len(s.get("rows") or []) * max(len(s.get("columns") or []), 1) for s in sheets)
	if cells > MAX_CELLS:
		frappe.throw(_("Too much to export at once: narrow the list first"))
	stem = re.sub(r"[^\w\- ]", "", title or "EduCore").strip() or "EduCore"
	frappe.local.response.filename = f"{stem} {frappe.utils.nowdate()}.xlsx"
	frappe.local.response.filecontent = workbook(sheets)
	frappe.local.response.type = "binary"


MAX_UPLOAD = 2 * 1024 * 1024
MAX_ROWS = 5000
MAX_COLUMNS = 30


def _plain(value) -> str:
	"""A cell as text: 72.0 → "72", a date as YYYY-MM-DD, empty as \"\" """
	if value is None:
		return ""
	if isinstance(value, float) and value.is_integer():
		return str(int(value))
	if isinstance(value, (datetime.date, datetime.datetime)):
		return value.strftime("%Y-%m-%d")
	return str(value).strip()


def rows_of(name: str, content: bytes) -> list[list[str]]:
	"""The first sheet of an .xlsx, or a .csv, as rows of text (read only: nothing is stored)"""
	import csv

	if name.lower().endswith(".csv"):
		try:
			text = content.decode("utf-8-sig")
		except UnicodeDecodeError:
			text = content.decode("latin-1")
		reader = csv.reader(text.splitlines())
		rows = [row[:MAX_COLUMNS] for _, row in zip(range(MAX_ROWS), reader)]
	elif name.lower().endswith(".xlsx"):
		from openpyxl import load_workbook

		try:
			book = load_workbook(BytesIO(content), read_only=True, data_only=True)
		except Exception:
			frappe.throw(_("The file could not be read as an Excel workbook"))
		ws = book.worksheets[0]
		rows = [list(r[:MAX_COLUMNS]) for _, r in zip(range(MAX_ROWS), ws.iter_rows(values_only=True))]
		book.close()
	else:
		frappe.throw(_("Choose an Excel (.xlsx) or CSV file"))
	return [[_plain(c) for c in row] for row in rows if any(_plain(c) for c in row)]


@frappe.whitelist(methods=["POST"])
def read_sheet():
	"""A spreadsheet the person chose, read back as rows (for importing marks): the file is not kept"""
	if frappe.session.user == "Guest":
		frappe.throw(_("Sign in"), frappe.PermissionError)
	upload = frappe.request.files.get("file") if frappe.request else None
	if not upload:
		frappe.throw(_("Choose a file"))
	content = upload.stream.read(MAX_UPLOAD + 1)
	if len(content) > MAX_UPLOAD:
		frappe.throw(_("The file is larger than 2 MB"))
	return {"rows": rows_of(upload.filename or "", content)}
