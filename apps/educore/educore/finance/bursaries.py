"""Bursaries: schemes the university or a sponsor funds, students' applications, ranking, awards and renewal.

- The Financial Aid Officer sets up a scheme: who pays (a sponsor, or the university itself), what it covers (full
  fees, a percent or an amount), how many places, when applications close, and the pass rate a student needs to keep
  it the next year. The officer opens it, and closes it when the round is done.
- A student applies from their own page while the scheme is open (with a supporting document where the university
  asks for one: Institution Settings, educore.institution.rules).
- The officer scores the applications out of 100 and recommends students, up to the number of places. The award
  itself is the approval matrix's "bursary_award" (the Bursar by default), never by the person who recommended it.
- An award paid by a sponsor becomes that sponsor's Sponsorship of the student for the year (invoiced to the sponsor
  once the year is, educore.finance.sponsors); one the university pays becomes an approved Fee Waiver, a credit note
  against the year's fees (educore.finance.waivers). Either is applied as soon as the year's invoice exists.
- Renewal: when the scheme opens for a new year, the officer sees last year's holders with their published results
  for that year; those at or above the scheme's pass rate are carried into the new year as recommended, for the
  award holder to confirm. The rest are not carried over and may apply again.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate, now_datetime, nowdate

from educore.institution import rules

OFFICER_ROLES = ("Financial Aid Officer",)
READER_ROLES = (*OFFICER_ROLES, "Bursar", "Finance Officer", "Auditor")
DRAFT, OPEN, CLOSED = "Draft", "Open", "Closed"
APPLIED, RECOMMENDED, AWARDED, DECLINED, WITHDRAWN = "Applied", "Recommended", "Awarded", "Declined", "Withdrawn"
#: an application still in the running or holding a place
LIVE = (APPLIED, RECOMMENDED, AWARDED)
FULL, PERCENT, AMOUNT = "Full fees", "Percent of fees", "Amount"
APPROVAL = "bursary_award"


def _has(roles) -> bool:
	return bool(set(frappe.get_roles()) & set(roles))


def require_officer():
	if not _has(OFFICER_ROLES):
		frappe.throw(_("Bursaries are run by Financial Aid"), frappe.PermissionError)


def _save(doc):
	doc.flags.educore_write = True
	doc.insert(ignore_permissions=True) if doc.is_new() else doc.save(ignore_permissions=True)
	return doc


def _tell_student(app, subject: str, message: str):
	from educore import notifications

	user = frappe.db.get_value("Student", app.student, "user")
	if user:
		notifications.post(user, subject, message, "/my-studies", app)


# --- schemes ---------------------------------------------------------------------------------------------------


SCHEME_FIELDS = (
	"scheme_name", "funder", "academic_year", "campus", "cover_type", "cover_value", "places", "closes_on", "renew_pass_rate", "criteria", "disabled",
)


def save_scheme(data: dict, name: str | None = None) -> str:
	require_officer()
	doc = frappe.get_doc("Bursary Scheme", name) if name else frappe.new_doc("Bursary Scheme")
	for field in SCHEME_FIELDS:
		if field in data:
			doc.set(field, data[field])
	doc.scheme_name = (doc.scheme_name or "").strip()
	if not doc.scheme_name:
		frappe.throw(_("Give the scheme a name"))
	if not doc.academic_year:
		frappe.throw(_("Choose the year the scheme is open for"))
	if doc.cover_type == PERCENT and not 0 < flt(doc.cover_value) <= 100:
		frappe.throw(_("The percent must be more than 0 and at most 100"))
	if doc.cover_type == AMOUNT and flt(doc.cover_value) <= 0:
		frappe.throw(_("Enter the amount the bursary pays"))
	if doc.cover_type == FULL:
		doc.cover_value = 0
	if cint(doc.places) < 1:
		frappe.throw(_("A scheme has at least one place"))
	if doc.funder and frappe.db.get_value("Sponsor", doc.funder, "disabled"):
		frappe.throw(_("{0} is no longer sponsoring").format(doc.funder))
	if not 0 <= flt(doc.renew_pass_rate) <= 100:
		frappe.throw(_("The pass rate for renewal is a percent"))
	if not doc.is_new() and doc.has_value_changed("places") and cint(doc.places) < taken(doc.name, doc.academic_year):
		frappe.throw(_("{0} students hold or are recommended for a place").format(taken(doc.name, doc.academic_year)))
	if doc.is_new():
		doc.status = DRAFT
	return _save(doc).name


def set_status(name: str, status: str):
	require_officer()
	if status not in (DRAFT, OPEN, CLOSED):
		frappe.throw(_("Unknown status"))
	doc = frappe.get_doc("Bursary Scheme", name)
	if status == OPEN and doc.disabled:
		frappe.throw(_("A retired scheme does not open"))
	doc.status = status
	_save(doc)


def taken(scheme: str, academic_year: str) -> int:
	return frappe.db.count("Bursary Application", {"scheme": scheme, "academic_year": academic_year, "status": ("in", (RECOMMENDED, AWARDED))})


def schemes() -> list[dict]:
	rows = frappe.get_all(
		"Bursary Scheme",
		fields=["name", *SCHEME_FIELDS, "status"],
		order_by="disabled asc, academic_year desc, scheme_name asc",
	)
	for r in rows:
		r["taken"] = taken(r.name, r.academic_year)
		r["applied"] = frappe.db.count("Bursary Application", {"scheme": r.name, "academic_year": r.academic_year, "status": APPLIED})
		r["funder_name"] = frappe.db.get_value("Sponsor", r.funder, "sponsor_name") if r.funder else None
	return rows


def _accepting(scheme) -> bool:
	return scheme.status == OPEN and not scheme.disabled and (not scheme.closes_on or getdate(scheme.closes_on) >= getdate(nowdate()))


def open_to(student: str) -> list[dict]:
	"""Schemes this student may apply to now: open, not closed by date, for their campus or every campus"""
	campus = frappe.db.get_value("Student", student, "campus")
	out = []
	for s in frappe.get_all(
		"Bursary Scheme",
		filters={"status": OPEN, "disabled": 0},
		fields=["name", "scheme_name", "academic_year", "campus", "cover_type", "cover_value", "closes_on", "criteria", "funder", "status", "disabled"],
		order_by="closes_on asc",
	):
		if (s.campus and s.campus != campus) or not _accepting(s):
			continue
		s["funder_name"] = frappe.db.get_value("Sponsor", s.funder, "sponsor_name") if s.funder else None
		s.pop("funder")
		out.append(s)
	return out


# --- applying --------------------------------------------------------------------------------------------------


ALLOWED_FILE_TYPES = (".pdf", ".jpg", ".jpeg", ".png")


def apply(student: str, scheme: str, motivation: str, file: tuple[str, bytes] | None = None) -> str:
	"""file: (file name, content), kept privately on the application"""
	s = frappe.get_doc("Bursary Scheme", scheme)
	if not _accepting(s):
		frappe.throw(_("{0} is not taking applications").format(s.scheme_name))
	if s.campus and s.campus != frappe.db.get_value("Student", student, "campus"):
		frappe.throw(_("{0} is for students of {1}").format(s.scheme_name, s.campus))
	if frappe.db.exists("Bursary Application", {"scheme": scheme, "student": student, "academic_year": s.academic_year, "status": ("in", LIVE)}):
		frappe.throw(_("You have already applied to {0}").format(s.scheme_name))
	motivation = (motivation or "").strip()
	if not motivation:
		frappe.throw(_("Say why you are applying"))
	if rules.on("bursary_document_required") and not file:
		frappe.throw(_("Attach a supporting document"))
	if file:
		import os

		if os.path.splitext(file[0])[1].lower() not in ALLOWED_FILE_TYPES:
			frappe.throw(_("Attach a PDF, JPG or PNG file"))
		if not file[1]:
			frappe.throw(_("The file is empty"))
		if len(file[1]) > 5 * 1024 * 1024:
			frappe.throw(_("The file is larger than 5 MB"))
	doc = frappe.new_doc("Bursary Application")
	doc.update(
		{
			"scheme": scheme,
			"student": student,
			"campus": frappe.db.get_value("Student", student, "campus"),
			"academic_year": s.academic_year,
			"status": APPLIED,
			"applied_on": now_datetime(),
			"motivation": motivation[:2000],
		}
	)
	_save(doc)
	if file:
		import os

		saved = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": f"{doc.name}{os.path.splitext(file[0])[1].lower()}",
				"attached_to_doctype": "Bursary Application",
				"attached_to_name": doc.name,
				"is_private": 1,
				"content": file[1],
			}
		).insert(ignore_permissions=True)
		doc.document = saved.file_url
		_save(doc)
	return doc.name


def withdraw_mine(name: str, student: str):
	doc = frappe.get_doc("Bursary Application", name)
	if doc.student != student:
		frappe.throw(_("This is not your application"), frappe.PermissionError)
	if doc.status not in (APPLIED, RECOMMENDED):
		frappe.throw(_("Only an application still being considered is withdrawn"))
	doc.status = WITHDRAWN
	_save(doc)


def of_student(student: str) -> list[dict]:
	return frappe.get_all(
		"Bursary Application",
		filters={"student": student},
		fields=["name", "scheme", "scheme_name", "academic_year", "status", "applied_on", "decision_note"],
		order_by="applied_on desc",
	)


# --- selecting -------------------------------------------------------------------------------------------------


def _progress(student: str, academic_year: str) -> dict:
	from educore.finance.sponsor_portal import _progress

	p = _progress(student, academic_year)
	p["pass_rate"] = flt(100 * p["passed"] / p["results"], 1) if p["results"] else None
	return p


def _previous_year(academic_year: str) -> str | None:
	start = frappe.db.get_value("Academic Year", academic_year, "year_start_date")
	return frappe.db.get_value("Academic Year", {"year_start_date": ("<", start)}, "name", order_by="year_start_date desc") if start else None


def applications(scheme: str) -> list[dict]:
	"""This round's applications, best first: the officer's score, then last year's pass rate, then who applied first"""
	s = frappe.get_doc("Bursary Scheme", scheme)
	last = _previous_year(s.academic_year)
	rows = frappe.get_list(
		"Bursary Application",
		filters={"scheme": scheme, "academic_year": s.academic_year},
		fields=[
			"name", "student", "student_name", "campus", "status", "applied_on", "motivation", "document", "score", "officer_note",
			"recommended_by", "decided_by", "decision_note", "renewal_of", "sponsorship", "fee_waiver",
		],
		limit=0,
	)
	for r in rows:
		r["progress"] = _progress(r.student, last) if last else None
		r["can_decide"] = r.status == RECOMMENDED and can_award() and r.recommended_by != frappe.session.user
	order = {AWARDED: 0, RECOMMENDED: 1, APPLIED: 2, DECLINED: 3, WITHDRAWN: 4}
	return sorted(
		rows,
		key=lambda r: (order.get(r.status, 9), -flt(r.score), -flt((r.progress or {}).get("pass_rate") or 0), str(r.applied_on)),
	)


