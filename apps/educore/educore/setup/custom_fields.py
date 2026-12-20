"""EduCore's fields on upstream DocTypes, created after install and every migrate.

Faculties, schools and departments are nodes of ERPNext's Department tree, the one Education's Program and
Course and HR's Employee already link to (AGENT.md 5.1.1): University units → Faculty / School → Academic
Department. EduCore adds what that tree lacks: the kind of unit, a short code, and the campuses it works on.
"""

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

UNIT_TYPES = ("Faculty", "School", "Academic Department", "Administrative Division", "Support Unit")
#: Units that own programmes and courses
ACADEMIC_UNIT_TYPES = ("Faculty", "School", "Academic Department")
QUALIFICATION_TYPES = (
	"Certificate",
	"Diploma",
	"Bachelor's Degree",
	"Honours Degree",
	"Postgraduate Diploma",
	"Master's Degree",
	"Doctoral Degree",
)
#: Unit types that hold other units, and the types each may sit under
GROUP_UNIT_TYPES = ("Faculty", "School", "Administrative Division")
ALLOWED_PARENTS = {
	"Faculty": ("",),
	"School": ("", "Faculty"),
	"Academic Department": ("Faculty", "School"),
	"Administrative Division": ("",),
	"Support Unit": ("", "Administrative Division"),
}

def _purchase_request(after: str) -> dict:
	return {
		"fieldname": "educore_purchase_request",
		"label": "Purchase Request",
		"fieldtype": "Link",
		"options": "Purchase Request",
		"insert_after": after,
		"in_standard_filter": 1,
		"description": "The approved request this buys for.",
	}


