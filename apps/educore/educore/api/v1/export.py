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
MONEY = re.compile(r"^(-?)N\$\s?(-?[\d,]+(?:\.\d+)?)$")
NUMBER = re.compile(r"^-?(?:0|[1-9]\d{0,2}(?:,\d{3})+|[1-9]\d*)(?:\.\d+)?$")
PERCENT = re.compile(r"^(-?\d+(?:\.\d+)?)\s?%$")
DATE = re.compile(r"^(\d{2})-(\d{2})-(\d{4})(?: (\d{2}):(\d{2}))?$")
EMPTY = {"", "—", "-", "–"}


def cell(text: str):
	"""A shown value as (value, format): number, money, percent, date, datetime or text"""
	text = (text or "").strip()
	if text in EMPTY:
		return None, None
	if m := MONEY.match(text):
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
		"money": book.add_format({"num_format": '"N$" #,##0.00'}),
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
