app_name = "educore"
app_title = "EduCore"
app_publisher = "Izipo"
app_description = "University management on Frappe: institution, academics, students, finance, HR and campus"
app_email = "dev@izipo.health"
app_license = "GNU General Public License (v3)"

required_apps = ["erpnext", "hrms", "education"]

# Custom fields on upstream DocTypes (educore/setup/custom_fields.py), and roles and positions
# (educore/access/roles.py), kept as defined
after_install = "educore.setup.install.after_migrate"
after_migrate = "educore.setup.install.after_migrate"

# Students and guardians see only their own (their wards') records, as Education does for Student; lecturers
# see the students they teach, and a disciplinary or appeals committee's register is for its members
#: records about a student: a student or guardian sees only their own (educore.academics.student_access)
_STUDENT_RECORDS = ("Program Enrollment", "Sales Invoice", "Student Attendance", "Student Leave Application", "Assessment Result")
permission_query_conditions = {
	**{d: "educore.academics.student_access.query_conditions" for d in _STUDENT_RECORDS},
	"Guardian": "educore.academics.student_access.guardian_query_conditions",
	# a lecturer sees the students they teach (Education lets them see every student)
	# and a guardian an adult ward's record only with the student's consent
	"Student": [
		"educore.academics.student_access.lecturer_query_conditions",
		"educore.academics.student_access.student_query_conditions",
	],
	# a disciplinary or appeals committee's register is for its members (educore.institution.committees)
	"Committee Meeting": "educore.institution.committees.register_query_conditions",
	"Committee Resolution": "educore.institution.committees.register_query_conditions",
}
has_permission = {
	**{d: "educore.academics.student_access.has_permission" for d in _STUDENT_RECORDS},
	"Guardian": "educore.academics.student_access.guardian_has_permission",
	"Student": [
		"educore.academics.student_access.lecturer_has_permission",
		"educore.academics.student_access.student_has_permission",
	],
	"Committee Meeting": "educore.institution.committees.register_has_permission",
	"Committee Resolution": "educore.institution.committees.register_has_permission",
}

scheduler_events = {
	# application fees paid by EFT: match the imported bank statement to applications
	# and student fees, by student number
	"hourly": [
		"educore.admissions.fees.match_bank_transactions",
		"educore.finance.student_payments.match_bank_transactions",
		# and sponsors' payments, by sponsor number
		"educore.finance.sponsors.match_bank_transactions",
	],
	# classes, students and lecturers kept in Moodle, once ICT connects it: only changed classes, on the long queue
	"hourly_long": [
		"educore.learning.moodle.sync_all",
		# faults past their target: the Facilities Managers, then their line managers (educore.facilities.maintenance)
		"educore.facilities.maintenance.escalate",
	],
	# offers: reminders before the deadline, and unanswered offers lapse
	"daily": [
		"educore.admissions.offers.daily",
		# annual leave carried over: a written warning a month before it lapses (Labour Act s23(5))
		"educore.staff.leave.warn_carried_leave",
		# online payments given up while still pending at the bank: asked about again for a week
		"educore.finance.online_payments.recheck_expired",
		# leavers' logins close on their relieving date (educore.staff.access)
		"educore.staff.access.close_leavers",
		# and their Moodle accounts are suspended (educore.learning.moodle)
		"educore.learning.moodle.suspend_leavers",
		# events received by connected systems more than 90 days ago (educore.learning.events)
		"educore.learning.events.clear_old",
		# KodeBook's released grades fetched again, in case a webhook was missed (educore.learning.kodebook)
		"educore.learning.kodebook.fetch_all",
		"educore.facilities.residences.lift_paid_damage_holds",
		"educore.finance.corrections.review_arrangements",
		# a class's CA closed before its examination, or its lecturers reminded (Examination Settings)
		"educore.academics.ca_deadline.close_due_ca",
		# a student enquiry newly overdue: its office's head is told (educore.academics.service_requests)
		"educore.academics.service_requests.escalate_overdue",
		# where suspensions wait for the appeal: one not appealed in time acts (educore.academics.discipline)
		"educore.academics.discipline.act_after_appeal_time",
		# money paid ahead set against invoices still owing (educore.finance.advances)
		"educore.finance.advances.daily",
		# fee reminders: before an instalment falls due and while fees are overdue (educore.finance.reminders)
		"educore.finance.reminders.daily",
	],
	"cron": {
		# payments started on DPO's page and not yet known (educore.finance.online_payments)
		"*/10 * * * *": ["educore.finance.online_payments.check_open"],
		# each morning, on the university's working days: what waits for each member of staff (educore.notifications)
		"30 6 * * *": ["educore.notifications.morning_summary"],
		# events to connected systems whose next try has come (educore.learning.events)
		"*/2 * * * *": ["educore.learning.events.retry_due"],
	},
}

# Only back-office positions (Desk Access) and System Managers open the Desk; others go to the Vue app
before_request = [
	"educore.access.desk.redirect_from_desk",
	"educore.access.view_as.block_changes",
	# with passwords switched off, only the university's sign-in (educore.access.sign_in)
	"educore.access.sign_in.block_passwords",
]
# the university's sign-in admits only accounts in its email domains (educore.access.sign_in)
on_social_login = ["educore.access.sign_in.on_social_login"]
get_website_user_home_page = "educore.access.desk.website_user_home_page"