CUSTOM_FIELDS = {
	"Department": [
		{
			"fieldname": "educore_unit_type",
			"label": "Unit Type",
			"fieldtype": "Select",
			"options": "\n" + "\n".join(UNIT_TYPES),
			"insert_after": "department_name",
			"in_list_view": 1,
			"in_standard_filter": 1,
			"description": "Faculties and schools hold academic departments; divisions hold support units.",
		},
		{
			"fieldname": "educore_unit_code",
			"label": "Unit Code",
			"fieldtype": "Data",
			"length": 12,
			"insert_after": "educore_unit_type",
			"unique": 1,
			"description": "Short code, e.g. FST for the Faculty of Science and Technology.",
		},
		{
			"fieldname": "educore_campuses",
			"label": "Campuses",
			"fieldtype": "Table MultiSelect",
			"options": "Unit Campus",
			"insert_after": "educore_unit_code",
			"description": "Campuses this unit works on. A faculty may span several campuses.",
		},
	],
	# Programmes: university-wide; which campus runs them, and how, is a Programme Offering
	"Program": [
		{
			"fieldname": "educore_programme_code",
			"label": "Programme Code",
			"fieldtype": "Data",
			"length": 12,
			"unique": 1,
			"insert_after": "program_abbreviation",
			"in_list_view": 1,
			"description": "e.g. BCS. Used in offering and student records; keep it stable.",
		},
		{
			"fieldname": "educore_qualification_section",
			"label": "Qualification",
			"fieldtype": "Section Break",
			"insert_after": "educore_programme_code",
		},
		{
			"fieldname": "educore_qualification_type",
			"label": "Qualification Type",
			"fieldtype": "Select",
			"options": "\n" + "\n".join(QUALIFICATION_TYPES),
			"insert_after": "educore_qualification_section",
			"in_standard_filter": 1,
		},
		{
			"fieldname": "educore_nqf_level",
			"label": "NQF Level",
			"fieldtype": "Int",
			"insert_after": "educore_qualification_type",
			"description": "Namibian Qualifications Framework level, 1 to 10.",
		},
		{
			"fieldname": "educore_qualification_column",
			"fieldtype": "Column Break",
			"insert_after": "educore_nqf_level",
		},
		{
			"fieldname": "educore_credits",
			"label": "Total Credits",
			"fieldtype": "Int",
			"insert_after": "educore_qualification_column",
		},
		{
			"fieldname": "educore_research",
			"label": "Research Component",
			"fieldtype": "Select",
			"options": "\nMini-dissertation\nDissertation\nThesis",
			"insert_after": "educore_credits",
			"description": "A programme with one is completed only once the candidate's final copy is lodged (Research candidatures).",
		},
		{
			"fieldname": "educore_duration_years",
			"label": "Minimum Duration (Years)",
			"fieldtype": "Float",
			"precision": "1",
			"insert_after": "educore_research",
			"description": "Full-time. Part-time and distance offerings may take longer.",
		},
		{
			"fieldname": "educore_entry_section",
			"label": "Entry Requirements",
			"fieldtype": "Section Break",
			"insert_after": "educore_duration_years",
		},
		{
			"fieldname": "educore_study_level",
			"label": "Level of Study",
			"fieldtype": "Select",
			"options": "Undergraduate\nPostgraduate",
			"default": "Undergraduate",
			"insert_after": "educore_entry_section",
			"in_standard_filter": 1,
			"description": "Which application pathways can choose it.",
		},
		{
			"fieldname": "educore_min_points",
			"label": "Minimum Points",
			"fieldtype": "Int",
			"insert_after": "educore_study_level",
			"depends_on": "eval:doc.educore_study_level != 'Postgraduate'",
			"description": "School leavers, on the university's points scale (Admission Settings), over the best subjects counted.",
		},
		{
			"fieldname": "educore_subject_requirements",
			"label": "Subject Requirements",
			"fieldtype": "Table",
			"options": "Programme Subject Requirement",
			"insert_after": "educore_min_points",
			"depends_on": "eval:doc.educore_study_level != 'Postgraduate'",
		},
		{
			"fieldname": "educore_prior_column",
			"fieldtype": "Column Break",
			"insert_after": "educore_subject_requirements",
		},
		{
			"fieldname": "educore_min_prior_nqf",
			"label": "Prior Qualification: NQF Level at Least",
			"fieldtype": "Int",
			"insert_after": "educore_prior_column",
			"description": "Postgraduate, advanced standing: e.g. 7 for an honours or master's that needs a bachelor's degree.",
		},
		{
			"fieldname": "educore_min_prior_average",
			"label": "Prior Qualification: Average at Least (%)",
			"fieldtype": "Percent",
			"insert_after": "educore_min_prior_nqf",
			"description": "Empty: no minimum average.",
		},
	],
	"Course": [
		{
			"fieldname": "educore_course_code",
			"label": "Course Code",
			"fieldtype": "Data",
			"length": 12,
			"unique": 1,
			"insert_after": "course_name",
			"in_list_view": 1,
			"description": "e.g. CMP1511.",
		},
		{
			"fieldname": "educore_practical_room",
			"label": "Practicals In",
			"fieldtype": "Select",
			"options": "\nLaboratory\nComputer laboratory\nLecture room\nHall",
			"insert_after": "educore_course_code",
			"description": "The kind of room the course's practicals need (the timetable checks it). Blank: a laboratory or computer laboratory.",
		},
		{
			"fieldname": "educore_credits",
			"label": "Credits",
			"fieldtype": "Int",
			"insert_after": "department",
			"in_list_view": 1,
		},
		{
			"fieldname": "educore_nqf_level",
			"label": "NQF Level",
			"fieldtype": "Int",
			"insert_after": "educore_credits",
		},
		# prerequisites: courses to pass first, wherever the course is taught (set by the faculty)
		{
			"fieldname": "educore_prerequisites",
			"label": "Prerequisites",
			"fieldtype": "Table",
			"options": "Course Prerequisite",
			"insert_after": "educore_nqf_level",
			"description": "Courses to pass before this one, in any programme that teaches it.",
		},
		# the module's own assessment scheme, where it differs from the university's (set by the faculty)
		{
			"fieldname": "educore_assessment_section",
			"label": "Assessment Scheme",
			"fieldtype": "Section Break",
			"insert_after": "educore_prerequisites",
			"collapsible": 1,
		},
		{
			"fieldname": "educore_own_scheme",
			"label": "Own Assessment Scheme",
			"fieldtype": "Check",
			"insert_after": "educore_assessment_section",
			"description": "Off: the university's CA weight, admission CA and sub-minimum (Examination Settings).",
		},
		{
			"fieldname": "educore_ca_weight",
			"label": "CA Weight (%)",
			"fieldtype": "Percent",
			"insert_after": "educore_own_scheme",
			"depends_on": "educore_own_scheme",
			"description": "100: assessed by CA only (no examination). 0: by examination only.",
		},
		{
			"fieldname": "educore_exam_admission_ca",
			"label": "CA for Examination Admission (%)",
			"fieldtype": "Percent",
			"insert_after": "educore_ca_weight",
			"depends_on": "educore_own_scheme",
		},
		{
			"fieldname": "educore_exam_subminimum",
			"label": "Examination Sub-minimum (%)",
			"fieldtype": "Percent",
			"insert_after": "educore_exam_admission_ca",
			"depends_on": "educore_own_scheme",
			"description": "The examination mark needed to pass, whatever the CA. 0: none.",
		},
	],
	# Admissions: an applicant applies for an offering (programme + campus + mode), not just a programme
	"Student Applicant": [
		{
			"fieldname": "educore_programme_offering",
			"label": "Programme Offering",
			"fieldtype": "Link",
			"options": "Programme Offering",
			"insert_after": "program",
			"in_list_view": 1,
			"description": "The programme at a campus, in a mode of study. Sets the programme.",
		},
		{
			"fieldname": "campus",
			"label": "Campus",
			"fieldtype": "Link",
			"options": "Campus",
			"fetch_from": "educore_programme_offering.campus",
			"read_only": 1,
			"insert_after": "educore_programme_offering",
			"in_standard_filter": 1,
		},
		{
			"fieldname": "educore_mode_of_study",
			"label": "Mode of Study",
			"fieldtype": "Data",
			"fetch_from": "educore_programme_offering.mode_of_study",
			"read_only": 1,
			"insert_after": "campus",
		},
		{
			"fieldname": "educore_decision_section",
			"label": "Admission Decision",
			"fieldtype": "Section Break",
			"insert_after": "educore_mode_of_study",
			"collapsible": 1,
		},
		{
			"fieldname": "educore_decision_reason",
			"label": "Decision Notes",
			"fieldtype": "Small Text",
			"insert_after": "educore_decision_section",
			"description": "Required to reject an application or withdraw an offer.",
		},
		{
			"fieldname": "educore_decision_column",
			"fieldtype": "Column Break",
			"insert_after": "educore_decision_reason",
		},
		{
			"fieldname": "educore_decided_by",
			"label": "Decided By",
			"fieldtype": "Link",
			"options": "User",
			"read_only": 1,
			"insert_after": "educore_decision_column",
		},
		{
			"fieldname": "educore_decided_on",
			"read_only": 1,
			"label": "Decided On",
			"fieldtype": "Datetime",
			"insert_after": "educore_decided_by",
		},
		{
			"fieldname": "educore_offer_section",
			"label": "Offer",
			"fieldtype": "Section Break",
			"insert_after": "educore_decided_on",
			"depends_on": "eval:['Approved','Declined','Lapsed','Admitted'].includes(doc.application_status)",
		},
		{
			"fieldname": "educore_offer_status",
			"label": "Offer Response",
			"fieldtype": "Select",
			"options": "\nAwaiting response\nAccepted\nDeclined\nLapsed",
			"read_only": 1,
			"in_standard_filter": 1,
			"insert_after": "educore_offer_section",
		},
		{
			"fieldname": "educore_offer_deadline",
			"label": "Respond By",
			"fieldtype": "Date",
			"insert_after": "educore_offer_status",
		},
		{
			"fieldname": "educore_offer_responded_on",
			"label": "Responded On",
			"fieldtype": "Datetime",
			"read_only": 1,
			"insert_after": "educore_offer_deadline",
		},
		{
			"fieldname": "educore_offer_reminded",
			"label": "Reminder Sent",
			"fieldtype": "Check",
			"read_only": 1,
			"insert_after": "educore_offer_responded_on",
		},
		{
			"fieldname": "educore_offer_column",
			"fieldtype": "Column Break",
			"insert_after": "educore_offer_reminded",
		},
		{
			"fieldname": "educore_offer_conditions",
			"label": "Offer Conditions",
			"fieldtype": "Small Text",
			"insert_after": "educore_offer_column",
			"description": "Shown in the offer letter, e.g. final results to be submitted by a date.",
		},
		{
			"fieldname": "educore_offer_decline_reason",
			"label": "Reason Declined",
			"fieldtype": "Small Text",
			"read_only": 1,
			"insert_after": "educore_offer_conditions",
		},
				# the online application (educore/admissions/application.py)
		{
			"fieldname": "educore_application_section",
			"label": "Online Application",
			"fieldtype": "Section Break",
			"insert_after": "educore_offer_decline_reason",
		},
		{
			"fieldname": "educore_applicant_user",
			"label": "Applicant's Login",
			"fieldtype": "Link",
			"options": "User",
			"read_only": 1,
			"insert_after": "educore_application_section",
		},
		{
			"fieldname": "educore_pathway",
			"label": "Pathway",
			"fieldtype": "Link",
			"options": "Admission Pathway",
			"in_standard_filter": 1,
			"insert_after": "educore_applicant_user",
		},
		{
			"fieldname": "educore_international",
			"label": "International Applicant",
			"fieldtype": "Check",
			"insert_after": "educore_pathway",
			"in_standard_filter": 1,
			"description": "Not a citizen or permanent resident of the home country (Admission Settings): other documents and fee.",
		},
		{
			"fieldname": "educore_submitted_on",
			"label": "Submitted On",
			"fieldtype": "Datetime",
			"read_only": 1,
			"insert_after": "educore_international",
		},
		{
			"fieldname": "educore_declaration",
			"label": "Declaration Accepted",
			"fieldtype": "Check",
			"read_only": 1,
			"insert_after": "educore_submitted_on",
			"description": "The applicant declared the information true and complete (their electronic signature).",
		},
		{
			"fieldname": "educore_choices",
			"label": "Programme Choices",
			"fieldtype": "Table",
			"options": "Applicant Choice",
			"insert_after": "educore_declaration",
		},
		{
			"fieldname": "educore_school_section",
			"label": "School and Results",
			"fieldtype": "Section Break",
			"insert_after": "educore_choices",
		},
		{
			"fieldname": "educore_secondary_school",
			"label": "Secondary School",
			"fieldtype": "Link",
			"options": "Secondary School",
			"insert_after": "educore_school_section",
		},
		{
			"fieldname": "educore_exam_number",
			"label": "Examination Number",
			"fieldtype": "Data",
			"insert_after": "educore_secondary_school",
		},
		{
			"fieldname": "educore_exam_year",
			"label": "Examination Year",
			"fieldtype": "Int",
			"insert_after": "educore_exam_number",
		},
		{
			"fieldname": "educore_points",
			"label": "Points",
			"fieldtype": "Int",
			"read_only": 1,
			"insert_after": "educore_exam_year",
			"in_list_view": 1,
		},
		{
			"fieldname": "educore_results",
			"label": "School Results",
			"fieldtype": "Table",
			"options": "Applicant School Result",
			"insert_after": "educore_points",
		},
		{
			"fieldname": "educore_background_section",
			"label": "Studies and Work",
			"fieldtype": "Section Break",
			"insert_after": "educore_results",
		},
		{
			"fieldname": "educore_prior_qualifications",
			"label": "Qualifications After School",
			"fieldtype": "Table",
			"options": "Applicant Prior Qualification",
			"insert_after": "educore_background_section",
		},
		{
			"fieldname": "educore_previous_student_number",
			"label": "Previous Student Number Here",
			"fieldtype": "Data",
			"insert_after": "educore_prior_qualifications",
			"description": "Re-admission: the student number they studied under.",
		},
		{
			"fieldname": "educore_employment",
			"label": "Employment",
			"fieldtype": "Table",
			"options": "Applicant Employment",
			"insert_after": "educore_previous_student_number",
		},
		{
			"fieldname": "educore_work_years",
			"label": "Years of Work",
			"fieldtype": "Float",
			"precision": "1",
			"read_only": 1,
			"insert_after": "educore_employment",
		},
		{
			"fieldname": "educore_referees",
			"label": "Referees",
			"fieldtype": "Table",
			"options": "Applicant Referee",
			"insert_after": "educore_work_years",
		},
		{
			"fieldname": "educore_fee_section",
			"label": "Application Fee",
			"fieldtype": "Section Break",
			"insert_after": "educore_referees",
		},
		{
			"fieldname": "educore_fee_amount",
			"label": "Fee",
			"fieldtype": "Currency",
			"options": "NAD",
			"read_only": 1,
			"insert_after": "educore_fee_section",
		},
		{
			"fieldname": "educore_fee_status",
			"label": "Fee Status",
			"fieldtype": "Select",
			"options": "Unpaid\nPaid\nWaived\nNot required",
			"default": "Unpaid",
			"read_only": 1,
			"insert_after": "educore_fee_amount",
			"in_standard_filter": 1,
		},
		{
			"fieldname": "educore_fee_paid_on",
			"label": "Paid On",
			"fieldtype": "Date",
			"read_only": 1,
			"insert_after": "educore_fee_status",
		},
		{
			"fieldname": "educore_fee_column",
			"fieldtype": "Column Break",
			"insert_after": "educore_fee_paid_on",
		},
		{
			"fieldname": "educore_fee_voucher",
			"label": "Fee Journal Entry",
			"fieldtype": "Link",
			"options": "Journal Entry",
			"read_only": 1,
			"insert_after": "educore_fee_column",
		},
		{
			"fieldname": "educore_fee_bank_transaction",
			"label": "Bank Statement Line",
			"fieldtype": "Link",
			"options": "Bank Transaction",
			"read_only": 1,
			"insert_after": "educore_fee_voucher",
		},
		{
			"fieldname": "educore_fee_note",
			"label": "Fee Note",
			"fieldtype": "Small Text",
			"read_only": 1,
			"insert_after": "educore_fee_bank_transaction",
			"description": "A waiver's reason, or why a payment could not be matched.",
		},
		{
			"fieldname": "educore_fee_receipt",
			"label": "Cashier Receipt",
			"fieldtype": "Data",
			"read_only": 1,
			"insert_after": "educore_fee_note",
			"description": "The receipt number written on a paper application: the fee counts as paid once Finance confirms it.",
		},
		{
			"fieldname": "educore_documents_section",
			"label": "Documents",
			"fieldtype": "Section Break",
			"insert_after": "educore_fee_receipt",
		},
		{
			"fieldname": "educore_documents",
			"label": "Documents",
			"fieldtype": "Table",
			"options": "Applicant Document",
			"insert_after": "educore_documents_section",
		},
		# the particulars Namibian universities ask on their forms (UNAM, NUST): identity, origin, contact, next of
		# kin, who pays, and support needed; the same for an online form and a paper one captured by staff
		{
			"fieldname": "educore_particulars_section",
			"label": "Particulars",
			"fieldtype": "Section Break",
			"insert_after": "educore_documents",
			"collapsible": 1,
		},
		{"fieldname": "educore_title", "label": "Title", "fieldtype": "Select", "options": "\nMr\nMs\nMrs\nDr\nProf", "insert_after": "educore_particulars_section"},
		{"fieldname": "educore_previous_surname", "label": "Previous Surname", "fieldtype": "Data", "insert_after": "educore_title", "description": "If changed, e.g. by marriage."},
		{"fieldname": "educore_marital_status", "label": "Marital Status", "fieldtype": "Select", "options": "\nSingle\nMarried\nDivorced\nWidowed", "insert_after": "educore_previous_surname"},
		{"fieldname": "educore_home_language", "label": "Home Language", "fieldtype": "Data", "insert_after": "educore_marital_status"},
		{"fieldname": "educore_home_town", "label": "Home Town", "fieldtype": "Data", "insert_after": "educore_home_language"},
		{
			"fieldname": "educore_region_of_origin",
			"label": "Region of Origin",
			"fieldtype": "Select",
			"options": "\nErongo\nHardap\nKaras\nKavango East\nKavango West\nKhomas\nKunene\nOhangwena\nOmaheke\nOmusati\nOshana\nOshikoto\nOtjozondjupa\nZambezi",
			"insert_after": "educore_home_town",
			"description": "Citizens: where they were born and grew up (national statistics).",
		},
		{
			"fieldname": "educore_minority_group",
			"label": "Designated Minority Group",
			"fieldtype": "Select",
			"options": "\nNone\nSan\nOvahimba\nOvazemba\nOvatue\nOvatjimba",
			"insert_after": "educore_region_of_origin",
			"description": "For equity statistics; a member attaches a full birth certificate and a sworn declaration.",
		},
		{"fieldname": "educore_identity_column", "fieldtype": "Column Break", "insert_after": "educore_minority_group"},
		{"fieldname": "educore_national_id", "label": "National ID Number", "fieldtype": "Data", "insert_after": "educore_identity_column"},
		{"fieldname": "educore_passport_number", "label": "Passport Number", "fieldtype": "Data", "insert_after": "educore_national_id"},
		{"fieldname": "educore_passport_expiry", "label": "Passport Expiry", "fieldtype": "Date", "insert_after": "educore_passport_number"},
		{"fieldname": "educore_study_permit", "label": "Study Permit Number", "fieldtype": "Data", "insert_after": "educore_passport_expiry", "description": "International applicants, once issued."},
		{"fieldname": "educore_alternative_phone", "label": "Other Phone", "fieldtype": "Data", "options": "Phone", "insert_after": "educore_study_permit"},
		{"fieldname": "educore_postal_address", "label": "Postal Address", "fieldtype": "Small Text", "insert_after": "educore_alternative_phone", "description": "Not a school or hostel address."},
		{
			"fieldname": "educore_kin_section",
			"label": "Next of Kin",
			"fieldtype": "Section Break",
			"insert_after": "educore_postal_address",
			"collapsible": 1,
			"description": "Contacted in an emergency.",
		},
		{"fieldname": "educore_kin_relationship", "label": "Relationship", "fieldtype": "Select", "options": "\nMother\nFather\nGuardian\nSpouse or partner\nOther", "insert_after": "educore_kin_section"},
		{"fieldname": "educore_kin_name", "label": "Full Name", "fieldtype": "Data", "insert_after": "educore_kin_relationship"},
		{"fieldname": "educore_kin_phone", "label": "Phone", "fieldtype": "Data", "options": "Phone", "insert_after": "educore_kin_name"},
		{"fieldname": "educore_kin_column", "fieldtype": "Column Break", "insert_after": "educore_kin_phone"},
		{"fieldname": "educore_kin_email", "label": "Email", "fieldtype": "Data", "options": "Email", "insert_after": "educore_kin_column"},
		{"fieldname": "educore_kin_address", "label": "Address", "fieldtype": "Small Text", "insert_after": "educore_kin_email"},
		{
			"fieldname": "educore_payer_section",
			"label": "Responsible for Fees",
			"fieldtype": "Section Break",
			"insert_after": "educore_kin_address",
			"collapsible": 1,
		},
		# the funding route (educore.admissions.funding): its documents and whether the application fee is paid
		{"fieldname": "educore_fee_payer", "label": "Who Pays", "fieldtype": "Link", "options": "Funding Route", "insert_after": "educore_payer_section"},
		{"fieldname": "educore_fee_payer_name", "label": "Name of Person or Institution", "fieldtype": "Data", "insert_after": "educore_fee_payer", "description": "E.g. NSFAF, an employer or a parent."},
		{"fieldname": "educore_payer_column", "fieldtype": "Column Break", "insert_after": "educore_fee_payer_name"},
		{"fieldname": "educore_fee_payer_email", "label": "Payer Email", "fieldtype": "Data", "options": "Email", "insert_after": "educore_payer_column"},
		{"fieldname": "educore_fee_payer_phone", "label": "Payer Phone", "fieldtype": "Data", "options": "Phone", "insert_after": "educore_fee_payer_email"},
		{
			"fieldname": "educore_support_section",
			"label": "Disability and Support",
			"fieldtype": "Section Break",
			"insert_after": "educore_fee_payer_phone",
			"collapsible": 1,
		},
		{"fieldname": "educore_disability", "label": "Has a Disability or Impairment", "fieldtype": "Check", "insert_after": "educore_support_section", "description": "For planning support only; not used in the decision."},
		{"fieldname": "educore_support_needs", "label": "Support Needed", "fieldtype": "Small Text", "insert_after": "educore_disability", "depends_on": "educore_disability"},
	],
	"Student": [
		{
			"fieldname": "campus",
			"label": "Home Campus",
			"fieldtype": "Link",
			"options": "Campus",
			"insert_after": "student_applicant",
			"in_standard_filter": 1,
			"description": "From the application; the campus responsible for the student's records.",
		},
		{
			"fieldname": "department",
			"label": "Faculty / Department",
			"fieldtype": "Link",
			"options": "Department",
			"read_only": 1,
			"insert_after": "campus",
			"in_standard_filter": 1,
			"description": "Of the student's current programme, from their latest enrolment.",
		},
		{
			"fieldname": "educore_standing_section",
			"label": "Academic Standing",
			"fieldtype": "Section Break",
			"insert_after": "department",
		},
		{
			"fieldname": "educore_academic_standing",
			"label": "Academic Standing",
			"fieldtype": "Select",
			"options": "Good standing\nProbation\nOn hold\nExcluded",
			"default": "Good standing",
			"in_standard_filter": 1,
			"insert_after": "educore_standing_section",
			"description": "On hold or Excluded: the student cannot register. Set by the faculty until examinations set it.",
		},
		{
			"fieldname": "educore_standing_note",
			"label": "Standing Note",
			"fieldtype": "Small Text",
			"insert_after": "educore_academic_standing",
			"description": "The reason, shown to the student.",
		},
	],
	# The curriculum: which year of study, and when, each course of a programme is taken
	"Program Course": [
		{
			"fieldname": "educore_year",
			"label": "Year of Study",
			"fieldtype": "Int",
			"in_list_view": 1,
			"insert_after": "course_name",
		},
		{
			"fieldname": "educore_semester",
			"label": "Semester",
			"fieldtype": "Select",
			"options": "Year\nSemester 1\nSemester 2",
			"default": "Year",
			"in_list_view": 1,
			"insert_after": "educore_year",
		},
	],
	# Each year's enrolment: on an offering, so campus and faculty users see their own students
	"Program Enrollment": [
		{
			"fieldname": "educore_programme_offering",
			"label": "Programme Offering",
			"fieldtype": "Link",
			"options": "Programme Offering",
			"insert_after": "program",
			"in_list_view": 1,
		},
		{
			"fieldname": "campus",
			"label": "Campus",
			"fieldtype": "Link",
			"options": "Campus",
			"fetch_from": "educore_programme_offering.campus",
			"read_only": 1,
			"insert_after": "educore_programme_offering",
			"in_standard_filter": 1,
		},
		{
			"fieldname": "educore_mode_of_study",
			"label": "Mode of Study",
			"fieldtype": "Data",
			"fetch_from": "educore_programme_offering.mode_of_study",
			"read_only": 1,
			"insert_after": "campus",
		},
		{
			"fieldname": "department",
			"label": "Faculty / Department",
			"fieldtype": "Link",
			"options": "Department",
			"fetch_from": "educore_programme_offering.department",
			"read_only": 1,
			"insert_after": "educore_mode_of_study",
		},
		{
			"fieldname": "educore_registration_section",
			"label": "Online Registration",
			"fieldtype": "Section Break",
			"insert_after": "department",
		},
		{
			"fieldname": "educore_registration_status",
			"label": "Registration Status",
			"fieldtype": "Select",
			"options": "\nDraft\nSubmitted\nReturned\nApproved",
			"read_only": 1,
			"in_standard_filter": 1,
			"insert_after": "educore_registration_section",
			"description": "A returning student's own registration (educore.registration). Empty: registered by staff.",
		},
		{
			"fieldname": "educore_year_of_study",
			"label": "Year of Study",
			"fieldtype": "Int",
			"read_only": 1,
			"insert_after": "educore_registration_status",
		},
		{
			"fieldname": "educore_submitted_on",
			"label": "Submitted On",
			"fieldtype": "Datetime",
			"read_only": 1,
			"insert_after": "educore_year_of_study",
		},
		{
			"fieldname": "educore_late",
			"label": "Late Registration",
			"fieldtype": "Check",
			"read_only": 1,
			"insert_after": "educore_submitted_on",
		},
		{
			"fieldname": "educore_registration_column",
			"fieldtype": "Column Break",
			"insert_after": "educore_late",
		},
		{
			"fieldname": "educore_reviewed_by",
			"label": "Reviewed By",
			"fieldtype": "Link",
			"options": "User",
			"read_only": 1,
			"insert_after": "educore_registration_column",
		},
		{
			"fieldname": "educore_review_note",
			"label": "Note to the Student",
			"fieldtype": "Small Text",
			"insert_after": "educore_reviewed_by",
			"description": "Why a registration was returned.",
		},
	],
	# Student fees: per offering, invoiced to the campus cost center (educore/finance/student_fees.py)
	"Fee Structure": [
		{
			"fieldname": "educore_programme_offering",
			"label": "Programme Offering",
			"fieldtype": "Link",
			"options": "Programme Offering",
			"insert_after": "program",
			"in_list_view": 1,
			"description": "Fees differ by campus and mode of study. Sets the programme and cost center.",
		},
		{
			"fieldname": "campus",
			"label": "Campus",
			"fieldtype": "Link",
			"options": "Campus",
			"fetch_from": "educore_programme_offering.campus",
			"read_only": 1,
			"insert_after": "educore_programme_offering",
			"in_standard_filter": 1,
		},
		# what the tuition follows (educore.finance.fee_basis): the year, or the student's courses
		{
			"fieldname": "educore_fee_basis",
			"label": "Tuition Charged",
			"fieldtype": "Select",
			"options": "Per year\nPer credit\nPer module",
			"default": "Per year",
			"insert_after": "campus",
			"description": "Per year: the fee lines below are the year's fees. Per credit or per module: the lines below are charged once and the tuition is worked out from the courses the student registers for.",
		},
		{
			"fieldname": "educore_tuition_category",
			"label": "Tuition Fee Category",
			"fieldtype": "Link",
			"options": "Fee Category",
			"default": "Tuition Fee",
			"insert_after": "educore_fee_basis",
			"depends_on": "eval:doc.educore_fee_basis && doc.educore_fee_basis != 'Per year'",
		},
		{
			"fieldname": "educore_unit_rate",
			"label": "Tuition per Credit or Module",
			"fieldtype": "Currency",
			"insert_after": "educore_tuition_category",
			"depends_on": "eval:doc.educore_fee_basis && doc.educore_fee_basis != 'Per year'",
		},
		{
			"fieldname": "educore_repeat_rate",
			"label": "Tuition for a Repeated Module",
			"fieldtype": "Currency",
			"insert_after": "educore_unit_rate",
			"depends_on": "eval:doc.educore_fee_basis && doc.educore_fee_basis != 'Per year'",
			"description": "Per credit or module, for a module the student has taken before and not passed. 0: the same as a first attempt.",
		},
	],
	"Sales Invoice": [
		{
			"fieldname": "campus",
			"label": "Campus",
			"fieldtype": "Link",
			"options": "Campus",
			"read_only": 1,
			"insert_after": "student",
			"in_standard_filter": 1,
		},
		{
			"fieldname": "educore_program_enrollment",
			"label": "Program Enrollment",
			"fieldtype": "Link",
			"options": "Program Enrollment",
			"read_only": 1,
			"insert_after": "campus",
		},
		{
			"fieldname": "educore_fee_structure",
			"label": "Fee Structure",
			"fieldtype": "Link",
			"options": "Fee Structure",
			"read_only": 1,
			"insert_after": "educore_program_enrollment",
		},
		# sponsors (educore.finance.sponsors): the credit note to the student and the invoice to the sponsor
		{
			"fieldname": "educore_sponsorship",
			"label": "Sponsorship",
			"fieldtype": "Link",
			"options": "Sponsorship",
			"read_only": 1,
			"insert_after": "educore_fee_structure",
		},
		{
			"fieldname": "educore_sponsored_student",
			"label": "Sponsored Student",
			"fieldtype": "Link",
			"options": "Student",
			"read_only": 1,
			"insert_after": "educore_sponsorship",
			"description": "On an invoice to a sponsor: the student whose fees it pays.",
		},
		# fee waivers (educore.finance.waivers): the credit note to the student
		{
			"fieldname": "educore_fee_waiver",
			"label": "Fee Waiver",
			"fieldtype": "Link",
			"options": "Fee Waiver",
			"read_only": 1,
			"insert_after": "educore_sponsored_student",
		},
		# a course change on fees per credit or module (educore.finance.fee_basis): the extra invoice or credit note
		{
			"fieldname": "educore_adjusts_enrollment",
			"label": "Course Change Fees For",
			"fieldtype": "Link",
			"options": "Program Enrollment",
			"read_only": 1,
			"insert_after": "educore_fee_waiver",
		},
		# withdrawing (educore.finance.refunds): the credit note for the share of the fees refunded
		{
			"fieldname": "educore_studies_request",
			"label": "Studies Request",
			"fieldtype": "Link",
			"options": "Studies Request",
			"read_only": 1,
			"insert_after": "educore_adjusts_enrollment",
		},
	],
	"Payment Entry": [
		{
			"fieldname": "campus",
			"label": "Campus",
			"fieldtype": "Link",
			"options": "Campus",
			"insert_after": "party_name",
			"in_standard_filter": 1,
			"description": "From the invoice paid: collections are reported per campus.",
		},
	],
	# Course groups: taught on a campus; campus users see their campus's groups
	"Student Group": [
		{
			"fieldname": "campus",
			"label": "Campus",
			"fieldtype": "Link",
			"options": "Campus",
			"insert_after": "group_based_on",
			"in_list_view": 1,
			"in_standard_filter": 1,
		},
		# the class's course in Moodle (educore.learning.moodle)
		{"fieldname": "educore_moodle_section", "label": "Moodle", "fieldtype": "Section Break", "insert_after": "instructors", "collapsible": 1},
		{"fieldname": "educore_moodle_course_id", "label": "Moodle Course ID", "fieldtype": "Int", "read_only": 1, "insert_after": "educore_moodle_section"},
		{"fieldname": "educore_moodle_synced_on", "label": "Synced With Moodle", "fieldtype": "Datetime", "read_only": 1, "insert_after": "educore_moodle_course_id"},
		{"fieldname": "educore_moodle_error", "label": "Moodle Error", "fieldtype": "Small Text", "read_only": 1, "insert_after": "educore_moodle_synced_on"},
		# who was on the class at the last sync: unchanged classes are not synced again every hour
		{"fieldname": "educore_moodle_signature", "label": "Moodle Sync Signature", "fieldtype": "Data", "read_only": 1, "hidden": 1, "insert_after": "educore_moodle_error"},
	],
	# lecturers: made automatically for every login with the Lecturer position (educore.academics.lecturers)
	"Instructor": [
		{
			"fieldname": "educore_user",
			"label": "Login",
			"fieldtype": "Link",
			"options": "User",
			"insert_after": "employee",
			"unique": 1,
			"in_standard_filter": 1,
			"description": "The lecturer's login. Their HR staff record is linked once HR adds it.",
		},
		{
			"fieldname": "educore_campuses",
			"label": "Campuses",
			"fieldtype": "Table MultiSelect",
			"options": "Unit Campus",
			"insert_after": "department",
			"description": "Campuses the lecturer teaches on.",
		},
	],
	# the roles EduCore last set on a position: an upgrade changes only a position the university has not changed
	"Role Profile": [
		{"fieldname": "educore_shipped", "label": "Roles EduCore Set", "fieldtype": "Small Text", "read_only": 1, "hidden": 1, "insert_after": "roles"},
	],
	"Room": [
		{
			"fieldname": "campus",
			"label": "Campus",
			"fieldtype": "Link",
			"options": "Campus",
			"insert_after": "room_name",
			"in_list_view": 1,
			"in_standard_filter": 1,
		},
		# timetables (educore.academics.timetable)
		{
			"fieldname": "educore_room_type",
			"label": "Room Type",
			"fieldtype": "Select",
			"options": "Lecture room\nLaboratory\nComputer laboratory\nHall",
			"default": "Lecture room",
			"insert_after": "campus",
			"in_list_view": 1,
		},
		{
			"fieldname": "educore_disabled",
			"label": "Not in Use",
			"fieldtype": "Check",
			"insert_after": "seating_capacity",
			"description": "Not offered for new timetable slots.",
		},
		# campus facilities (educore.facilities): what the room has, who looks after it, how it is booked
		{"fieldname": "educore_facilities_section", "label": "Facilities", "fieldtype": "Section Break", "insert_after": "educore_disabled"},
		{"fieldname": "educore_projector", "label": "Projector", "fieldtype": "Check", "insert_after": "educore_facilities_section"},
		{"fieldname": "educore_computers", "label": "Computers", "fieldtype": "Int", "insert_after": "educore_projector"},
		{"fieldname": "educore_whiteboard", "label": "Whiteboard", "fieldtype": "Check", "insert_after": "educore_computers"},
		{"fieldname": "educore_air_conditioning", "label": "Air Conditioning", "fieldtype": "Check", "insert_after": "educore_whiteboard"},
		{"fieldname": "educore_accessible", "label": "Wheelchair Access", "fieldtype": "Check", "insert_after": "educore_air_conditioning"},
		{"fieldname": "educore_booking_column", "fieldtype": "Column Break", "insert_after": "educore_accessible"},
		{
			"fieldname": "educore_responsible",
			"label": "Responsible",
			"fieldtype": "Link",
			"options": "Employee",
			"insert_after": "educore_booking_column",
			"description": "Told about the room's bookings and faults (a laboratory's technician).",
		},
		{
			"fieldname": "educore_needs_approval",
			"label": "Bookings Need Approval",
			"fieldtype": "Check",
			"insert_after": "educore_responsible",
			"description": "Bookings wait for the campus's Facilities Manager.",
		},
		{
			"fieldname": "educore_safety_rules",
			"label": "Safety Rules",
			"fieldtype": "Small Text",
			"insert_after": "educore_needs_approval",
			"description": "Shown to whoever books it, who confirms they have read them.",
		},
		{"fieldname": "educore_for_hire", "label": "Hired Out", "fieldtype": "Check", "insert_after": "educore_safety_rules"},
		{"fieldname": "educore_hire_rate", "label": "Hire Rate an Hour", "fieldtype": "Currency", "options": "NAD", "insert_after": "educore_for_hire", "depends_on": "educore_for_hire"},
	],
	# staff self-service (educore.staff)
	"Employee": [
		{
			"fieldname": "educore_national_id",
			"label": "National ID Number",
			"fieldtype": "Data",
			"insert_after": "passport_number",
			"description": "Changed by the staff member through HR, who verifies it.",
		},
	],
	"Leave Application": [
		{
			"fieldname": "educore_decision_note",
			"label": "Decision Note",
			"fieldtype": "Small Text",
			"insert_after": "leave_approver_name",
			"description": "Why the application was rejected, or a note with the approval.",
		},
	],
	# annual leave carried into the next cycle (Labour Act s23(5); educore.staff.leave)
	"Leave Allocation": [
		{
			"fieldname": "educore_carry_until",
			"label": "Carried Leave to Be Taken By",
			"fieldtype": "Date",
			"insert_after": "unused_leaves",
			"read_only": 1,
			"description": "Four months after the previous cycle ended, six with the staff member's written agreement; later if the warning was late.",
		},
		{
			"fieldname": "educore_carry_extended",
			"label": "Extended to Six Months",
			"fieldtype": "Check",
			"insert_after": "educore_carry_until",
			"read_only": 1,
		},
		{
			"fieldname": "educore_carry_agreement",
			"label": "Written Agreement to the Extension",
			"fieldtype": "Attach",
			"insert_after": "educore_carry_extended",
			"read_only": 1,
		},
		{
			"fieldname": "educore_carry_warned_on",
			"label": "Warned Before It Lapses On",
			"fieldtype": "Date",
			"insert_after": "educore_carry_agreement",
			"read_only": 1,
		},
	],
	# purchasing from an approved purchase request (educore.procurement.requests)
	"Request for Quotation": [_purchase_request("vendor")],
	"Supplier Quotation": [_purchase_request("supplier_name")],
	"Purchase Order": [_purchase_request("supplier_name")],
	# assets: their room, and their custodian's acknowledgement (educore.procurement.assets)
	"Asset": [
		{
			"fieldname": "educore_room",
			"label": "Room",
			"fieldtype": "Link",
			"options": "Room",
			"insert_after": "location",
			"allow_on_submit": 1,
			"description": "A room of the location's campus.",
		},
		{"fieldname": "educore_custodian_since", "label": "Custodian Since", "fieldtype": "Date", "insert_after": "custodian", "read_only": 1, "allow_on_submit": 1},
		{
			"fieldname": "educore_acknowledged_on",
			"label": "Custodian Acknowledged On",
			"fieldtype": "Datetime",
			"insert_after": "educore_custodian_since",
			"read_only": 1,
			"allow_on_submit": 1,
		},
		{"fieldname": "educore_last_verified", "label": "Last Verified", "fieldtype": "Date", "insert_after": "educore_acknowledged_on", "read_only": 1, "allow_on_submit": 1},
		# bookable by staff (educore.facilities.bookings)
		{"fieldname": "educore_pool_vehicle", "label": "Pool Vehicle", "fieldtype": "Check", "insert_after": "educore_last_verified", "allow_on_submit": 1, "read_only": 1},
		{"fieldname": "educore_lendable", "label": "Lent Out to Staff", "fieldtype": "Check", "insert_after": "educore_pool_vehicle", "allow_on_submit": 1, "read_only": 1},
	],
	"Asset Movement": [
		{"fieldname": "educore_approved_by", "label": "Approved By", "fieldtype": "Link", "options": "User", "insert_after": "reference_name", "read_only": 1, "allow_on_submit": 1},
	],
	"Asset Movement Item": [
		{"fieldname": "educore_target_room", "label": "To Room", "fieldtype": "Link", "options": "Room", "insert_after": "target_location", "in_list_view": 1},
	],
	"Location": [
		{"fieldname": "educore_campus", "label": "Campus", "fieldtype": "Link", "options": "Campus", "insert_after": "location_name", "read_only": 1},
	],
	# staff check-in on campus, or away with a reason (educore.staff.attendance)
	"Employee Checkin": [
		{"fieldname": "educore_campus", "label": "Campus", "fieldtype": "Link", "options": "Campus", "insert_after": "longitude", "read_only": 1},
		{
			"fieldname": "educore_distance",
			"label": "Distance from Campus (Metres)",
			"fieldtype": "Int",
			"insert_after": "educore_campus",
			"read_only": 1,
		},
		{"fieldname": "educore_accuracy", "label": "Location Accuracy (Metres)", "fieldtype": "Int", "insert_after": "educore_distance", "read_only": 1},
		{"fieldname": "educore_off_campus", "label": "Away from Campus", "fieldtype": "Check", "insert_after": "educore_accuracy", "read_only": 1},
		{"fieldname": "educore_reason", "label": "Reason for Being Away", "fieldtype": "Small Text", "insert_after": "educore_off_campus", "read_only": 1},
	],
}


