"""Completing a programme: whether a student meets the programme's requirements, from published results.

A student is eligible when every required course of the programme's curriculum is passed and the credits passed
on the curriculum reach the programme's total (Program.educore_credits; without one, the required courses alone
decide), and, in a programme with a research component, the research candidature is completed (its final copy
lodged: educore.academics.research). The Registrar confirms completion once the Senate (or the board it delegates to) has approved the award:
the Student's completion fields are set, and the academic record becomes final. A standing set by hand (On hold,
Excluded) holds the confirmation back.

The classification of the award (educore.academics.classification) is shown as it stands while the student
studies, and kept on the Student at completion.

A result changed after completion (educore.academics.amendments) can leave the requirements unmet, or change the
class of the award. The completion is then put under review: the award certificate waits, and the holder of the "graduation" approval keeps it (the
change does not affect the award) or withdraws it, with the Senate meeting that decided.
"""

import frappe
from frappe import _

from educore.registration import rules

ELIGIBLE, NOT_YET, COMPLETED = "Eligible", "Not yet", "Completed"
#: standings that hold back completion until the registry clears them
HELD = ("On hold", "Excluded")


def latest_programme(student: str) -> dict | None:
	return frappe.db.get_value(
		"Program Enrollment",
		{"student": student, "docstatus": 1},
		["program", "academic_year", "educore_year_of_study as year_of_study"],
		as_dict=True,
		order_by="academic_year desc, enrollment_date desc",
	)


def assess(curriculum: list[dict], results: dict[str, str], needed: int) -> dict:
	"""Where a student stands against a programme: credits passed on its curriculum, the required courses not yet
	passed, and whether that meets the requirements"""
	passed = {course for course, result in results.items() if result == "Pass"}
	credits = sum(c["credits"] for c in curriculum if c["course"] in passed)
	outstanding = [c["course_name"] for c in curriculum if c["required"] and c["course"] not in passed]
	return {
		"credits_passed": credits,
		"credits_needed": needed,
		"outstanding": outstanding,
		"meets": not outstanding and credits >= needed,
	}


def progress(student: str) -> dict:
	"""One student's progress towards completing their programme"""
	doc = frappe.db.get_value(
		"Student",
		student,
		["name", "student_name", "campus", "educore_academic_standing as standing", "educore_completed_on as completed_on",
		 "educore_completed_programme as completed_programme", "educore_completion_reference as reference",
		 "educore_completion_review as review", "educore_award_class as award_class", "educore_award_value as award_value"],
		as_dict=True,
	)
	enrolment = latest_programme(student) or {}
	program = doc.completed_programme or enrolment.get("program")
	out = {
		**doc,
		"completed_on": str(doc.completed_on) if doc.completed_on else None,
		"program": program,
		"year_of_study": enrolment.get("year_of_study"),
		"held": doc.standing if doc.standing in HELD else None,
	}
	if not program:
		return {**out, "status": NOT_YET, "credits_passed": 0, "credits_needed": 0, "outstanding": []}
	needed = frappe.get_cached_value("Program", program, "educore_credits") or 0
	out.update(assess(rules.curriculum(program, student), rules.results_by_course(student), needed))
	# a programme with a research component: completed only once its candidature is (educore.academics.research)
	from educore.academics import research

	out["research"] = research.for_completion(student, program)
	if out["research"] and not out["research"]["completed"]:
		out["outstanding"].append(research.outstanding_line(out["research"]))
		out["meets"] = False
	out["status"] = COMPLETED if doc.completed_on else ELIGIBLE if out.pop("meets") else NOT_YET
	# the classification: kept at completion, else as it stands
	from educore.academics import classification

	if doc.completed_on:
		out["award"] = {"classification": out.pop("award_class"), "summary": out.pop("award_value")}
	else:
		out.pop("award_class"), out.pop("award_value")
		live = classification.work_out(student, program)
		out["award"] = {"classification": (live or {}).get("classification"), "summary": classification.describe(live) or None}
	# financial clearance, which graduation needs where the university requires it (educore.finance.clearance)
	if out["status"] == ELIGIBLE:
		from educore.finance import clearance

		state = clearance.status(student)
		out["clearance"] = {"cleared": state["cleared"], "reasons": state["reasons"], "needed": clearance.graduation_needs_clearance()}
	return out


