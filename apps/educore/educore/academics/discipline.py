"""Disciplinary cases: a student's misconduct reported, investigated, heard and decided, with a right of appeal.

1. Any member of staff reports what happened (the student, the day, what they saw, evidence): Reported.
2. The Student Affairs Officer of the student's campus looks into it (Investigating), and dismisses it (no case) or
   treats it as minor or serious. In a minor case the student is first told the allegation (Notified) and has the
   university's number of days to respond (Discipline Settings, default 5); then Student Affairs decides it itself (a
   warning, a written warning or a fine). Whoever reported a case does not decide it.
   A serious one goes to the disciplinary committee: Student Affairs sets the charge and the hearing, with at least the
   university's notice (default 5 working days; the student is emailed: Hearing), then records the committee's finding,
   sanction and reasons.
3. Decided: the student is emailed the decision and may appeal in EduCore until the appeal date (the university's
   number of days, Discipline Settings). The Registrar decides the appeal: upheld, changed or overturned (Closed).

A sanction acts by itself: a suspension (from and until) or an expulsion stops the student registering while it lasts
(educore.registration.rules), and places a Student Affairs hold; an expulsion takes the student off their class lists.
Where the university says so (sanctions_wait_for_appeal, default off), a suspension or expulsion waits until the time
to appeal has passed or the appeal is decided and shows in their status history; a fine is invoiced to their fee account (cancelled,
when still unpaid, if the appeal overturns it or changes it). The student sees a case from its hearing or decision
on, never the investigation. Cases are confidential: the student's campus's Student Affairs and the Registrar.
"""

import os

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, getdate, now_datetime, nowdate
from educore.institution import money

REPORTED, INVESTIGATING, NOTIFIED, HEARING, DECIDED, APPEALED, CLOSED, DISMISSED = (
	"Reported", "Investigating", "Notified", "Hearing", "Decided", "Appealed", "Closed", "Dismissed",
)
MINOR, SERIOUS = "Minor", "Serious"
RESPONSIBLE, NOT_RESPONSIBLE = "Responsible", "Not responsible"
WARNING, WRITTEN_WARNING, FINE, SUSPENSION, EXPULSION = "Warning", "Written warning", "Fine", "Suspension", "Expulsion"
#: what Student Affairs may decide itself; the rest is the committee's
MINOR_SANCTIONS = (WARNING, WRITTEN_WARNING, FINE)
SANCTIONS = (WARNING, WRITTEN_WARNING, FINE, SUSPENSION, EXPULSION)
UPHELD, CHANGED, OVERTURNED = "Upheld", "Changed", "Overturned"
#: the student sees the case from here on
SEEN_BY_STUDENT = (NOTIFIED, HEARING, DECIDED, APPEALED, CLOSED)
FINE_ITEM = "Disciplinary Fine"
DEFAULT_APPEAL_DAYS = 10
DEFAULT_APPEAL_BODY = "Senate Disciplinary Appeals Committee"
DEFAULT_RESPONSE_DAYS = 5
DEFAULT_HEARING_NOTICE = 5


def ensure_defaults():
	stored = frappe.db.sql_list("select field from `tabSingles` where doctype = 'Discipline Settings'")
	if "appeal_days" not in stored:
		frappe.db.set_single_value("Discipline Settings", "appeal_days", DEFAULT_APPEAL_DAYS)
	if "appeal_body" not in stored:
		frappe.db.set_single_value("Discipline Settings", "appeal_body", DEFAULT_APPEAL_BODY)
	if "response_days" not in stored:
		frappe.db.set_single_value("Discipline Settings", "response_days", DEFAULT_RESPONSE_DAYS)
	if "hearing_notice_days" not in stored:
		frappe.db.set_single_value("Discipline Settings", "hearing_notice_days", DEFAULT_HEARING_NOTICE)


def _setting(field: str, default):
	value = frappe.db.sql("select value from `tabSingles` where doctype = 'Discipline Settings' and field = %s", field)
	return cint(value[0][0]) if value and value[0][0] not in (None, "") else default


def response_days() -> int:
	return _setting("response_days", DEFAULT_RESPONSE_DAYS)