#: (DocType, field, property, value, type): changes to upstream fields, as Property Setters
PROPERTY_SETTERS = (
	# an online application is a Draft until the applicant submits it (workflow "EduCore Admission Decision")
	("Student Applicant", "application_status", "options", "Draft\nApplied\nApproved\nRejected\nDeclined\nLapsed\nAdmitted", "Text"),
	("Student Applicant", "application_status", "default", "Draft", "Data"),
	# a draft has no offering yet; the first choice sets it, and submitting requires it
	("Student Applicant", "program", "reqd", "0", "Check"),
)


def _student_particulars() -> list[dict]:
	"""The applicant's particulars, on the Student too under the same names: Education's enroll_student copies
	same-named fields from the application, so they follow the student from registration on"""
	fields = CUSTOM_FIELDS["Student Applicant"]
	start = next(i for i, f in enumerate(fields) if f["fieldname"] == "educore_particulars_section")
	end = next(i for i, f in enumerate(fields) if f["fieldname"] == "educore_support_needs")
	copied = [dict(f) for f in fields[start : end + 1]]
	copied[0]["insert_after"] = "siblings"
	for f in copied:
		if f["fieldname"] in CONFIDENTIAL_STUDENT_FIELDS:
			f["permlevel"] = 1
	return copied


#: identity documents, minority status and disability: on the Student, readable only by the roles whose work needs
#: them (educore.setup.permissions.PERMLEVEL), not by every lecturer and academic officer who can open a student
CONFIDENTIAL_STUDENT_FIELDS = (
	"educore_minority_group",
	"educore_national_id",
	"educore_passport_number",
	"educore_passport_expiry",
	"educore_study_permit",
	"educore_disability",
	"educore_support_needs",
)


