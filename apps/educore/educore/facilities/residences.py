"""Residences: rooms and beds, students' applications, allocation by the university's priority rules, the residence fee,
check-in, check-out and damage.

- A student applies for a bed for an academic year from their own page (one application a year), saying how far
  their home is. Whether they are a first year and whether they declared a disability come from their record.
- The Accommodation Officer allocates: one by one, or all waiting applications at once by priority. The priority
  rules are the university's (Institution Settings, educore.institution.rules): first years first, students with a
  disability first (and into an accessible room where there is one), and a distance from home that gives priority.
  A residence for women or for men takes only those students; a bed holds one student a year.
- The residence fee (the room's fee per bed) is charged to the student's fee account on allocation or on check-in,
  as the university decides. Checking out records damage; a damage charge is invoiced, and while it is unpaid an
  Accommodation hold can stop registration (lifted by itself once it is paid).
- The officer reads the records of applicants and residents only (educore.api.v1.student_records).
"""

import frappe
from frappe import _
from frappe.utils import cint, flt, now_datetime, nowdate

from educore.institution import rules

OFFICER_ROLES = ("Accommodation Officer",)
#: who reads applications and occupancy without changing them
READER_ROLES = (*OFFICER_ROLES, "Registrar", "Student Affairs Officer", "Auditor")
APPLIED, ALLOCATED, CHECKED_IN, CHECKED_OUT, NOT_PLACED, WITHDRAWN = (
	"Applied", "Allocated", "Checked in", "Checked out", "Not placed", "Withdrawn",
)
#: an application that holds (or is waiting for) a bed
LIVE = (APPLIED, ALLOCATED, CHECKED_IN)
#: holding a bed
HOLDING = (ALLOCATED, CHECKED_IN)
FEE_ITEM, DAMAGE_ITEM = "Residence Fee", "Residence Damage"


def _has(roles) -> bool:
	return bool(set(frappe.get_roles()) & set(roles))


def require_officer():
	if not _has(OFFICER_ROLES):
		frappe.throw(_("Residences are run by the Accommodation Officer"), frappe.PermissionError)


def _save(doc):
	doc.flags.educore_write = True
	doc.save(ignore_permissions=True) if not doc.is_new() else doc.insert(ignore_permissions=True)
	return doc


def _current_year() -> str | None:
	"""The year students apply for: the one today falls in; between years, the next one (students apply ahead);
	else the latest"""
	today = nowdate()
	year = frappe.db.get_value("Academic Year", {"year_start_date": ("<=", today), "year_end_date": (">=", today)}, "name")
	return (
		year
		or frappe.db.get_value("Academic Year", {"year_start_date": (">", today)}, "name", order_by="year_start_date asc")
		or frappe.db.get_value("Academic Year", {}, "name", order_by="year_start_date desc")
	)


# --- residences and rooms ------------------------------------------------------------------------------------


def save_residence(data: dict, name: str | None = None) -> str:
	require_officer()
	doc = frappe.get_doc("Residence", name) if name else frappe.new_doc("Residence")
	for field in ("residence_name", "campus", "gender", "warden", "disabled", "description"):
		if field in data:
			doc.set(field, data[field])
	if not (doc.residence_name or "").strip():
		frappe.throw(_("Give the residence a name"))
	return _save(doc).name


def save_room(data: dict, name: str | None = None) -> str:
	require_officer()
	doc = frappe.get_doc("Residence Room", name) if name else frappe.new_doc("Residence Room")
	for field in ("residence", "room_number", "beds", "fee", "accessible", "disabled"):
		if field in data:
			doc.set(field, data[field])
	if cint(doc.beds) < 1:
		frappe.throw(_("A room has at least one bed"))
	if flt(doc.fee) < 0:
		frappe.throw(_("The fee cannot be negative"))
	if not doc.is_new() and cint(doc.beds) < occupied(doc.name):
		frappe.throw(_("{0} students are allocated to this room: it cannot have fewer beds").format(occupied(doc.name)))
	clash = frappe.db.exists("Residence Room", {"residence": doc.residence, "room_number": doc.room_number, "name": ("!=", doc.name or "")})
	if clash:
		frappe.throw(_("Room {0} is already in this residence").format(doc.room_number))
	return _save(doc).name


