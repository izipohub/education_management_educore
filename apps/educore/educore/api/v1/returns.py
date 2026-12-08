"""Returns and claims for outside bodies (educore.institution.returns): the sponsor claim and progress report for
Finance and Financial Aid, the NQA and NTA returns for Quality Assurance and the Registrar."""

import frappe
from frappe import _

from educore.institution import returns as ret


def _years() -> list[str]:
	return frappe.get_all("Academic Year", pluck="name", order_by="year_start_date desc")


@frappe.whitelist(methods=["GET"])
def reports() -> dict:
	mine = [k for k in ret.REPORTS if ret.can_make(k)]
	if not mine:
		frappe.throw(_("Returns are made by Finance, Quality Assurance and the Registrar"), frappe.PermissionError)
	return {
		"reports": [
			{
				"key": k,
				"title": ret.REPORTS[k]["title"],
				"about": ret.REPORTS[k]["about"],
				"params": list(ret.REPORTS[k]["params"]),
				"fields": [{"field": f, "heading": h} for f, h in ret.REPORTS[k]["fields"].items()],
				"columns": ret.layout(k),
			}
			for k in mine
		],
		"academic_years": _years(),
		# the latest year already begun (today's, or the one just ended): the one returns are made for
		"current_year": frappe.db.get_value(
			"Academic Year", {"year_start_date": ("<=", frappe.utils.nowdate())}, "name", order_by="year_start_date desc"
		),
		"sponsors": frappe.get_all("Sponsor", filters={"disabled": 0}, fields=["name", "sponsor_name", "sponsor_type"], order_by="sponsor_name")
		if any("sponsor" in ret.REPORTS[k]["params"] for k in mine)
		else [],
	}


@frappe.whitelist(methods=["GET"])
def preview(report: str, academic_year: str, sponsor: str | None = None) -> dict:
	"""The first rows, as the file will have them"""
	ret._require(report)
	cols, data = ret.table(report, academic_year, sponsor)
	return {"columns": cols, "rows": [[None if v is None else str(v) for v in r] for r in data[:50]], "total": len(data)}


@frappe.whitelist(methods=["GET"])
def download(report: str, academic_year: str, sponsor: str | None = None, format: str = "xlsx"):
	ret._require(report)
	cols, data = ret.table(report, academic_year, sponsor)
	title = ret.REPORTS[report]["title"]
	stem = " ".join(p for p in (title, frappe.db.get_value("Sponsor", sponsor, "sponsor_name") if sponsor else None, academic_year) if p)
	stem = "".join(ch for ch in stem if ch.isalnum() or ch in " -_").strip()
	if format == "csv":
		frappe.local.response.filename = f"{stem}.csv"
		frappe.local.response.filecontent = ret.as_csv(cols, data)
	else:
		frappe.local.response.filename = f"{stem}.xlsx"
		frappe.local.response.filecontent = ret.as_xlsx(title, cols, data)
	frappe.local.response.type = "download"


@frappe.whitelist(methods=["POST"])
def save_layout(report: str, columns: str | list) -> dict:
	return {"columns": ret.save_layout(report, frappe.parse_json(columns) if isinstance(columns, str) else columns)}


@frappe.whitelist(methods=["POST"])
def reset_layout(report: str) -> dict:
	"""Back to EduCore's columns"""
	ret._require(report)
	return {"columns": ret.save_layout(report, [{"field": f} for f in ret.REPORTS[report]["default"]])}