CUSTOM_FIELDS["Student"].extend(_student_particulars())
# completing the programme: confirmed by the Registrar from the graduation list (educore.api.v1.graduation)
CUSTOM_FIELDS["Student"].extend(
	[
		{"fieldname": "educore_completion_section", "label": "Completion", "fieldtype": "Section Break", "insert_after": "educore_accommodations", "collapsible": 1},
		{"fieldname": "educore_completed_on", "label": "Completed On", "fieldtype": "Date", "read_only": 1, "insert_after": "educore_completion_section"},
		{"fieldname": "educore_completed_programme", "label": "Programme Completed", "fieldtype": "Link", "options": "Program", "read_only": 1, "insert_after": "educore_completed_on"},
		{"fieldname": "educore_completion_reference", "label": "Approved By", "fieldtype": "Data", "read_only": 1, "insert_after": "educore_completed_programme", "description": "The Senate or board meeting that approved the award."},
		{"fieldname": "educore_completion_review", "label": "Completion Under Review", "fieldtype": "Small Text", "read_only": 1, "insert_after": "educore_completion_reference", "description": "A result changed after completion and the programme's requirements are no longer met: the Registrar keeps or withdraws the completion."},
		{"fieldname": "educore_award_class", "label": "Classification of the Award", "fieldtype": "Data", "read_only": 1, "insert_after": "educore_completion_review", "description": "The class of the award when completion was confirmed, under the rules then (Examination Settings)."},
		{"fieldname": "educore_award_value", "label": "Classification Measure", "fieldtype": "Data", "read_only": 1, "insert_after": "educore_award_class", "description": "The class with the average mark or GPA it rests on."},
	]
)
# the accommodations Student Affairs approved for a student (extra examination time, a reader, a seat near the
# front): what lecturers and invigilators provide, without the diagnosis behind it, which stays in the support part
# (permlevel 1). Its own permlevel, so lecturers read it for the students they teach and nothing else of support
# (educore.setup.permissions.PERMLEVEL, educore.api.v1.student_records.set_accommodations)
CUSTOM_FIELDS["Student"].extend(
	[
		{
			"fieldname": "educore_accommodations",
			"label": "Approved Accommodations",
			"fieldtype": "Small Text",
			"read_only": 1,
			"permlevel": 2,
			"insert_after": "educore_support_needs",
			"description": "What lecturers and invigilators provide, set by Student Affairs. No diagnosis or medical detail.",
		},
	]
)
# an adult student decides whether a guardian sees their records (educore.academics.student_access); set by the
# student in the app (educore.api.v1.student.share_with_guardian), never by staff or the guardian
CUSTOM_FIELDS["Student Guardian"] = [
	{
		"fieldname": "educore_shares_records",
		"label": "Student Shares Records",
		"fieldtype": "Check",
		"read_only": 1,
		"in_list_view": 1,
		"insert_after": "relation",
		"description": "The student lets this guardian see their results, attendance and fees. Under 18, the guardian sees them anyway.",
	},
	{"fieldname": "educore_shared_on", "label": "Shared or Withdrawn On", "fieldtype": "Datetime", "read_only": 1, "insert_after": "educore_shares_records"},
]
# interrupting or cancelling studies: decided by the Registry (educore.api.v1.studies_requests)
CUSTOM_FIELDS["Student"].extend(
	[
		{"fieldname": "educore_studies_section", "label": "Interrupted or Cancelled Studies", "fieldtype": "Section Break", "insert_after": "educore_completion_reference", "collapsible": 1},
		{"fieldname": "educore_left_on", "label": "Last Day Attending", "fieldtype": "Date", "read_only": 1, "insert_after": "educore_studies_section"},
		{"fieldname": "educore_interrupted_until", "label": "Returns In", "fieldtype": "Link", "options": "Academic Year", "read_only": 1, "insert_after": "educore_left_on", "description": "Interrupted studies: registers again from this academic year."},
		{"fieldname": "educore_left_reason", "label": "Note", "fieldtype": "Data", "read_only": 1, "insert_after": "educore_interrupted_until"},
	]
)


