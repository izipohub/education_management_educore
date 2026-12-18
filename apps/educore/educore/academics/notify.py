"""Emails to students about decisions on their studies.

Sent when Registration Settings say so (notify_students), to the student's login email (else their student email),
queued through Frappe's Email Queue with the deciding record as the reference, so each email also shows on that
record's timeline. Without an outgoing email account, a note goes on the timeline instead and the decision stands
(educore.admissions.notify._deliver).
"""

import frappe
from frappe import _
from frappe.utils import escape_html, formatdate

from educore.admissions.notify import _deliver, university

#: events a student may choose not to get by email (the rest are decisions about them: always emailed)
OPTIONAL = ("service_request_message", "exam_timetable_published", "class_moved")

#: event: (subject, paragraphs, page in the app, office signing); {placeholders} are filled from the caller
TEMPLATES = {
	"particulars_corrected": (
		"Your student record is corrected",
		[
			"Dear {first_name},",
			"The Registry corrected your particulars on your student record: {changes}.",
			"Documents issued from now on carry the corrected particulars. If you hold a transcript or certificate issued "
			"before the correction, ask the Registry through Student enquiries to reissue it.",
		],
		"my-studies",
		"Office of the Registrar",
	),
	"registration_approved": (
		"Registration {academic_year} approved",
		[
			"Dear {first_name},",
			"Your registration for {academic_year} in the {programme} is approved. Your fees for the year are on your "
			"fee statement, and your proof of registration is on My studies.",
		],
		"my-studies",
		"Faculty Office",
	),
	"registration_returned": (
		"Registration {academic_year}: changes needed",
		[
			"Dear {first_name},",
			"The faculty officer has returned your registration for {academic_year}: {note}",
			"Please make the change and submit your registration again.",
		],
		"registration",
		"Faculty Office",
	),
	"course_change_approved": (
		"Course change approved",
		["Dear {first_name},", "Your course change is approved: {changes}."],
		"registration",
		"Faculty Office",
	),
	"course_change_declined": (
		"Course change declined",
		["Dear {first_name},", "Your course change ({changes}) is declined: {note}"],
		"registration",
		"Faculty Office",
	),
	"interruption_approved": (
		"Interruption of studies approved",
		[
			"Dear {first_name},",
			"Your request to interrupt your studies is approved, with {last_day} as your last day attending. You "
			"register again for {return_year}.",
			"The Finance Office will contact you about any fees.",
		],
		"my-studies",
		"Office of the Registrar",
	),
	"cancellation_approved": (
		"Cancellation of studies approved",
		[
			"Dear {first_name},",
			"Your request to cancel your studies is approved, with {last_day} as your last day attending. To study "
			"again, you apply again.",
			"The Finance Office will contact you about any fees.",
		],
		"my-studies",
		"Office of the Registrar",
	),
	"transfer_approved": (
		"Campus transfer approved",
		[
			"Dear {first_name},",
			"Your move to {to_campus} is approved. You register there from {from_year}, and its Registry and Finance "
			"Office now look after your studies.",
		],
		"my-studies",
		"Office of the Registrar",
	),
	"studies_request_declined": (
		"Change to your studies declined",
		["Dear {first_name},", "Your request to {what} is declined: {note}"],
		"my-studies",
		"Office of the Registrar",
	),
	"transcript_issued": (
		"Official transcript issued",
		["Dear {first_name},", "Your official transcript is issued. {how}"],
		"my-studies",
		"Office of the Registrar",
	),
	"transcript_declined": (
		"Official transcript not issued",
		["Dear {first_name},", "Your request for an official transcript is declined: {note}"],
		"my-studies",
		"Office of the Registrar",
	),
	"disciplinary_hearing": (
		"Disciplinary hearing",
		[
			"Dear {first_name},",
			"You are called to a disciplinary hearing on {when}, at {venue}.",
			"You are charged with: {charge}",
			"You may bring a witness and anything that supports your account. Contact Student Affairs with any question.",
		],
		"my-studies",
		"Student Affairs",
	),
	"disciplinary_decided": (
		"Disciplinary decision",
		["Dear {first_name},", "The decision in your disciplinary case: {outcome}.", "Reasons: {reasons}", "{appeal}"],
		"my-studies",
		"Student Affairs",
	),
	"disciplinary_appeal_decided": (
		"Your disciplinary appeal",
		["Dear {first_name},", "The {body} has decided your appeal: it is {outcome}. The decision now stands as: {now}.", "Reasons: {reasons}"],
		"my-studies",
		"Office of the Registrar",
	),
	"service_request_message": (
		"Your enquiry: {category}",
		["Dear {first_name},", "The {office} office wrote about your enquiry ({category}):", "{message}", "Reply on Requests in EduCore."],
		"my-studies/requests",
		"{office}",
	),
	"service_request_resolved": (
		"Your enquiry is resolved: {category}",
		["Dear {first_name},", "Your enquiry ({category}) is resolved. {note}"],
		"my-studies/requests",
		"{office}",
	),
	"service_request_declined": (
		"Your enquiry is declined: {category}",
		["Dear {first_name},", "Your enquiry ({category}) is declined: {note}"],
		"my-studies/requests",
		"{office}",
	),
	"results_published": (
		"Results published",
		["Dear {first_name},", "Your results for {courses} are published.", "They are on My studies."],
		"my-studies",
		"Examinations Office",
	),
	"supplementary_published": (
		"Supplementary examination results published",
		["Dear {first_name},", "Your result for {courses} after the supplementary sitting is published.", "It is on My studies."],
		"my-studies",
		"Examinations Office",
	),
	"exam_not_admitted": (
		"Examination admission: {courses}",
		[
			"Dear {first_name},",
			"Your continuous assessment for {courses} is closed, and you are not admitted to the examination: {reason}.",
			"If you think this is wrong, raise a results query with the Examinations Office before the examination.",
		],
		"my-studies",
		"Examinations Office",
	),
	"result_amended": (
		"Result changed: {courses}",
		[
			"Dear {first_name},",
			"After a {kind}, your result for {courses} is now {result}{mark}. The examination board approved the change.",
			"It is on My studies.",
		],
		"my-studies",
		"Examinations Office",
	),
	"result_amendment_declined": (
		"Your {kind} for {courses}",
		["Dear {first_name},", "Your {kind} for {courses} was considered, and your result stays as it is: {note}"],
		"my-studies",
		"Examinations Office",
	),
	"exam_timetable_published": (
		"Your examination timetable: {session}",
		[
			"Dear {first_name},",
			"The timetable for {session} is published. You write {count}: {papers}.",
			"Your rooms and times are on My studies; check them again before each paper.",
		],
		"my-studies",
		"Examinations Office",
	),
	"exam_paper_moved": (
		"Examination moved: {code}",
		[
			"Dear {first_name},",
			"Your {code} paper in {session} has moved. It was {was}; it is now {now}.",
			"Your rooms and times are on My studies.",
		],
		"my-studies",
		"Examinations Office",
	),
	"class_moved": (
		"Timetable change: {code}",
		["Dear {first_name},", "{change}", "Your week is on My studies."],
		"my-studies/timetable",
		"Timetable Office",
	),
	"fee_waiver_approved": (
		"Fee waiver approved",
		["Dear {first_name},", "A waiver of {amount} on your fees is approved: {reason}.", "It is on your fee statement."],
		"my-studies",
		"Finance Office",
	),
	"programme_completed": (
		"Programme completed: {programme}",
		[
			"Dear {first_name},",
			"Congratulations. The completion of your {programme} was approved by the {reference} on {completed_on}.",
			"The Office of the Registrar will contact you about the graduation ceremony and your certificate.",
		],
		"my-studies",
		"Office of the Registrar",
	),
	"result_recognised": (
		"Module recognised: {courses}",
		[
			"Dear {first_name},",
			"Your {kind} for {courses} was approved. It counts as a pass towards your programme, and you do not register for the module.",
			"It is on My studies.",
		],
		"my-studies",
		"Examinations Office",
	),
	"programme_completion_withdrawn": (
		"Programme completion withdrawn: {programme}",
		[
			"Dear {first_name},",
			"After a change to one of your results, you no longer meet the requirements of the {programme}. The {reference} withdrew its completion.",
			"Your record on My studies shows what is still outstanding. The Office of the Registrar can tell you more.",
		],
		"my-studies",
		"Office of the Registrar",
	),
}


