"""Bursaries, for Financial Aid and the award holder, and a student's own applications (educore.finance.bursaries)"""

import frappe
from frappe import _
from frappe.utils import get_fullname

from educore.finance import bursaries as bur


def _reader():
	if not (set(frappe.get_roles()) & set(bur.READER_ROLES) or bur.can_award()):
		frappe.throw(_("Bursaries are run by Financial Aid"), frappe.PermissionError)


def _parse(data):
	return frappe.parse_json(data) if isinstance(data, str) else (data or {})


@frappe.whitelist(methods=["GET"])
def overview() -> dict:
	_reader()
	return {
		"schemes": bur.schemes(),
		"to_award": bur.to_award(),
		"can_run": bool(set(frappe.get_roles()) & set(bur.OFFICER_ROLES)),
		"can_award": bur.can_award(),
		"academic_years": frappe.get_all("Academic Year", pluck="name", order_by="year_start_date desc"),
		"campuses": frappe.get_all("Campus", pluck="name", order_by="name asc"),
		"sponsors": frappe.get_all("Sponsor", filters={"disabled": 0}, fields=["name", "sponsor_name"], order_by="sponsor_name asc"),
	}


@frappe.whitelist(methods=["GET"])
def scheme(name: str) -> dict:
	_reader()
	rows = bur.applications(name)
	for r in rows:
		r["recommended_by_name"] = get_fullname(r.recommended_by) if r.recommended_by else None
		r["decided_by_name"] = get_fullname(r.decided_by) if r.decided_by else None
	return {"scheme": frappe.get_doc("Bursary Scheme", name).as_dict(), "applications": rows, "renewals": bur.renewals(name), "taken": bur.taken(name, frappe.db.get_value("Bursary Scheme", name, "academic_year"))}


@frappe.whitelist(methods=["POST"])
def save_scheme(data: dict | str, name: str | None = None) -> dict:
	saved = bur.save_scheme(_parse(data), name)
	return {**overview(), "saved": saved}


@frappe.whitelist(methods=["POST"])
def set_status(name: str, status: str) -> dict:
	bur.set_status(name, status)
	return overview()


@frappe.whitelist(methods=["POST"])
def score(application: str, value: float, note: str | None = None) -> dict:
	bur.score(application, value, note)
	return scheme(frappe.db.get_value("Bursary Application", application, "scheme"))


@frappe.whitelist(methods=["POST"])
def recommend(application: str, note: str | None = None) -> dict:
	bur.recommend(application, note)
	return scheme(frappe.db.get_value("Bursary Application", application, "scheme"))


@frappe.whitelist(methods=["POST"])
def not_selected(application: str, note: str) -> dict:
	bur.not_selected(application, note)
	return scheme(frappe.db.get_value("Bursary Application", application, "scheme"))


@frappe.whitelist(methods=["POST"])
def award(application: str, note: str | None = None) -> dict:
	bur.award(application, note)
	return scheme(frappe.db.get_value("Bursary Application", application, "scheme"))


@frappe.whitelist(methods=["POST"])
def decline(application: str, note: str) -> dict:
	bur.decline(application, note)
	return scheme(frappe.db.get_value("Bursary Application", application, "scheme"))


@frappe.whitelist(methods=["POST"])
def renew(name: str) -> dict:
	carried = bur.renew(name)
	return {**scheme(name), "carried": carried}


@frappe.whitelist(methods=["GET"])
def document(application: str):
	"""The supporting document, for Financial Aid and the award holder (the file is private)"""
	_reader()
	doc = frappe.get_doc("Bursary Application", application)
	if not frappe.has_permission("Bursary Application", "read", doc=doc):
		frappe.throw(_("This application is outside your campus"), frappe.PermissionError)
	if not doc.document:
		frappe.throw(_("No document was attached"), frappe.DoesNotExistError)
	file = frappe.get_doc("File", {"file_url": doc.document})
	frappe.local.response.filename = file.file_name
	frappe.local.response.filecontent = file.get_content()
	frappe.local.response.type = "download"


# --- the student's own ---------------------------------------------------------------------------------------


def _me() -> str:
	from educore.api.v1.student import _current_student

	return _current_student().name


@frappe.whitelist(methods=["GET"])
def mine() -> dict:
	student = _me()
	return {"open": bur.open_to(student), "applications": bur.of_student(student)}


@frappe.whitelist(methods=["POST"])
def apply(scheme: str, motivation: str) -> dict:
	"""Multipart: the scheme, the motivation and an optional file"""
	upload = frappe.request.files.get("file") if frappe.request and frappe.request.files else None
	file = (upload.filename, upload.stream.read()) if upload and upload.filename else None
	bur.apply(_me(), scheme, motivation, file)
	return mine()


@frappe.whitelist(methods=["POST"])
def withdraw_mine(application: str) -> dict:
	bur.withdraw_mine(application, _me())
	return mine()