def occupied(room: str, academic_year: str | None = None) -> int:
	filters = {"room": room, "status": ("in", HOLDING)}
	if academic_year:
		filters["academic_year"] = academic_year
	return frappe.db.count("Residence Application", filters)


def residences(academic_year: str | None = None) -> list[dict]:
	"""Residences in scope (campus permissions), each with its rooms and how many beds are taken this year"""
	academic_year = academic_year or _current_year()
	out = []
	for r in frappe.get_list("Residence", fields=["name", "residence_name", "campus", "gender", "warden", "disabled", "description"], order_by="residence_name asc", limit=0):
		rooms = frappe.get_all(
			"Residence Room", filters={"residence": r.name}, fields=["name", "room_number", "beds", "fee", "accessible", "disabled"], order_by="room_number asc"
		)
		for room in rooms:
			room["taken"] = occupied(room.name, academic_year)
		live = [room for room in rooms if not room.disabled]
		out.append(frappe._dict({**r, "rooms": rooms, "beds": sum(cint(x.beds) for x in live), "taken": sum(x["taken"] for x in live)}))
	return out


# --- applying --------------------------------------------------------------------------------------------------


def _first_year(student: str, academic_year: str) -> bool:
	start = frappe.db.get_value("Academic Year", academic_year, "year_start_date")
	earlier = frappe.get_all("Program Enrollment", filters={"student": student, "docstatus": 1}, pluck="academic_year")
	starts = [frappe.db.get_value("Academic Year", y, "year_start_date") for y in earlier if y and y != academic_year]
	return not any(s and start and s < start for s in starts)


def priority(app) -> int:
	"""Higher first: disability 4, first year 2, home far away 1 (each only where the university's rules count it)"""
	score = 0
	if app.needs_accessible and rules.on("residence_disability_first"):
		score += 4
	if app.first_year and rules.on("residence_first_years_first"):
		score += 2
	far = cint(rules.number("residence_distance_km"))
	if far and cint(app.distance_km) >= far:
		score += 1
	return score


def apply(student: str, academic_year: str | None = None, distance_km: int = 0, preferred_residence: str | None = None, note: str | None = None) -> str:
	academic_year = academic_year or _current_year()
	if not academic_year:
		frappe.throw(_("There is no academic year to apply for"))
	if frappe.db.exists("Residence Application", {"student": student, "academic_year": academic_year, "status": ("in", LIVE)}):
		frappe.throw(_("You have already applied for a residence for {0}").format(academic_year))
	info = frappe.db.get_value("Student", student, ["campus", "educore_disability"], as_dict=True)
	if preferred_residence and frappe.db.get_value("Residence", preferred_residence, "disabled") != 0:
		frappe.throw(_("That residence is not open"))
	doc = frappe.new_doc("Residence Application")
	doc.update(
		{
			"student": student,
			"campus": info.campus,
			"academic_year": academic_year,
			"status": APPLIED,
			"preferred_residence": preferred_residence,
			"first_year": 1 if _first_year(student, academic_year) else 0,
			"needs_accessible": cint(info.educore_disability),
			"distance_km": max(cint(distance_km), 0),
			"applied_on": now_datetime(),
			"note": (note or "").strip()[:500] or None,
		}
	)
	doc.priority = priority(doc)
	return _save(doc).name


def withdraw(name: str, student: str | None = None):
	doc = frappe.get_doc("Residence Application", name)
	if student and doc.student != student:
		frappe.throw(_("This is not your application"), frappe.PermissionError)
	if not student:
		require_officer()
	if doc.status == CHECKED_IN:
		frappe.throw(_("A resident checks out rather than withdrawing"))
	if doc.status not in (APPLIED, ALLOCATED):
		frappe.throw(_("This application is closed"))
	from educore.finance import charges

	charges.cancel_if_unpaid(doc.fee_invoice)
	doc.status = WITHDRAWN
	_save(doc)