# class attendance without a holiday list, and a friendlier holiday message (educore.academics.attendance)
override_doctype_class = {"Student Attendance": "educore.academics.attendance.StudentAttendance"}

doc_events = {
	# Desk users get the back-office Module Profile; lecturers get their Instructor record
	"User": {
		"validate": "educore.access.desk.assign_module_profile",
		"on_update": "educore.academics.lecturers.on_user_update",
	},
	"User Permission": {"after_insert": "educore.academics.lecturers.on_user_permission_change"},
	"Employee": {
		# assets are handed over before a member of staff is marked as having left (educore.procurement.assets)
		# nobody changes their own bank account or identity numbers: HR verifies them (educore.staff.details)
		"validate": [
			"educore.staff.leave.no_self_permission",
			"educore.procurement.assets.check_leaving",
			"educore.staff.details.no_self_verified_changes",
		],
		# a leaver past their relieving date loses their login and positions (educore.staff.access)
		"on_update": ["educore.academics.lecturers.on_employee_update", "educore.staff.access.on_employee_update"],
	},
	# Faculties, schools and departments live in ERPNext's Department tree
	"Department": {"validate": "educore.institution.department.validate", "on_update": "educore.academics.assessment_types.on_department_update"},
	# A faculty's assessment types: one of each name per faculty
	"Assessment Type": {"validate": "educore.academics.assessment_types.validate"},
	# Programmes and courses belong to academic units, with codes, credits and NQF levels
	"Program": {"validate": "educore.academics.catalogue.validate_program"},
	"Course": {"validate": "educore.academics.catalogue.validate_course"},
	# Applicants, students and enrolments are on a programme offering: campus, mode, faculty
	"Student Applicant": {
		"validate": "educore.academics.students.validate_applicant",
		"on_update": "educore.admissions.notify.on_applicant_update",
	},
	# a student whose studies end (cancelled, completed) has the card withdrawn (educore.academics.cards)
	"Student": {
		"validate": "educore.academics.students.validate_student",
		"on_update": ["educore.academics.cards.on_student_update", "educore.learning.events.on_student_update"],
		# connected systems hear of new students and leavers (educore.learning.events)
		"after_insert": "educore.learning.events.on_student_insert",
	},
	"Program Enrollment": {
		"validate": "educore.academics.students.validate_enrollment",
		"on_submit": ["educore.academics.students.on_enrollment_submit", "educore.learning.events.on_enrolment_submit"],
		"on_cancel": "educore.learning.events.on_enrolment_cancel",
	},
	"Course Enrollment": {
		"after_insert": "educore.learning.events.on_course_enrolment_insert",
		"on_trash": "educore.learning.events.on_course_enrolment_trash",
	},
	# published results to connected systems (educore.learning.events)
	"Mark Sheet": {"on_update": "educore.learning.events.on_mark_sheet_update"},
	# Student fees per offering, invoiced on enrolment to the campus cost center
	"Fee Structure": {
		"validate": "educore.finance.student_fees.validate_fee_structure",
		"before_submit": "educore.finance.student_fees.before_submit_fee_structure",
	},
	"Payment Entry": {
		"validate": "educore.finance.student_fees.validate_payment",
		# a fee refund is paid once its payment is submitted (educore.finance.refunds)
		"on_submit": "educore.finance.refunds.on_payment",
		"on_cancel": "educore.finance.refunds.on_payment",
	},
	# no examination or class in a room closed or booked then (educore.facilities.rooms)
	"Examination Paper": {"validate": "educore.facilities.rooms.check_paper"},
	"Timetable Slot": {"validate": "educore.facilities.rooms.check_slot"},
	# each campus's asset location and stores
	"Campus": {"on_update": "educore.procurement.assets.ensure_campus"},
	# buying from an approved purchase request with its quotations (educore.procurement.orders)
	"Purchase Order": {
		"before_submit": "educore.procurement.orders.check_order",
		"on_submit": "educore.procurement.orders.order_changed",
		"on_cancel": "educore.procurement.orders.order_changed",
		"on_update_after_submit": "educore.procurement.orders.order_changed",
	},
	"Purchase Receipt": {"on_submit": "educore.procurement.orders.receipt_changed", "on_cancel": "educore.procurement.orders.receipt_changed"},
	"Purchase Invoice": {"on_submit": "educore.procurement.orders.receipt_changed", "on_cancel": "educore.procurement.orders.receipt_changed"},
	# assets: room on the campus, custody, moves, sales only once approved (educore.procurement.assets)
	"Asset": {"validate": "educore.procurement.assets.validate_asset"},
	"Asset Movement": {"validate": "educore.procurement.assets.movement_validate", "on_submit": "educore.procurement.assets.movement_submitted"},
	"Sales Invoice": {"before_submit": "educore.procurement.assets.check_sale", "on_submit": "educore.procurement.assets.sale_submitted"},
	# unpaid leave decided or taken back after its month was paid is corrected in the next payroll (educore.staff.payroll)
	"Leave Application": {
		"before_submit": "educore.staff.payroll.check_leave",
		"before_cancel": "educore.staff.payroll.check_leave",
		"on_submit": "educore.staff.payroll.leave_changed",
		"on_cancel": "educore.staff.payroll.leave_changed",
	},
}

# writing off or donating an asset only once its disposal is approved
override_whitelisted_methods = {
	"erpnext.assets.doctype.asset.depreciation.scrap_asset": "educore.procurement.assets.scrap_asset",
}