def score(name: str, value: float, note: str | None = None):
	require_officer()
	doc = frappe.get_doc("Bursary Application", name)
	if doc.status not in (APPLIED, RECOMMENDED):
		frappe.throw(_("This application is decided"))
	if not 0 <= flt(value) <= 100:
		frappe.throw(_("Score out of 100"))
	doc.score = flt(value, 1)
	if note is not None:
		doc.officer_note = (note or "").strip() or None
	_save(doc)


def _one_per_year(doc):
	if not rules.on("bursary_one_per_year"):
		return
	other = frappe.db.get_value(
		"Bursary Application",
		{"student": doc.student, "academic_year": doc.academic_year, "status": AWARDED, "name": ("!=", doc.name)},
		"scheme_name",
	)
	if other:
		frappe.throw(_("{0} already holds {1} for {2}").format(doc.student_name, other, doc.academic_year))


def recommend(name: str, note: str | None = None):
	require_officer()
	doc = frappe.get_doc("Bursary Application", name)
	if doc.status != APPLIED:
		frappe.throw(_("Only a waiting application is recommended"))
	places = cint(frappe.db.get_value("Bursary Scheme", doc.scheme, "places"))
	if taken(doc.scheme, doc.academic_year) >= places:
		frappe.throw(_("All {0} places are recommended or awarded").format(places))
	_one_per_year(doc)
	doc.update({"status": RECOMMENDED, "recommended_by": frappe.session.user, "recommended_on": now_datetime()})
	if note is not None:
		doc.officer_note = (note or "").strip() or doc.officer_note
	_save(doc)
	_tell_holders(doc)


