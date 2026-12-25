"""Fee settings, for Finance: what applicants and students pay, and where it is booked.

The amounts and accounts are Finance's (the fees booklet), not the Registrar's: the application fees (online and
paper, local and international) and the ERPNext bank and income accounts (Admission Settings); the outstanding
balance allowed, the deposit before registering and the refund schedule (Registration Settings,
educore.finance.refunds); and each year's late registration fee (Registration Period, whose dates the Registrar
sets). The Bursar changes them; finance officers read them.
"""

from itertools import pairwise

import frappe
from frappe import _
from frappe.utils import cint, flt

from educore.api.v1 import admission_setup, registration_setup

#: who changes the fees and accounts
EDIT_ROLES = ("Bursar",)
#: who reads them
READ_ROLES = (*EDIT_ROLES, "Finance Officer", "Student Fees Officer")

APPLICATION_FIELDS = (
	"fee_namibian", "fee_international", "fee_regional", "fee_paper_local", "fee_paper_international", "fee_paper_regional",
	"fee_bank_account", "fee_income_account",
)
REGISTRATION_FIELDS = (
	"max_outstanding", "deposit_type", "deposit_value", "clearance_max_owing", "graduation_needs_clearance", "transcript_fee",
	"transcript_needs_clearance", "card_replacement_fee",
)


def _free_reprints() -> int:
	from educore.academics import cards

	return cards.free_reprints()


def can_edit() -> bool:
	return bool(set(frappe.get_roles()) & set(EDIT_ROLES))


def _require(roles):
	if not set(frappe.get_roles()) & set(roles):
		frappe.throw(_("Fee settings are Finance's"), frappe.PermissionError)


@frappe.whitelist(methods=["GET"])
def settings() -> dict:
	_require(READ_ROLES)
	admission = frappe.get_single("Admission Settings")
	registration = frappe.get_single("Registration Settings")
	periods = [frappe.get_doc("Registration Period", n) for n in frappe.get_all("Registration Period", pluck="name")]
	periods.sort(key=lambda p: str(p.academic_year), reverse=True)
	return {
		# a regional fee of 0 is no regional fee: those applicants pay the international one
		"application": {
			f: (admission.get(f) or None) if f in ("fee_regional", "fee_paper_regional") else admission.get(f) for f in APPLICATION_FIELDS
		},
		# who pays the regional fee, and which funding routes pay no application fee (educore.admissions.funding)
		"regional_countries": [r.country for r in admission.regional_countries],
		"funding_routes": frappe.get_all("Funding Route", fields=["name", "pays_application_fee", "active"], order_by="sort_order asc, name asc"),
		"countries": frappe.get_all("Country", pluck="name", order_by="name asc"),
		"registration": {**{f: registration.get(f) for f in REGISTRATION_FIELDS}, "free_card_reprints": _free_reprints()},
		"late_fees": [
			{"name": p.name, "academic_year": p.academic_year, "late_until": str(p.late_until) if p.late_until else None, "late_fee": flt(p.late_fee)}
			for p in periods
		],
		"bank_accounts": admission_setup._bank_accounts(),
		"income_accounts": frappe.get_all(
			"Account", filters={"root_type": "Income", "is_group": 0, "disabled": 0}, pluck="name", order_by="name asc"
		),
		"deposit_types": list(registration_setup.DEPOSIT_TYPES),
		# when each year's fees are due (educore.finance.instalments)
		"instalment_plans": {
			p.name: [{"due_date": str(r.due_date), "share": flt(r.share)} for r in frappe.get_doc("Instalment Plan", p.name).instalments]
			for p in frappe.get_all("Instalment Plan")
		},
		# what a student gets back when they withdraw (educore.finance.refunds)
		"refunds": _refunds(registration),
		# who is reminded about fees, and when (educore.finance.reminders)
		"reminders": _reminders(),
		"academic_years": sorted(
			{y for y in frappe.get_all("Fee Structure", filters={"docstatus": 1}, pluck="academic_year", distinct=True) if y}, reverse=True
		),
		"can_edit": can_edit(),
	}