def confirm(student: str, reference: str, completed_on: str):
	"""Record the completion the Senate approved. Only an eligible student, not held back."""
	state = progress(student)
	if state["status"] == COMPLETED:
		frappe.throw(_("{0} has completed {1} already").format(state["student_name"], state["program"]))
	if state["status"] != ELIGIBLE:
		frappe.throw(_("{0} does not yet meet the requirements of {1}").format(state["student_name"], state["program"]))
	if state["held"]:
		frappe.throw(_("{0} is {1}: clear that first").format(state["student_name"], state["held"].lower()))
	from educore.finance.clearance import require_for_graduation

	require_for_graduation(student, state["student_name"])
	frappe.db.set_value(
		"Student",
		student,
		{"educore_completed_on": completed_on, "educore_completed_programme": state["program"], "educore_completion_reference": reference},
	)
	from educore.academics import classification

	classification.keep(student)
	from educore.academics import notify

	notify.send(
		student, "programme_completed", frappe.get_doc("Student", student),
		programme=state["program"], reference=reference, completed_on=notify.date(completed_on),
	)


def revisit(student: str, why: str) -> bool:
	"""After a result changed: a completed student who no longer meets the programme's requirements has the
	completion put under review, and those who confirm completions are told. True when it was."""
	state = progress(student)
	if state["status"] != COMPLETED:
		return False
	needed = frappe.get_cached_value("Program", state["program"], "educore_credits") or 0
	now = assess(rules.curriculum(state["program"], student), rules.results_by_course(student), needed)
	from educore.academics import classification

	kept = state["award"]["classification"]
	live = (classification.work_out(student, state["program"]) or {}).get("classification")
	if now["meets"] and (not kept or live == kept):
		return False
	if now["meets"]:
		review = _("{0}. The award would now be {1}, not {2}").format(why, live or _("unclassified"), kept)
	else:
		missing = ", ".join(now["outstanding"]) or _("{0} of {1} credits").format(now["credits_passed"], needed)
		review = _("{0}. Not met now: {1}").format(why, missing)
	frappe.db.set_value("Student", student, "educore_completion_review", review)
	frappe.get_doc("Student", student).add_comment("Info", _("Completion under review: {0}").format(review))
	from educore import notifications
	from educore.access import approvals

	for user in approvals.users_holding("graduation"):
		notifications.post(
			user,
			_("Completion to review: {0}").format(state["student_name"]),
			_("{0} completed the {1}, but {2}").format(state["student_name"], state["program"], review),
			"/graduation",
			frappe.get_doc("Student", student),
		)
	return True


def settle_review(student: str, keep: bool, reference: str):
	"""The completion under review kept, or withdrawn, as the Senate decided"""
	state = progress(student)
	if not state.get("review"):
		frappe.throw(_("{0}'s completion is not under review").format(state["student_name"]))
	reference = (reference or "").strip()
	if not reference:
		frappe.throw(_("Name the Senate meeting that decided"))
	doc = frappe.get_doc("Student", student)
	if keep:
		frappe.db.set_value("Student", student, "educore_completion_review", None)
		# the completion stands; its class follows the changed results
		from educore.academics import classification

		award = classification.keep(student)
		doc.add_comment("Info", _("Completion kept after review ({0}). Classification: {1}").format(reference, classification.describe(award) or _("not classified")))
		return
	frappe.db.set_value(
		"Student",
		student,
		{
			"educore_completed_on": None, "educore_completed_programme": None, "educore_completion_reference": None, "educore_completion_review": None,
			"educore_award_class": None, "educore_award_value": None,
		},
	)
	doc.add_comment("Info", _("Completion of the {0} withdrawn ({1}): {2}").format(state["program"], reference, state["review"]))
	from educore.academics import notify

	notify.send(student, "programme_completion_withdrawn", doc, programme=state["program"], reference=reference)