def hearing_notice_days() -> int:
	return _setting("hearing_notice_days", DEFAULT_HEARING_NOTICE)


def sanctions_wait() -> bool:
	return bool(_setting("sanctions_wait_for_appeal", 0))


def appeal_body() -> str:
	return frappe.db.get_single_value("Discipline Settings", "appeal_body") or DEFAULT_APPEAL_BODY


def appeal_days() -> int:
	return cint(frappe.db.get_single_value("Discipline Settings", "appeal_days"))


def _note(value: str | None, message: str) -> str:
	value = (value or "").strip()
	if not value:
		frappe.throw(message)
	return value


def report(student: str, incident_date: str, incident: str, upload: tuple[bytes, str] | None = None) -> "frappe.model.document.Document":
	if getdate(incident_date) > getdate(nowdate()):
		frappe.throw(_("The incident date cannot be in the future"))
	incident = _note(incident, _("Say what happened"))
	if upload:
		extension = os.path.splitext(upload[1] or "")[1].lower()
		if extension not in (".pdf", ".jpg", ".jpeg", ".png") or not upload[0] or len(upload[0]) > 5 * 1024 * 1024:
			frappe.throw(_("Evidence is a PDF, JPG or PNG file of up to 5 MB"))
	doc = frappe.get_doc(
		{
			"doctype": "Disciplinary Case",
			"student": student,
			"status": REPORTED,
			"reported_by": frappe.session.user,
			"reported_on": now_datetime(),
			"incident_date": incident_date,
			"incident": incident,
		}
	).insert(ignore_permissions=True)
	if upload:
		file = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": f"{doc.name}-evidence{os.path.splitext(upload[1])[1].lower()}",
				"attached_to_doctype": "Disciplinary Case",
				"attached_to_name": doc.name,
				"is_private": 1,
				"content": upload[0],
			}
		).insert(ignore_permissions=True)
		doc.db_set("evidence", file.file_url)
	return doc


def _expect(doc, *statuses):
	if doc.status not in statuses:
		frappe.throw(_("This case is {0}").format(doc.status.lower()))


def investigate(doc):
	_expect(doc, REPORTED)
	doc.update({"status": INVESTIGATING, "investigated_by": frappe.session.user})
	doc.save(ignore_permissions=True)


def dismiss(doc, note: str):
	"""No case to answer: closed without the student being told (they never saw it)"""
	_expect(doc, REPORTED, INVESTIGATING)
	doc.update({"status": DISMISSED, "investigation_note": _note(note, _("Say why there is no case")), "investigated_by": doc.investigated_by or frappe.session.user})
	doc.save(ignore_permissions=True)


def notify_student(doc, allegation: str):
	"""A minor case: the student is told the allegation and has the university's days to respond before a decision"""
	from educore.academics import notify

	_expect(doc, INVESTIGATING)
	doc.update(
		{
			"level": MINOR,
			"status": NOTIFIED,
			"allegation": _note(allegation, _("Say what the student is alleged to have done")),
			"notified_on": nowdate(),
			"response_due": add_days(nowdate(), response_days()),
		}
	)
	doc.save(ignore_permissions=True)
	notify.send(doc.student, "disciplinary_notified", doc, allegation=doc.allegation, until=notify.date(doc.response_due))


def respond(doc, response: str):
	"""The student's account, kept on the case"""
	_expect(doc, NOTIFIED)
	if doc.student_response:
		frappe.throw(_("You have responded already"))
	doc.update({"student_response": _note(response, _("Give your account")), "responded_on": now_datetime()})
	doc.save(ignore_permissions=True)