def _reminders() -> dict:
	from educore.finance import reminders

	return reminders.settings()


def _save_reminders(data: dict):
	doc = frappe.get_single("Institution Settings")
	if "off" in data:
		doc.fee_reminders_off = 1 if data["off"] else 0
	for key, field in (("days_before", "fee_reminder_days_before"), ("every_days", "fee_reminder_every_days"), ("most", "fee_reminder_most")):
		if key in data:
			value = cint(data[key])
			if value < 0:
				frappe.throw(_("Fee reminder days and counts cannot be negative"))
			doc.set(field, value)
	if "every_days" in data and cint(data["every_days"]) < 1:
		frappe.throw(_("Overdue reminders need at least a day between them"))
	doc.save(ignore_permissions=True)


def _refunds(registration) -> dict:
	from educore.finance import refunds

	before = registration.get("refund_before_start")
	return {
		"before_start": 100.0 if before is None else flt(before),
		"lines": registration.get("refund_lines") or refunds.TUITION_ONLY,
		"rules": [{"within_days": int(r.within_days or 0), "share": flt(r.share)} for r in sorted(registration.get("refund_rules") or [], key=lambda r: r.within_days or 0)],
		"line_options": [refunds.TUITION_ONLY, refunds.ALL_FEES],
		"date_basis": refunds.schedule()["date_basis"],
		"date_basis_options": list(refunds.DATE_BASES),
		"check_days": refunds.schedule()["check_days"],
	}


def _save_refunds(data: dict):
	from educore.finance import refunds

	doc = frappe.get_single("Registration Settings")
	if "before_start" in data:
		doc.refund_before_start = flt(data["before_start"])
	if "lines" in data:
		if data["lines"] not in (refunds.TUITION_ONLY, refunds.ALL_FEES):
			frappe.throw(_("Choose which fees are refunded"))
		doc.refund_lines = data["lines"]
	if "date_basis" in data:
		if data["date_basis"] not in refunds.DATE_BASES:
			frappe.throw(_("Choose the day a refund is worked out from"))
		doc.refund_date_basis = data["date_basis"]
	if "check_days" in data:
		check = frappe.utils.cint(data["check_days"])
		if check < 0:
			frappe.throw(_("The days before a last day attending is checked cannot be negative"))
		doc.last_day_check_days = check
	if "rules" in data:
		rows, days = [], set()
		for r in data["rules"] or []:
			within, share = frappe.utils.cint(r.get("within_days")), flt(r.get("share"))
			if within < 0:
				frappe.throw(_("The days after classes start cannot be negative"))
			if within in days:
				frappe.throw(_("{0} days is listed twice in the refund schedule").format(within))
			days.add(within)
			rows.append({"within_days": within, "share": share})
		rows.sort(key=lambda r: r["within_days"])
		doc.set("refund_rules", rows)
	shares = [flt(doc.refund_before_start)] + [flt(r.share) for r in doc.refund_rules]
	if any(not 0 <= s <= 100 for s in shares):
		frappe.throw(_("A refund share must be between 0 and 100 percent"))
	if any(later > earlier for earlier, later in pairwise(shares)):
		frappe.throw(_("The share refunded cannot go up the later a student withdraws"))
	doc.save(ignore_permissions=True)