def not_selected(name: str, note: str):
	"""The officer turns down an application that will not be recommended"""
	require_officer()
	doc = frappe.get_doc("Bursary Application", name)
	if doc.status != APPLIED:
		frappe.throw(_("Only a waiting application is turned down here"))
	if not (note or "").strip():
		frappe.throw(_("Say why the application is not selected"))
	doc.update({"status": DECLINED, "decided_by": frappe.session.user, "decided_on": now_datetime(), "decision_note": note.strip()})
	_save(doc)
	_tell_student(doc, _("Bursary application: {0}").format(doc.scheme_name), doc.decision_note)


def _tell_holders(doc):
	from educore import notifications
	from educore.access import approvals

	for user in approvals.users_holding(APPROVAL):
		if user != doc.recommended_by:
			notifications.post(
				user, _("Bursary to award: {0}").format(doc.student_name), _("{0} for {1}").format(doc.scheme_name, doc.academic_year), "/bursaries?tab=award", doc
			)


# --- awarding --------------------------------------------------------------------------------------------------


def can_award() -> bool:
	from educore.access import approvals

	return approvals.can(APPROVAL)


def _decide(name: str):
	from educore.access import approvals

	approvals.require(APPROVAL, _("You may not award bursaries"))
	doc = frappe.get_doc("Bursary Application", name)
	if doc.status != RECOMMENDED:
		frappe.throw(_("Only a recommended application is decided"))
	if doc.recommended_by == frappe.session.user:
		frappe.throw(_("Someone else awards a bursary you recommended"), frappe.PermissionError)
	return doc