def schedule_hearing(doc, charge: str, hearing_on: str, venue: str, committee: str | None = None, note: str | None = None):
	"""A serious case to the committee: the charge and the hearing, with the least notice, the student emailed"""
	from educore.academics import notify
	from educore.institution import working_time

	_expect(doc, INVESTIGATING, NOTIFIED, HEARING)
	if getdate(hearing_on) < getdate(nowdate()):
		frappe.throw(_("The hearing is in the future"))
	earliest = working_time.add_working_days(nowdate(), hearing_notice_days())
	if getdate(hearing_on) < earliest:
		frappe.throw(_("The student is given {0} working days' notice: the hearing is on {1} or later").format(hearing_notice_days(), frappe.utils.formatdate(earliest)))
	doc.update(
		{
			"level": SERIOUS,
			"status": HEARING,
			"charge": _note(charge, _("Say what the student is charged with")),
			"hearing_on": hearing_on,
			"hearing_venue": _note(venue, _("Say where the hearing is")),
			"committee": (committee or "").strip() or None,
			"investigation_note": (note or "").strip() or doc.investigation_note,
		}
	)
	doc.save(ignore_permissions=True)
	notify.send(
		doc.student,
		"disciplinary_hearing",
		doc,
		charge=doc.charge,
		when=f"{notify.date(doc.hearing_on)} at {str(doc.hearing_on)[11:16]}",
		venue=doc.hearing_venue,
	)


def decide(doc, finding: str, sanction: str | None, reasons: str, fine: float = 0, suspended_from=None, suspended_until=None, hearing_note: str | None = None):
	"""The decision: by Student Affairs for a minor case, recorded for the committee after a hearing. Its sanction acts
	at once; the student is emailed it and the appeal date."""
	from educore.academics import notify
	from educore.finance import charges

	_expect(doc, NOTIFIED, HEARING)
	if doc.reported_by == frappe.session.user:
		frappe.throw(_("You reported this case: someone else decides it"), frappe.PermissionError)
	minor = doc.status == NOTIFIED
	if minor and not doc.student_response and getdate(nowdate()) <= getdate(doc.response_due):
		frappe.throw(_("The student has until {0} to respond").format(frappe.utils.formatdate(doc.response_due)))
	if finding not in (RESPONSIBLE, NOT_RESPONSIBLE):
		frappe.throw(_("Record the finding"))
	reasons = _note(reasons, _("Give the reasons"))
	sanction = sanction or None
	if finding == NOT_RESPONSIBLE:
		sanction = None
	elif sanction not in SANCTIONS:
		frappe.throw(_("Choose the sanction"))
	if minor and sanction and sanction not in MINOR_SANCTIONS:
		frappe.throw(_("A suspension or an expulsion is decided by the disciplinary committee, after a hearing"))
	_check_sanction(sanction, fine, suspended_from, suspended_until)
	doc.update(
		{
			"level": MINOR if minor else SERIOUS,
			"status": DECIDED,
			"finding": finding,
			"sanction": sanction,
			"fine": flt(fine, 2) if sanction == FINE else 0,
			"suspended_from": suspended_from if sanction == SUSPENSION else None,
			"suspended_until": suspended_until if sanction == SUSPENSION else None,
			"decision_note": reasons,
			"hearing_note": (hearing_note or "").strip() or doc.hearing_note,
			"decided_by": frappe.session.user,
			"decided_on": nowdate(),
			"appeal_until": add_days(nowdate(), appeal_days()) if finding == RESPONSIBLE else None,
		}
	)
	doc.save(ignore_permissions=True)
	if doc.sanction in (SUSPENSION, EXPULSION) and not sanctions_wait():
		_act(doc)
	if doc.sanction == FINE:
		doc.db_set("fine_invoice", charges.invoice(doc.student, doc.campus, FINE_ITEM, _("Disciplinary fine"), doc.fine, _("Disciplinary case {0}").format(doc.name)))
	notify.send(
		doc.student,
		"disciplinary_decided",
		doc,
		outcome=describe(doc),
		reasons=doc.decision_note,
		appeal=_("You may appeal in EduCore until {0}.").format(notify.date(doc.appeal_until)) if doc.appeal_until else "",
	)


def _check_sanction(sanction, fine, suspended_from, suspended_until):
	if sanction == FINE and flt(fine) <= 0:
		frappe.throw(_("Give the fine"))
	if sanction == SUSPENSION:
		if not suspended_from or not suspended_until:
			frappe.throw(_("Give the suspension's first and last days"))
		if getdate(suspended_until) < getdate(suspended_from):
			frappe.throw(_("The suspension ends after it starts"))