def sync():
	from frappe.custom.doctype.property_setter.property_setter import make_property_setter

	_pathway_select_to_link()
	_fee_payer_select_to_link()
	create_custom_fields(CUSTOM_FIELDS, update=True)
	for doctype, field, prop, value, prop_type in PROPERTY_SETTERS:
		make_property_setter(doctype, field, prop, value, prop_type, validate_fields_for_doctype=False)


def _pathway_select_to_link():
	"""The applicant's pathway was a Select (School leaver / International) before pathways were records. Frappe
	refuses to change a field's type through the form; both are the same varchar column, so the field record is
	converted once (educore.admissions.pathways.ensure_defaults then moves the old values)."""
	name = "Student Applicant-educore_pathway"
	if frappe.db.get_value("Custom Field", name, "fieldtype") == "Select":
		frappe.db.set_value("Custom Field", name, {"fieldtype": "Link", "options": "Admission Pathway", "default": None})
		frappe.clear_cache(doctype="Student Applicant")


def _fee_payer_select_to_link():
	"""Who pays was a Select before funding routes were records (educore.admissions.funding); converted the same way,
	on the application and the student (the patch funding_routes moved the old values)"""
	for doctype in ("Student Applicant", "Student"):
		name = f"{doctype}-educore_fee_payer"
		if frappe.db.get_value("Custom Field", name, "fieldtype") == "Select":
			frappe.db.set_value("Custom Field", name, {"fieldtype": "Link", "options": "Funding Route", "default": None})
			frappe.clear_cache(doctype=doctype)

# each person's Moodle user, kept once found so the hourly sync does not look them up again, and whether their
# account is suspended as a leaver (educore.learning.moodle)
for _doctype, _after in (("Student", "student_email_id"), ("Instructor", "employee")):
	CUSTOM_FIELDS.setdefault(_doctype, []).extend(
		[
			{"fieldname": "educore_moodle_user_id", "label": "Moodle User ID", "fieldtype": "Int", "read_only": 1, "hidden": 1, "insert_after": _after},
			{"fieldname": "educore_moodle_suspended", "label": "Moodle Account Suspended", "fieldtype": "Check", "read_only": 1, "hidden": 1, "insert_after": "educore_moodle_user_id"},
		]
	)