@frappe.whitelist(methods=["POST"])
def save(data: dict | str) -> dict:
	"""Any of the application fees and accounts, the registration deposit and balance, and late fees per period"""
	_require(EDIT_ROLES)
	data = frappe.parse_json(data)

	application = data.get("application") or {}
	if application or "regional_countries" in data:
		doc = frappe.get_single("Admission Settings")
		for field in APPLICATION_FIELDS:
			if field in application:
				if field in ("fee_regional", "fee_paper_regional"):
					value = flt(application[field], 2) if application[field] not in (None, "") else None
					if value is not None and value < 0:
						frappe.throw(_("A fee cannot be negative"))
					doc.set(field, value)
					continue
				doc.set(field, admission_setup._clean(field, admission_setup.SETTINGS_FIELDS[field], application[field]))
		if "regional_countries" in data:
			doc.regional_countries = []
			for country in dict.fromkeys(data["regional_countries"] or []):
				if not frappe.db.exists("Country", country):
					frappe.throw(_("Unknown country {0}").format(country))
				doc.append("regional_countries", {"country": country})
		doc.save(ignore_permissions=True)

	# routes that pay no application fee (NSFAF, NTA): the Bursar's decision
	if "fee_free_routes" in data:
		free = set(data["fee_free_routes"] or [])
		for route in frappe.get_all("Funding Route", pluck="name"):
			doc = frappe.get_doc("Funding Route", route)
			pays = 0 if route in free else 1
			if doc.pays_application_fee != pays:
				doc.pays_application_fee = pays
				doc.save(ignore_permissions=True)

	registration = data.get("registration") or {}
	if registration:
		doc = frappe.get_single("Registration Settings")
		if "max_outstanding" in registration:
			doc.max_outstanding = flt(registration["max_outstanding"], 2)
			if doc.max_outstanding < 0:
				frappe.throw(_("The outstanding balance allowed cannot be negative"))
		if "deposit_type" in registration:
			if registration["deposit_type"] not in registration_setup.DEPOSIT_TYPES:
				frappe.throw(_("Choose how the deposit is set"))
			doc.deposit_type = registration["deposit_type"]
		if "deposit_value" in registration:
			doc.deposit_value = flt(registration["deposit_value"], 2)
		if "clearance_max_owing" in registration:
			doc.clearance_max_owing = flt(registration["clearance_max_owing"], 2)
			if doc.clearance_max_owing < 0:
				frappe.throw(_("The amount owing allowed at clearance cannot be negative"))
		if "graduation_needs_clearance" in registration:
			doc.graduation_needs_clearance = 1 if registration["graduation_needs_clearance"] else 0
		if "transcript_needs_clearance" in registration:
			doc.transcript_needs_clearance = 1 if registration["transcript_needs_clearance"] else 0
		if "transcript_fee" in registration:
			doc.transcript_fee = flt(registration["transcript_fee"], 2)
			if doc.transcript_fee < 0:
				frappe.throw(_("The transcript fee cannot be negative"))
		if "free_card_reprints" in registration:
			doc.free_card_reprints = cint(registration["free_card_reprints"])
			if doc.free_card_reprints < 0:
				frappe.throw(_("Free card reprints cannot be negative"))
		if "card_replacement_fee" in registration:
			doc.card_replacement_fee = flt(registration["card_replacement_fee"], 2)
			if doc.card_replacement_fee < 0:
				frappe.throw(_("The card replacement fee cannot be negative"))
		if doc.deposit_value < 0 or (doc.deposit_type == "Percent of the year's fees" and doc.deposit_value > 100):
			frappe.throw(_("The deposit must be between 0 and 100 percent of the year's fees"))
		doc.save(ignore_permissions=True)

	# a year's instalments: none (fees due in full), or due dates with their share
	for year, rows in (data.get("instalment_plans") or {}).items():
		rows = [r for r in rows or [] if r.get("due_date")]
		exists = frappe.db.exists("Instalment Plan", year)
		if not rows:
			if exists:
				frappe.delete_doc("Instalment Plan", year, ignore_permissions=True)
			continue
		doc = frappe.get_doc("Instalment Plan", year) if exists else frappe.new_doc("Instalment Plan")
		doc.academic_year = year
		doc.set("instalments", [{"due_date": r["due_date"], "share": flt(r.get("share"))} for r in rows])
		doc.save(ignore_permissions=True)

	if data.get("refunds"):
		_save_refunds(data["refunds"])

	if data.get("reminders"):
		_save_reminders(data["reminders"])

	for row in data.get("late_fees") or []:
		period = frappe.get_doc("Registration Period", row.get("name"))
		period.late_fee = flt(row.get("late_fee"), 2)
		if period.late_fee < 0:
			frappe.throw(_("The late fee cannot be negative"))
		period.save(ignore_permissions=True)
	return settings()
