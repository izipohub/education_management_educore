"""A special examination's mark had the supplementary examination's field, and nothing said which second sitting was
published: the special mark moves to its own field, and a published second sitting is recorded, so that a special in
the supplementary band can be followed by a supplementary (educore.academics.results)"""

import frappe


def execute():
	rows = frappe.db.sql(
		"""select e.name, e.special_granted, e.supp_exam_mark, e.first_result, ms.supp_status
		from `tabMark Sheet Entry` e join `tabMark Sheet` ms on ms.name = e.parent
		where e.parenttype = 'Mark Sheet' and (e.special_granted = 1 or coalesce(e.first_result, '') != '')""",
		as_dict=True,
	)
	for r in rows:
		values = {}
		if r.special_granted and (r.supp_exam_mark or "").strip():
			values.update({"special_exam_mark": r.supp_exam_mark, "supp_exam_mark": None})
		# a first result is only kept once a second sitting's result is published
		if r.first_result and r.supp_status == "Published":
			values["published_sitting"] = "Special" if r.special_granted else "Supplementary"
		if values:
			frappe.db.set_value("Mark Sheet Entry", r.name, values, update_modified=False)