def enabled() -> bool:
	return bool(frappe.get_cached_doc("Registration Settings").get("notify_students"))


def app_url(page: str) -> str:
	base = frappe.conf.get("educore_app_url") or frappe.utils.get_url()
	return f"{base.rstrip('/')}/{page}"


def _recipient(student: str) -> tuple[str | None, str]:
	user, email, first, name = frappe.db.get_value("Student", student, ["user", "student_email_id", "first_name", "student_name"])
	return user or email, first or name


def render(event: str, first_name: str, **context) -> tuple[str, str]:
	subject, paragraphs, page, office = TEMPLATES[event]
	values = {k: escape_html(str(v)) if v is not None else "" for k, v in {"first_name": first_name, **context}.items()}
	body = "".join(f"<p>{_(p).format(**values)}</p>" for p in paragraphs)
	body += f'<p><a href="{app_url(page)}">{_("Open EduCore")}</a></p>'
	# the office signing: fixed, or the one handling the request ("{office}")
	body += f"<p>{_(office).format(**values)}<br>{escape_html(university())}</p>"
	return _(subject).format(**{k: str(v) for k, v in context.items()}), body


def send(student: str, event: str, record, **context):
	"""Queue the email for this event to the student, if the university emails students"""
	if not enabled():
		return
	recipient, first_name = _recipient(student)
	if not recipient:
		return
	subject, body = render(event, first_name, **context)
	# decisions on the student's studies are formal; a message or a timetable they may take in the app only
	_deliver(recipient, subject, body, record, formal=event not in OPTIONAL)


def date(value) -> str:
	return formatdate(value, "dd MMMM yyyy") if value else ""


def courses(names: list[str]) -> str:
	names = sorted(set(names))
	return names[0] if len(names) == 1 else _("{0} and {1}").format(", ".join(names[:-1]), names[-1])