def of_student(student: str) -> list[dict]:
	return frappe.get_all(
		"Residence Application",
		filters={"student": student},
		fields=["name", "academic_year", "status", "preferred_residence", "residence", "room", "checked_in_on", "checked_out_on", "damage_amount", "applied_on"],
		order_by="applied_on desc",
	)


# --- allocating ------------------------------------------------------------------------------------------------


def _fits(room: dict, residence: dict, app) -> bool:
	gender = frappe.db.get_value("Student", app.student, "gender")
	if residence.gender in ("Female", "Male") and gender != residence.gender:
		return False
	return residence.campus == app.campus or not app.campus


def _charge(doc):
	from educore.finance import charges

	fee = flt(frappe.db.get_value("Residence Room", doc.room, "fee"))
	if fee > 0 and not doc.fee_invoice:
		doc.fee_invoice = charges.invoice(
			doc.student, doc.campus, FEE_ITEM, _("Residence {0}, room {1}, {2}").format(
				frappe.db.get_value("Residence", doc.residence, "residence_name"), frappe.db.get_value("Residence Room", doc.room, "room_number"), doc.academic_year
			), fee, _("Residence application {0}").format(doc.name),
		)


def _tell(doc, subject: str, message: str):
	from educore import notifications

	user = frappe.db.get_value("Student", doc.student, "user")
	if user:
		notifications.post(user, subject, message, "/my-studies", doc)


def allocate(name: str, room: str) -> str:
	require_officer()
	doc = frappe.get_doc("Residence Application", name)
	if doc.status not in (APPLIED, NOT_PLACED, ALLOCATED):
		frappe.throw(_("Only a waiting application is allocated"))
	r = frappe.db.get_value("Residence Room", room, ["name", "residence", "beds", "disabled", "room_number"], as_dict=True)
	res = frappe.db.get_value("Residence", r.residence, ["residence_name", "campus", "gender", "disabled"], as_dict=True)
	if r.disabled or res.disabled:
		frappe.throw(_("This room is closed"))
	if not frappe.has_permission("Residence", "read", doc=r.residence):
		frappe.throw(_("This residence is outside your campus"), frappe.PermissionError)
	if not _fits(r, res, doc):
		frappe.throw(_("{0} is for {1} students on {2}").format(res.residence_name, res.gender.lower() if res.gender != "Mixed" else "", res.campus))
	taken = occupied(room, doc.academic_year) - (1 if doc.room == room and doc.status in HOLDING else 0)
	if taken >= cint(r.beds):
		frappe.throw(_("Room {0} is full").format(r.room_number))
	if doc.room and doc.room != room and doc.fee_invoice:
		from educore.finance import charges

		charges.cancel_if_unpaid(doc.fee_invoice)
		doc.fee_invoice = None
	doc.update({"room": room, "residence": r.residence, "status": ALLOCATED, "allocated_by": frappe.session.user, "allocated_on": now_datetime()})
	if rules.text("residence_fee_when") != "On check-in":
		_charge(doc)
	_save(doc)
	_tell(doc, _("You have a place in {0}").format(res.residence_name), _("Room {0} for {1}. Check in with the Accommodation Officer.").format(r.room_number, doc.academic_year))
	return doc.name


def queue(academic_year: str | None = None) -> list[dict]:
	"""Waiting applications in scope, in the order they are placed: priority, then who applied first"""
	academic_year = academic_year or _current_year()
	rows = frappe.get_list(
		"Residence Application",
		filters={"academic_year": academic_year, "status": APPLIED},
		fields=["name", "student", "student_name", "campus", "priority", "first_year", "needs_accessible", "distance_km", "preferred_residence", "applied_on", "note"],
		limit=0,
	)
	for r in rows:
		r["priority"] = priority(r)
	return sorted(rows, key=lambda r: (-r["priority"], str(r.applied_on)))


