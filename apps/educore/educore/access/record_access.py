"""Who opened a student's record, for the Internal Auditor (the access audit).

Each time staff open a student record the opening is kept (Student Record Access): who, when, which parts of the
record their role let them see, and whether it was ICT viewing as them (View as). The same person opening the same
record again within the hour is one opening, so the log shows who looked, not every click.
"""

import frappe
from frappe.utils import add_to_date, now_datetime

#: openings by the same person of the same record within this many minutes are one
WINDOW_MINUTES = 60


def record(student: str, student_name: str, parts) -> None:
	user = frappe.session.user
	if user in ("Administrator", "Guest"):
		return
	since = add_to_date(now_datetime(), minutes=-WINDOW_MINUTES)
	if frappe.db.exists("Student Record Access", {"student": student, "viewer": user, "viewed_at": (">=", since)}):
		return
	from educore.access.view_as import viewing_by

	frappe.get_doc(
		{
			"doctype": "Student Record Access",
			"student": student,
			"student_name": student_name,
			"viewer": user,
			"viewer_name": frappe.utils.get_fullname(user),
			"viewed_at": now_datetime(),
			"parts": ", ".join(sorted(parts)),
			"viewing_by": viewing_by(),
		}
	).insert(ignore_permissions=True, ignore_links=True)
	# kept, though a record is opened with GET (Frappe commits GET requests only when asked)
	frappe.local.flags.commit = True
