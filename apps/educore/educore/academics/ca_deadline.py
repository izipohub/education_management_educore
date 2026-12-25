"""The CA closed before the examination (Examination Settings: ca_close_days).

Who may write a class's examination is decided when its CA closes (educore.academics.results.close_ca). A
lecturer who never closes it leaves every student on the examination's list, those barred included. So each day,
for the classes whose main examination paper is on a timetable and comes within the days the university sets:

- a CA with every mark in is closed, as the lecturer would close it, and the students barred are told;
- a CA with marks still missing stays open, and the class's lecturers are reminded of who is missing.

From the paper's day its examination marks wait for the CA to close (educore.api.v1.examinations.exam_marks_wait).
"""

import frappe
from frappe import _
from frappe.utils import add_days, cint, today

from educore import notifications
from educore.academics import results


def due() -> list[str]:
	"""Classes whose main examination falls within the days set, with their CA still open on a draft sheet"""
	days = cint(results.settings().get("ca_close_days"))
	if not days:
		return []
	return frappe.db.sql(
		"""select distinct p.student_group from `tabExamination Paper` p
		join `tabExamination Session` s on s.name = p.session
		join `tabMark Sheet` m on m.student_group = p.student_group
		where s.kind = 'Main' and p.exam_date between %(today)s and %(until)s
		and m.status = 'Draft' and coalesce(m.ca_closed, 0) = 0""",
		{"today": today(), "until": add_days(today(), days)},
		pluck=True,
	)


def close_due_ca() -> dict:
	"""From the scheduler, daily"""
	from educore.api.v1.examinations import close, exam_day

	closed, reminded = [], []
	for group in due():
		doc = frappe.get_doc("Mark Sheet", {"student_group": group})
		rules = results.rules_for(doc)
		if results.ca_only(rules):
			continue
		missing = [] if results.exam_only(rules) else [e.student_name or e.student for e in results.active(doc) if results.mark(e.ca_mark) is None]
		if missing:
			day = frappe.utils.formatdate(exam_day(group))
			notifications.to_lecturers(
				group,
				_("Close the CA before the examination: {0}").format(group),
				[
					_("The examination for {0} is on {1}. Its CA closes once every mark is in, and decides who may write it.").format(group, day),
					_("CA still missing for: {0}").format(", ".join(missing)),
				],
				doc,
				page="gradebook",
			)
			reminded.append(group)
			continue
		frappe.db.savepoint("ca_deadline")
		try:
			close(doc, automatic=True)
			closed.append(group)
		except frappe.ValidationError:
			frappe.db.rollback(save_point="ca_deadline")
			frappe.log_error(title=_("CA not closed before the examination: {0}").format(group))
	return {"closed": closed, "reminded": reminded}