def appeal(doc, reason: str):
	_expect(doc, DECIDED)
	if not doc.appeal_until or getdate(nowdate()) > getdate(doc.appeal_until):
		frappe.throw(_("The time to appeal has passed"))
	doc.update({"status": APPEALED, "appeal_reason": _note(reason, _("Give the grounds of your appeal")), "appealed_on": nowdate()})
	doc.save(ignore_permissions=True)


def decide_appeal(
	doc, outcome: str, note: str, sanction: str | None = None, fine: float = 0, suspended_from=None, suspended_until=None,
	body: str | None = None, reference: str | None = None,
):
	"""The Registrar records the appeal decision of the committee or office that heard it (the university's appeals
	committee by default) with its reference: the decision upheld, changed (a new sanction) or overturned; a fine no
	longer due is cancelled if unpaid (a fine paid is Finance's to refund), a changed fine invoiced"""
	from educore.academics import notify
	from educore.finance import charges

	_expect(doc, APPEALED)
	if outcome not in (UPHELD, CHANGED, OVERTURNED):
		frappe.throw(_("Choose the outcome of the appeal"))
	note = _note(note, _("Give the reasons"))
	body = _note(body or appeal_body(), _("Say who decided the appeal"))
	reference = _note(reference, _("Give the reference of the appeal decision (the minute or resolution)"))
	from educore.institution import committees

	if not frappe.db.exists("Committee", body):
		frappe.throw(_("{0} is not one of the university's committees; the Registrar adds it under Committees").format(body))
	if outcome == CHANGED:
		if sanction not in SANCTIONS:
			frappe.throw(_("Choose the new sanction"))
		_check_sanction(sanction, fine, suspended_from, suspended_until)
	if outcome in (CHANGED, OVERTURNED):
		charges.cancel_if_unpaid(doc.fine_invoice)
		changed = {
			"sanction": sanction if outcome == CHANGED else None,
			"finding": doc.finding if outcome == CHANGED else NOT_RESPONSIBLE,
			"fine": flt(fine, 2) if outcome == CHANGED and sanction == FINE else 0,
			"suspended_from": suspended_from if outcome == CHANGED and sanction == SUSPENSION else None,
			"suspended_until": suspended_until if outcome == CHANGED and sanction == SUSPENSION else None,
			"fine_invoice": None,
		}
		doc.update(changed)
	# in the committee's register, without the student's name (the case is confidential)
	committees.resolution(body, reference, nowdate(), _("Appeal in disciplinary case {0}: {1}").format(doc.name, _(outcome).lower()), "Disciplinary Case", doc.name)
	if doc.sanction in (SUSPENSION, EXPULSION):
		_act(doc)
	else:
		_lift(doc)
	doc.update({"status": CLOSED, "appeal_outcome": outcome, "appeal_note": note, "appeal_body": body, "appeal_reference": reference, "appeal_decided_by": frappe.session.user, "appeal_decided_on": nowdate()})
	doc.save(ignore_permissions=True)
	if doc.sanction == FINE and outcome == CHANGED:
		doc.db_set("fine_invoice", charges.invoice(doc.student, doc.campus, FINE_ITEM, _("Disciplinary fine"), doc.fine, _("Disciplinary case {0}, after appeal").format(doc.name)))
	notify.send(doc.student, "disciplinary_appeal_decided", doc, outcome=_(outcome).lower(), now=describe(doc), reasons=note, body=body)


def _act(doc):
	"""A suspension or expulsion: a Student Affairs hold, and an expelled student off their class lists"""
	from educore.finance import clearance

	if not frappe.db.exists("Student Hold", {"student": doc.student, "office": clearance.STUDENT_AFFAIRS, "status": clearance.ACTIVE, "reason": ("like", f"%{doc.name}%")}):
		clearance.place(doc.student, _("{0} (disciplinary case {1})").format(describe(doc), doc.name), clearance.STUDENT_AFFAIRS)
	if doc.sanction == EXPULSION:
		from educore.academics import cards

		cards.withdraw(doc.student, _("Expelled: disciplinary case {0}").format(doc.name))
		for row in frappe.get_all("Student Group Student", filters={"student": doc.student, "active": 1, "parenttype": "Student Group"}, pluck="name"):
			frappe.db.set_value("Student Group Student", row, "active", 0)


