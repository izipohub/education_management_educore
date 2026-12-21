"""The library's holds: unreturned books and unpaid fines keep a student from registering, from a transcript and from
graduating (educore.finance.clearance), and, where the university says so, from cancelling their studies.

- The Librarian places a Library hold with the reason, and lifts it with a note, from the Library holds screen or
  the student's record. The Librarian sees who the student is and their holds, nothing else of the record.
- A library system (for example Koha) can report a student's position with the Librarian's API key: books still
  out and fines owed. A hold is placed when books are out or the fines reach the university's amount, and the
  hold it placed is lifted when both are cleared. A hold the Librarian placed by hand is never lifted that way.
- Whether the library places holds at all, whether a hold stops a cancellation and the amount of fines that places
  one are the university's (Institution Settings, educore.institution.rules).
"""

import frappe
from frappe import _
from frappe.utils import cint, flt

from educore.finance import clearance
from educore.institution import rules
from educore.institution import money

ROLES = clearance.OFFICE_ROLES[clearance.LIBRARY]
#: how a hold placed from the library system's report starts, so that a later report lifts only its own
SYSTEM = "Library system: "


def _require():
	if not set(frappe.get_roles()) & set(ROLES):
		frappe.throw(_("The library's holds are the Librarian's"), frappe.PermissionError)
	if not rules.on("library_holds_on"):
		frappe.throw(_("The university does not take library holds"))


def _student(student_id: str) -> str:
	name = frappe.db.get_value("Student", (student_id or "").strip())
	if not name:
		frappe.throw(_("No student {0}").format(student_id))
	frappe.get_doc("Student", name).check_permission("read")  # the Librarian's campus
	return name


def holds() -> list[dict]:
	_require()
	rows = frappe.get_all(
		"Student Hold",
		filters={"office": clearance.LIBRARY, "status": clearance.ACTIVE},
		fields=["name", "student", "reason", "placed_by", "placed_on"],
		order_by="placed_on desc",
		limit=500,
	)
	visible = set(frappe.get_list("Student", filters={"name": ("in", [r.student for r in rows] or [""])}, pluck="name", limit=0))
	return [
		{
			**r,
			"placed_on": str(r.placed_on),
			"student_name": frappe.db.get_value("Student", r.student, "student_name"),
			"placed_by_name": frappe.db.get_value("User", r.placed_by, "full_name") or r.placed_by,
		}
		for r in rows
		if r.student in visible
	]


def place(student_id: str, reason: str) -> str:
	_require()
	return clearance.place(_student(student_id), reason, clearance.LIBRARY)


def lift(hold: str, note: str):
	_require()
	student = frappe.db.get_value("Student Hold", hold, "student")
	if not student:
		frappe.throw(_("Unknown hold {0}").format(hold))
	_student(student)
	clearance.lift(hold, note, clearance.LIBRARY)


def report(student_id: str, books_out: int | str = 0, fines: float | str = 0) -> dict:
	"""The library system's report of one student: place the hold it calls for, or lift the one it placed"""
	_require()
	student = _student(student_id)
	books, owed = cint(books_out), flt(fines, 2)
	if books < 0 or owed < 0:
		frappe.throw(_("Books out and fines are not below nothing"))
	threshold = flt(rules.number("library_fine_hold_from"))
	due = books > 0 or (owed > 0 and owed >= threshold)
	mine = frappe.get_all(
		"Student Hold",
		filters={"student": student, "office": clearance.LIBRARY, "status": clearance.ACTIVE, "reason": ("like", f"{SYSTEM}%")},
		pluck="name",
	)
	if due and not mine:
		parts = []
		if books:
			parts.append(_("{0} books not returned").format(books))
		if owed > 0:
			parts.append(_("fines of {0}").format(money.fmt(owed)))
		clearance.place(student, SYSTEM + ", ".join(parts), clearance.LIBRARY)
		return {"student": student, "hold": "placed"}
	if not due and mine:
		for name in mine:
			clearance.lift(name, _("The library system reports nothing owed"), clearance.LIBRARY)
		return {"student": student, "hold": "lifted"}
	return {"student": student, "hold": "unchanged"}


def stops_cancellation(student: str) -> list[str]:
	"""The library holds that stop a cancellation of studies, where the university says so"""
	if not (rules.on("library_holds_on") and rules.on("library_hold_blocks_cancellation")):
		return []
	return frappe.get_all("Student Hold", filters={"student": student, "office": clearance.LIBRARY, "status": clearance.ACTIVE}, pluck="reason")