def award(name: str, note: str | None = None) -> str:
	"""Award it: the sponsor's sponsorship of the student for the year, or the university's fee waiver"""
	doc = _decide(name)
	_one_per_year(doc)
	scheme = frappe.get_doc("Bursary Scheme", doc.scheme)
	reason = _("Bursary: {0} ({1})").format(scheme.scheme_name, doc.name)
	if scheme.funder:
		from educore.finance import sponsors

		sp = frappe.get_doc(
			{
				"doctype": "Sponsorship",
				"sponsor": scheme.funder,
				"student": doc.student,
				"academic_year": doc.academic_year,
				"cover_type": scheme.cover_type,
				"cover_value": flt(scheme.cover_value),
				"sponsor_reference": doc.name,
			}
		)
		sp.flags.educore_approved = True  # approved with the bursary award
		sp.insert(ignore_permissions=True)
		sponsors.apply(sp.name)
		doc.sponsorship = sp.name
	else:
		from educore.finance import waivers

		waiver = frappe.get_doc(
			{
				"doctype": "Fee Waiver",
				"student": doc.student,
				"academic_year": doc.academic_year,
				"waive": waivers.AMOUNT if scheme.cover_type == AMOUNT else waivers.PERCENT,
				"value": flt(scheme.cover_value) if scheme.cover_type != FULL else 100,
				"reason": reason,
			}
		).insert(ignore_permissions=True)
		# the bursary award is the decision: the matrix's bursary approval stands for the waiver's here
		waiver.db_set(
			{"requested_by": doc.recommended_by, "status": waivers.APPROVED, "decided_by": frappe.session.user, "decided_on": nowdate(), "decision_note": reason}
		)
		waivers.apply(waiver.name)
		doc.fee_waiver = waiver.name
	doc.update({"status": AWARDED, "decided_by": frappe.session.user, "decided_on": now_datetime(), "decision_note": (note or "").strip() or None})
	_save(doc)
	_tell_student(doc, _("You are awarded {0}").format(scheme.scheme_name), _("For {0}. It is taken off your fees once the year is invoiced.").format(doc.academic_year))
	return doc.name