def allocate_all(academic_year: str | None = None) -> dict:
	"""Every waiting application in scope, by priority, into the first free bed that fits: the preferred residence first,
	an accessible room first for a student who needs one. Those left over stay waiting."""
	require_officer()
	academic_year = academic_year or _current_year()
	homes = residences(academic_year)
	placed, left = 0, 0
	for app in queue(academic_year):
		options = []
		for res in homes:
			if res.disabled:
				continue
			for room in res["rooms"]:
				if room.disabled or room["taken"] >= cint(room.beds) or not _fits(room, res, app):
					continue
				options.append((res.name != app.preferred_residence, not (room.accessible and app.needs_accessible), bool(room.accessible and not app.needs_accessible), res.residence_name, room.room_number, room))
		if not options:
			left += 1
			continue
		room = sorted(options, key=lambda o: o[:5])[0][-1]
		allocate(app.name, room.name)
		room["taken"] += 1
		placed += 1
	return {"placed": placed, "waiting": left}


def not_placed(name: str, note: str):
	require_officer()
	doc = frappe.get_doc("Residence Application", name)
	if doc.status != APPLIED:
		frappe.throw(_("Only a waiting application is closed this way"))
	doc.status = NOT_PLACED
	doc.note = (note or "").strip() or doc.note
	_save(doc)
	_tell(doc, _("No residence place for {0}").format(doc.academic_year), doc.note or _("Every bed is taken."))


# --- living in residence -------------------------------------------------------------------------------------


def check_in(name: str):
	require_officer()
	doc = frappe.get_doc("Residence Application", name)
	if doc.status != ALLOCATED:
		frappe.throw(_("Only an allocated student checks in"))
	if rules.text("residence_fee_when") == "On check-in":
		_charge(doc)
	doc.update({"status": CHECKED_IN, "checked_in_on": nowdate()})
	_save(doc)


def check_out(name: str, damage: float = 0, note: str | None = None):
	require_officer()
	from educore.finance import charges, clearance

	doc = frappe.get_doc("Residence Application", name)
	if doc.status != CHECKED_IN:
		frappe.throw(_("Only a resident checks out"))
	damage = flt(damage, 2)
	if damage < 0:
		frappe.throw(_("The damage charge cannot be negative"))
	if damage and not (note or "").strip():
		frappe.throw(_("Say what was damaged"))
	doc.update({"status": CHECKED_OUT, "checked_out_on": nowdate(), "damage_amount": damage, "damage_note": (note or "").strip() or None})
	if damage:
		doc.damage_invoice = charges.invoice(doc.student, doc.campus, DAMAGE_ITEM, _("Damage to residence room"), damage, _("Residence application {0}: {1}").format(doc.name, doc.damage_note))
		if rules.on("residence_damage_hold"):
			clearance.place(doc.student, _("Unpaid residence damage ({0})").format(doc.name), clearance.ACCOMMODATION)
	_save(doc)


def lift_paid_damage_holds():
	"""Daily: an Accommodation hold for damage that is now paid is lifted"""
	from educore.finance import charges, clearance

	for hold in frappe.get_all("Student Hold", filters={"office": clearance.ACCOMMODATION, "status": clearance.ACTIVE}, fields=["name", "reason"]):
		app = next((a for a in frappe.get_all("Residence Application", filters={"damage_invoice": ("is", "set")}, fields=["name", "damage_invoice"]) if f"({a.name})" in (hold.reason or "")), None)
		if app and not charges.unpaid(app.damage_invoice):
			clearance.lift(hold.name, _("The damage charge is paid"), clearance.ACCOMMODATION)


def residents(academic_year: str | None = None) -> list[dict]:
	academic_year = academic_year or _current_year()
	return frappe.get_list(
		"Residence Application",
		filters={"academic_year": academic_year, "status": ("in", (ALLOCATED, CHECKED_IN, CHECKED_OUT))},
		fields=["name", "student", "student_name", "status", "residence", "room", "fee_invoice", "checked_in_on", "checked_out_on", "damage_amount", "damage_note"],
		order_by="residence asc, room asc",
		limit=0,
	)


def students_in_residence_records() -> list[str]:
	"""Students the Accommodation Officer may read: applicants and residents (any year, not withdrawn)"""
	return frappe.get_all("Residence Application", filters={"status": ("!=", WITHDRAWN)}, pluck="student", distinct=True)