def _lift(doc):
	"""The case's hold lifted: the appeal left no suspension or expulsion"""
	from educore.finance import clearance

	for name in frappe.get_all("Student Hold", filters={"student": doc.student, "office": clearance.STUDENT_AFFAIRS, "status": clearance.ACTIVE, "reason": ("like", f"%{doc.name}%")}, pluck="name"):
		frappe.db.set_value("Student Hold", name, {"status": clearance.LIFTED, "lifted_by": frappe.session.user, "lifted_on": nowdate()})


def act_after_appeal_time():
	"""Daily, where sanctions wait for the appeal: a suspension or expulsion not appealed in time acts"""
	if not sanctions_wait():
		return
	for name in frappe.get_all(
		"Disciplinary Case",
		filters={"status": DECIDED, "sanction": ("in", (SUSPENSION, EXPULSION)), "appeal_until": ("<", nowdate())},
		pluck="name",
	):
		_act(frappe.get_doc("Disciplinary Case", name))


def _waits(c) -> bool:
	"""A sanction not yet acting: the university waits for the appeal, and the time to appeal or the appeal is open"""
	if not sanctions_wait():
		return False
	return c.status == APPEALED or (c.status == DECIDED and bool(c.appeal_until) and getdate(nowdate()) <= getdate(c.appeal_until))


def describe(doc) -> str:
	"""The outcome in words"""
	if doc.finding == NOT_RESPONSIBLE:
		return _("Not responsible")
	if doc.sanction == FINE:
		return _("Fine of {0}").format(money.fmt(doc.fine))
	if doc.sanction == SUSPENSION:
		return _("Suspension from {0} to {1}").format(frappe.utils.formatdate(doc.suspended_from), frappe.utils.formatdate(doc.suspended_until))
	return _(doc.sanction or "")


def barring(student: str, on=None) -> list[str]:
	"""The suspensions and expulsions in force for the student (on a day, else today), in words"""
	on = getdate(on or nowdate())
	out = []
	for c in frappe.get_all(
		"Disciplinary Case",
		filters={"student": student, "status": ("in", (DECIDED, APPEALED, CLOSED)), "sanction": ("in", (SUSPENSION, EXPULSION))},
		fields=["sanction", "suspended_from", "suspended_until", "status", "appeal_until"],
	):
		if _waits(c):
			continue
		if c.sanction == EXPULSION:
			out.append(_("Expelled after a disciplinary decision"))
		elif c.suspended_until and getdate(c.suspended_until) >= on:
			out.append(_("Suspended until {0} after a disciplinary decision").format(frappe.utils.formatdate(c.suspended_until)))
	return out


def _acted(case: str, student: str) -> bool:
	"""Whether the case's sanction has acted: its Student Affairs hold is in place"""
	from educore.finance import clearance

	return bool(frappe.db.exists("Student Hold", {"student": student, "office": clearance.STUDENT_AFFAIRS, "status": clearance.ACTIVE, "reason": ("like", f"%{case}%")}))


def in_force(student: str, on=None) -> list[str]:
	"""The suspensions and expulsions in force on a day (else today): unlike barring, not one still to start"""
	on = getdate(on or nowdate())
	out = []
	for c in frappe.get_all(
		"Disciplinary Case",
		filters={"student": student, "status": ("in", (DECIDED, APPEALED, CLOSED)), "sanction": ("in", (SUSPENSION, EXPULSION))},
		fields=["name", "status", "sanction", "suspended_from", "suspended_until"],
	):
		if c.status != CLOSED and sanctions_wait() and not _acted(c.name, student):
			continue  # still waiting for the appeal time or the appeal
		if c.sanction == EXPULSION:
			out.append(_("Expelled after a disciplinary decision"))
		elif c.suspended_from and c.suspended_until and getdate(c.suspended_from) <= on <= getdate(c.suspended_until):
			out.append(_("Suspended until {0} after a disciplinary decision").format(frappe.utils.formatdate(c.suspended_until)))
	return out