def decline(name: str, note: str):
	if not (note or "").strip():
		frappe.throw(_("Say why the bursary is not awarded"))
	doc = _decide(name)
	doc.update({"status": DECLINED, "decided_by": frappe.session.user, "decided_on": now_datetime(), "decision_note": note.strip()})
	_save(doc)
	_tell_student(doc, _("Bursary application: {0}").format(doc.scheme_name), doc.decision_note)


def to_award() -> list[dict]:
	"""Recommended applications the current user may decide (for Home)"""
	if not can_award():
		return []
	return frappe.get_all(
		"Bursary Application",
		filters={"status": RECOMMENDED, "recommended_by": ("!=", frappe.session.user)},
		fields=["name", "student_name", "scheme_name", "academic_year"],
	)


# --- renewal ---------------------------------------------------------------------------------------------------


def renewals(scheme: str) -> list[dict]:
	"""Last year's holders of this scheme with their results for that year, and whether they keep it"""
	s = frappe.get_doc("Bursary Scheme", scheme)
	last = _previous_year(s.academic_year)
	if not last:
		return []
	out = []
	for a in frappe.get_all(
		"Bursary Application",
		filters={"scheme": scheme, "academic_year": last, "status": AWARDED},
		fields=["name", "student", "student_name"],
		order_by="student_name asc",
	):
		progress = _progress(a.student, last)
		carried = frappe.db.get_value("Bursary Application", {"renewal_of": a.name, "status": ("!=", WITHDRAWN)}, "name")
		a.update(
			{
				"progress": progress,
				"meets": progress["pass_rate"] is not None and progress["pass_rate"] >= flt(s.renew_pass_rate),
				"carried": carried,
				"applied": frappe.db.get_value("Bursary Application", {"scheme": scheme, "student": a.student, "academic_year": s.academic_year, "status": ("in", LIVE)}, "name"),
			}
		)
		out.append(a)
	return out


def renew(scheme: str) -> int:
	"""Carry every holder who meets the pass rate into this year as recommended (up to the places)"""
	require_officer()
	s = frappe.get_doc("Bursary Scheme", scheme)
	carried = 0
	for r in renewals(scheme):
		if not r["meets"] or r["carried"] or r["applied"]:
			continue
		if taken(scheme, s.academic_year) >= cint(s.places):
			break
		doc = frappe.new_doc("Bursary Application")
		doc.update(
			{
				"scheme": scheme,
				"student": r.student,
				"campus": frappe.db.get_value("Student", r.student, "campus"),
				"academic_year": s.academic_year,
				"status": RECOMMENDED,
				"applied_on": now_datetime(),
				"renewal_of": r.name,
				"motivation": _("Renewal: passed {0}% of last year's modules").format(r["progress"]["pass_rate"]),
				"recommended_by": frappe.session.user,
				"recommended_on": now_datetime(),
			}
		)
		_save(doc)
		_tell_holders(doc)
		carried += 1
	return carried
