import { isChunkError } from "@/core/api/connection";
import { BURSARY_ROLES } from "@/modules/bursaries/api";
import { CLAIM_ROLES } from "@/modules/claims/api";
import { CORRECTION_ROLES, COUNTER_ROLES } from "@/modules/fees/api";
import { MISCONDUCT_ROLES, REGISTER_ROLES } from "@/modules/integrity/api";
import { ANNOUNCEMENT_ROLES } from "@/modules/announcements/api";
import { PANEL_ROLES } from "@/modules/recruitment/api";
import { LIBRARY_ROLES } from "@/modules/library/api";
import { RESIDENCE_ROLES } from "@/modules/residences/api";
import { RULE_ROLES } from "@/modules/institution/rules";
import { CARD_ROLES } from "@/core/documents";
import { AUDIT_ROLES } from "@/modules/audit/api";
import { createRouter, createWebHistory } from "vue-router";
import { useSession } from "@/core/auth/session";
import { signInFor } from "@/core/auth/signInFor";
import { ADMISSION, CURRICULUM, EXAMS } from "@/core/auth/approvals";
import { HR_ROLES } from "@/modules/hr/api";
import { ROOM_ROLES } from "@/modules/facilities/api";
import { MANAGEMENT_ROLES } from "@/modules/management/api";
import { PAYROLL_ROLES } from "@/modules/hr/payroll";
import { ACCREDITATION_ROLES } from "@/modules/accreditation/api";
import { CURRICULUM_ROLES } from "@/modules/curriculum/api";
import { CATALOGUE_APPROVALS, CATALOGUE_ROLES } from "@/modules/catalogue/api";
import { ACCESS_APPROVALS, ACCESS_ROLES } from "@/modules/hr/access";
import { FEE_SETTINGS_ROLES, FINANCE_ROLES, PAYMENT_ROLES } from "@/modules/finance/api";
import { APPROVAL_ROLES, ASSESSMENT_TYPE_ROLES, EXAMINATION_ROLES } from "@/modules/examinations/api";
import { APPOINT_ROLES, EXAMINER_ROLES } from "@/modules/examinations/externalExaminers";
import { GRADUATION_ROLES } from "@/modules/graduation/api";
import { ICT_ROLES } from "@/modules/integrations/api";
import { ALLOCATION_ROLES } from "@/modules/teaching/allocation";
import { RECORD_ROLES } from "@/modules/records/api";
import { DECIDE_ROLES } from "@/modules/records/studiesRequests";
import { ISSUE_ROLES } from "@/modules/records/transcripts";
import { CATEGORY_ROLES, SERVICE_ROLES } from "@/modules/records/serviceRequests";
import { DISCIPLINE_ROLES } from "@/modules/records/discipline";
import { RESEARCH_ROLES } from "@/modules/records/research";
import { REGISTRATION_ROLES } from "@/modules/registration/groups";
import { STAFF_ROLES } from "@/modules/staff/api";
import { SPONSOR_ROLES } from "@/modules/finance/sponsors";
import { RETURN_ROLES } from "@/modules/institution/returns";
import { TIMETABLE_ROLES } from "@/modules/teaching/timetable";
import { CLEARANCE_ROLES } from "@/modules/finance/clearance";
import { REFUND_ROLES } from "@/modules/finance/refunds";
import { WAIVER_ROLES } from "@/modules/finance/waivers";

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: "/login",
      name: "login",
      component: () => import("@/modules/auth/LoginView.vue"),
      meta: { public: true, title: "Sign in" },
    },
    // applying: open to anyone
    {
      path: "/apply",
      name: "apply",
      component: () => import("@/modules/apply/ApplyLandingView.vue"),
      meta: { public: true, title: "Apply" },
    },
    {
      path: "/apply/register",
      name: "register",
      component: () => import("@/modules/apply/RegisterView.vue"),
      meta: { public: true, title: "Create an account" },
    },
    {
      path: "/",
      component: () => import("@/core/layouts/AppLayout.vue"),
      children: [
        { path: "", name: "home", component: () => import("@/modules/home/HomeView.vue"), meta: { title: "Home" } },
        {
          path: "university-rules",
          name: "university-rules",
          component: () => import("@/modules/institution/RulesView.vue"),
          meta: { title: "Rules", roles: RULE_ROLES },
        },
        {
          path: "bursaries",
          name: "bursaries",
          component: () => import("@/modules/bursaries/BursariesView.vue"),
          meta: { title: "Bursaries", roles: BURSARY_ROLES, approvals: ["bursary_award"] },
        },
        {
          path: "announcements",
          name: "announcements",
          component: () => import("@/modules/announcements/AnnouncementsView.vue"),
          meta: { title: "Announcements", roles: ANNOUNCEMENT_ROLES },
        },
        {
          path: "library-holds",
          name: "library-holds",
          component: () => import("@/modules/library/LibraryHoldsView.vue"),
          meta: { title: "Library holds", roles: LIBRARY_ROLES },
        },
        {
          path: "post-requests",
          name: "post-requests",
          component: () => import("@/modules/recruitment/PostRequestsView.vue"),
          meta: { title: "Position requests", roles: PANEL_ROLES, approvals: ["post_request", "post_request_hr"] },
        },
        {
          path: "exam-registers",
          name: "exam-registers",
          component: () => import("@/modules/integrity/RegistersView.vue"),
          meta: { title: "Exam registers", roles: REGISTER_ROLES },
        },
        {
          path: "academic-misconduct",
          name: "academic-misconduct",
          component: () => import("@/modules/integrity/MisconductView.vue"),
          meta: { title: "Academic misconduct", roles: MISCONDUCT_ROLES, approvals: ["academic_misconduct"] },
        },
        {
          path: "counter",
          name: "counter",
          component: () => import("@/modules/fees/CounterView.vue"),
          meta: { title: "Cashier", roles: COUNTER_ROLES, approvals: ["cash_up"] },
        },
        {
          path: "fee-corrections",
          name: "fee-corrections",
          component: () => import("@/modules/fees/FeeCorrectionsView.vue"),
          meta: { title: "Fee adjustments", roles: CORRECTION_ROLES, approvals: ["fee_correction"] },
        },
        {
          path: "claims",
          name: "claims",
          component: () => import("@/modules/claims/ClaimsView.vue"),
          meta: { title: "Claims", roles: CLAIM_ROLES, approvals: ["staff_claim"] },
        },
        {
          path: "residences",
          name: "residences",
          component: () => import("@/modules/residences/ResidencesView.vue"),
          meta: { title: "Residences", roles: RESIDENCE_ROLES },
        },
        {
          path: "my-wards",
          name: "my-wards",
          component: () => import("@/modules/guardian/GuardianView.vue"),
          meta: { title: "My wards", roles: ["Guardian"] },
        },
        {
          path: "my-sponsorships",
          name: "my-sponsorships",
          component: () => import("@/modules/sponsor/SponsorPortalView.vue"),
          meta: { title: "Sponsored students", roles: ["Sponsor"] },
        },
        {
          path: "admissions",
          name: "admissions",
          component: () => import("@/modules/admissions/AdmissionsView.vue"),
          meta: { title: "Admissions", roles: ["Admissions Officer", "Registrar"], approvals: ADMISSION },
        },
        {
          path: "admissions/new",
          name: "capture-application",
          component: () => import("@/modules/admissions/CaptureApplicationPage.vue"),
          meta: { title: "New paper application", roles: ["Admissions Officer", "Registrar"] },
        },
        {
          path: "admissions/:name",
          name: "application-record",
          component: () => import("@/modules/admissions/ApplicationPage.vue"),
          props: true,
          meta: { title: "Application", roles: ["Admissions Officer", "Registrar"], approvals: ADMISSION },
        },
        {
          path: "application",
          name: "application",
          component: () => import("@/modules/apply/ApplicationView.vue"),
          meta: { title: "My application", roles: ["Applicant"] },
        },
        {
          path: "my-studies",
          name: "my-studies",
          component: () => import("@/modules/student/MyStudiesView.vue"),
          meta: { title: "My studies", roles: ["Student"] },
        },
        // the student's other pages, each a menu item
        {
          path: "my-studies/assessments",
          name: "my-assessments",
          component: () => import("@/modules/student/MyStudiesView.vue"),
          props: { view: "assessments" },
          meta: { title: "Assessments", roles: ["Student"] },
        },
        {
          path: "my-studies/timetable",
          name: "my-study-timetable",
          component: () => import("@/modules/student/MyStudiesView.vue"),
          props: { view: "timetable" },
          meta: { title: "Timetable", roles: ["Student"] },
        },
        {
          path: "my-studies/fees",
          name: "my-fees",
          component: () => import("@/modules/student/MyStudiesView.vue"),
          props: { view: "fees" },
          meta: { title: "Fees", roles: ["Student"] },
        },
        {
          path: "my-studies/requests",
          name: "my-requests",
          component: () => import("@/modules/student/MyStudiesView.vue"),
          props: { view: "requests" },
          meta: { title: "Requests", roles: ["Student"] },
        },
        {
          path: "my-studies/requests/:name",
          name: "my-service-request",
          component: () => import("@/modules/student/MyServiceRequestPage.vue"),
          props: true,
          meta: { title: "Request", roles: ["Student"] },
        },
        {
          path: "my-modules",
          name: "my-teaching",
          component: () => import("@/modules/teaching/MyTeachingView.vue"),
          meta: { title: "My modules", roles: ["Lecturer"] },
        },
        // the page was "My teaching" before: old links still work
        { path: "my-teaching/:rest(.*)*", redirect: (to) => `/my-modules/${[to.params.rest].flat().join("/")}`.replace(/\/$/, "") },
        // the lecturer's daily work, each from the menu: the modules to take a register for, keep a gradebook or
        // enter marks in (a row opens that tab of the module), and their week
        {
          path: "attendance",
          name: "my-attendance",
          component: () => import("@/modules/teaching/MyTeachingView.vue"),
          props: { focus: "attendance" },
          meta: { title: "Attendance", roles: ["Lecturer"] },
        },
        {
          path: "gradebook",
          name: "my-gradebook",
          component: () => import("@/modules/teaching/MyTeachingView.vue"),
          props: { focus: "gradebook" },
          meta: { title: "Gradebook", roles: ["Lecturer"] },
        },
        {
          path: "marks",
          name: "my-marks",
          component: () => import("@/modules/teaching/MyTeachingView.vue"),
          props: { focus: "marks" },
          meta: { title: "Marks", roles: ["Lecturer"] },
        },
        {
          path: "my-timetable",
          name: "my-timetable",
          component: () => import("@/modules/teaching/MyTeachingView.vue"),
          props: { focus: "timetable" },
          meta: { title: "My timetable", roles: ["Lecturer"] },
        },
        {
          path: "my-modules/:group",
          name: "my-class",
          component: () => import("@/modules/teaching/MyClassPage.vue"),
          props: (route) => ({ group: route.params.group, tab: "students" }),
          meta: { title: "Module", roles: ["Lecturer"] },
        },
        {
          path: "registration",
          name: "registration",
          component: () => import("@/modules/registration/MyRegistrationView.vue"),
          meta: { title: "Registration", roles: ["Student"] },
        },
        {
          path: "admission-setup",
          name: "admission-setup",
          component: () => import("@/modules/setup/AdmissionSetupView.vue"),
          meta: { title: "Admission setup", roles: ["Registrar"] },
        },
        {
          path: "admission-setup/:section(pathways|documents|funding|programmes)/:name",
          name: "setup-item",
          component: () => import("@/modules/setup/SetupItemPage.vue"),
          props: true,
          meta: { title: "Admission setup", roles: ["Registrar"] },
        },
        // Registration: first-year students (registry) and senior students (faculty), one menu item
        {
          path: "registrations",
          name: "registrations",
          component: () => import("@/modules/registration/RegistrationOfficeView.vue"),
          meta: { title: "Registration", roles: REGISTRATION_ROLES, approvals: ["registration"] },
        },
        {
          path: "registrations/first-year/:name",
          name: "enrolment-record",
          component: () => import("@/modules/registry/EnrolmentPage.vue"),
          props: true,
          meta: { title: "Registration", roles: ["Registry Officer", "Registrar"] },
        },
        {
          path: "registrations/senior/:name",
          name: "registration-record",
          component: () => import("@/modules/registration/RegistrationPage.vue"),
          props: true,
          meta: { title: "Registration", roles: ["Faculty Officer", "Registrar"], approvals: ["registration"] },
        },
        {
          path: "students",
          name: "students",
          component: () => import("@/modules/records/StudentsView.vue"),
          meta: { title: "Students", roles: RECORD_ROLES },
        },
        {
          path: "changes-to-studies",
          name: "studies-requests",
          component: () => import("@/modules/records/StudiesRequestsView.vue"),
          meta: { title: "Status changes", roles: DECIDE_ROLES, approvals: ["studies_request"] },
        },
        {
          path: "transcripts",
          name: "transcripts",
          component: () => import("@/modules/records/TranscriptsView.vue"),
          meta: { title: "Transcripts", roles: ISSUE_ROLES },
        },
        // the old addresses (bookmarks, links in earlier emails)
        { path: "service-requests/:name", redirect: (to) => `/enquiries/${String(to.params.name)}` },
        { path: "service-requests", redirect: (to) => ({ path: "/enquiries", query: to.query }) },
        { path: "service-request-categories", redirect: "/enquiry-categories" },
        { path: "studies-requests", redirect: (to) => ({ path: "/changes-to-studies", query: to.query }) },
        {
          path: "enquiries",
          name: "service-requests",
          component: () => import("@/modules/records/ServiceRequestsView.vue"),
          meta: { title: "Student enquiries", roles: SERVICE_ROLES },
        },
        {
          path: "enquiries/:name",
          name: "service-request",
          component: () => import("@/modules/records/ServiceRequestPage.vue"),
          props: true,
          meta: { title: "Student enquiry", roles: SERVICE_ROLES },
        },
        {
          path: "enquiry-categories",
          name: "service-request-categories",
          component: () => import("@/modules/setup/ServiceCategoriesView.vue"),
          meta: { title: "Enquiry categories", roles: CATEGORY_ROLES },
        },
        {
          path: "discipline",
          name: "discipline",
          component: () => import("@/modules/records/DisciplineView.vue"),
          meta: { title: "Discipline", roles: DISCIPLINE_ROLES, approvals: ["discipline_appeal"] },
        },
        {
          path: "discipline/:name",
          name: "disciplinary-case",
          component: () => import("@/modules/records/DisciplinaryCasePage.vue"),
          props: true,
          meta: { title: "Disciplinary case", roles: DISCIPLINE_ROLES, approvals: ["discipline_appeal"] },
        },
        {
          path: "research",
          name: "research",
          component: () => import("@/modules/records/ResearchView.vue"),
          meta: { title: "Postgraduate research", roles: RESEARCH_ROLES, approvals: ["research_board"] },
        },
        {
          path: "research/:name",
          name: "research-candidature",
          component: () => import("@/modules/records/ResearchCandidaturePage.vue"),
          props: true,
          meta: { title: "Research candidature", roles: RESEARCH_ROLES, approvals: ["research_board"] },
        },
        {
          path: "students/:name",
          name: "student-record",
          component: () => import("@/modules/records/StudentPage.vue"),
          props: true,
          meta: { title: "Student", roles: RECORD_ROLES },
        },
        {
          path: "registration-setup",
          name: "registration-setup",
          component: () => import("@/modules/setup/RegistrationSetupView.vue"),
          meta: { title: "Registration setup", roles: ["Registrar"] },
        },
        {
          path: "registration-setup/periods/:name",
          name: "registration-period",
          component: () => import("@/modules/setup/PeriodPage.vue"),
          props: true,
          meta: { title: "Registration setup", roles: ["Registrar"] },
        },
        {
          path: "teaching",
          name: "teaching",
          component: () => import("@/modules/teaching/TeachingView.vue"),
          meta: { title: "Teaching", roles: ALLOCATION_ROLES },
        },
        {
          path: "teaching/:group",
          name: "teaching-class",
          component: () => import("@/modules/teaching/ClassPage.vue"),
          props: true,
          meta: { title: "Class", roles: ALLOCATION_ROLES },
        },
        {
          path: "academic-staff",
          name: "academic-staff",
          component: () => import("@/modules/staff/AcademicStaffView.vue"),
          meta: { title: "Academic staff", roles: STAFF_ROLES },
        },
        {
          path: "workload",
          name: "workload",
          component: () => import("@/modules/staff/AcademicStaffView.vue"),
          props: { view: "workload" },
          meta: { title: "Workload", roles: STAFF_ROLES },
        },
        {
          path: "academic-staff/:name",
          name: "lecturer",
          component: () => import("@/modules/staff/LecturerPage.vue"),
          props: true,
          meta: { title: "Lecturer", roles: STAFF_ROLES },
        },
        {
          path: "examinations",
          name: "examinations",
          component: () => import("@/modules/examinations/ExaminationsView.vue"),
          meta: { title: "Examinations", roles: EXAMINATION_ROLES, approvals: EXAMS },
        },
        {
          path: "examination-timetable",
          name: "examination-timetable",
          component: () => import("@/modules/examinations/ExaminationsView.vue"),
          props: { view: "timetable" },
          meta: { title: "Examination timetable", roles: EXAMINATION_ROLES, approvals: ["exam_timetable"] },
        },
        {
          path: "external-examiners",
          name: "external-examiners",
          component: () => import("@/modules/examinations/ExternalExaminersView.vue"),
          meta: { title: "External examiners", roles: APPOINT_ROLES },
        },
        // the external examiner's portal: the modules they are appointed to, each class's moderated marks
        {
          path: "examiner",
          name: "examiner",
          component: () => import("@/modules/examinations/ExaminerView.vue"),
          meta: { title: "Moderation", roles: EXAMINER_ROLES },
        },
        {
          path: "examiner/:group",
          name: "examiner-sheet",
          component: () => import("@/modules/examinations/ExaminerSheetPage.vue"),
          props: true,
          meta: { title: "Moderation", roles: EXAMINER_ROLES },
        },
        {
          path: "examination-rules",
          name: "examination-rules",
          component: () => import("@/modules/examinations/ExaminationsView.vue"),
          props: { view: "rules" },
          meta: { title: "Examination rules", roles: EXAMINATION_ROLES },
        },
        {
          path: "approvals",
          name: "approvals",
          component: () => import("@/modules/examinations/ApprovalsView.vue"),
          meta: { title: "Approvals", roles: APPROVAL_ROLES, approvals: ["assessment_plan", "moderation", "result_amendment", "recognition"] },
        },
        {
          path: "assessment-types",
          name: "assessment-types",
          component: () => import("@/modules/examinations/AssessmentTypesView.vue"),
          meta: { title: "Assessment types", roles: ASSESSMENT_TYPE_ROLES },
        },
        {
          path: "examinations/:group",
          name: "mark-sheet",
          component: () => import("@/modules/examinations/SheetPage.vue"),
          props: true,
          meta: { title: "Marks", roles: EXAMINATION_ROLES, approvals: EXAMS },
        },
        {
          path: "graduation",
          name: "graduation",
          component: () => import("@/modules/graduation/GraduationView.vue"),
          meta: { title: "Graduation", roles: GRADUATION_ROLES, approvals: ["graduation"] },
        },
        {
          path: "my-modules/:group/attendance",
          name: "class-attendance",
          component: () => import("@/modules/teaching/MyClassPage.vue"),
          props: (route) => ({ group: route.params.group, tab: "attendance" }),
          meta: { title: "Attendance", roles: ["Lecturer"] },
        },
        {
          path: "my-modules/:group/gradebook",
          name: "class-gradebook",
          component: () => import("@/modules/teaching/MyClassPage.vue"),
          props: (route) => ({ group: route.params.group, tab: "gradebook" }),
          meta: { title: "Gradebook", roles: ["Lecturer"] },
        },
        {
          path: "my-modules/:group/marks",
          name: "class-marks",
          component: () => import("@/modules/teaching/MyClassPage.vue"),
          props: (route) => ({ group: route.params.group, tab: "marks" }),
          meta: { title: "Marks", roles: ["Lecturer"] },
        },
        {
          // back from DPO's payment page (students and applicants)
          path: "payment-return",
          name: "payment-return",
          component: () => import("@/core/payments/PaymentReturnView.vue"),
          meta: { title: "Payment" },
        },
        {
          path: "notifications",
          name: "notifications",
          component: () => import("@/core/notifications/NotificationsView.vue"),
          meta: { title: "Notifications" },
        },
        {
          path: "profile",
          name: "profile",
          component: () => import("@/modules/profile/ProfileView.vue"),
          meta: { title: "My profile" },
        },
        {
          path: "my-hr",
          name: "my-hr",
          component: () => import("@/modules/hr/MyHrView.vue"),
          meta: { title: "My HR", roles: [], flag: "staff_record" },
        },
        {
          path: "staff-leave",
          name: "staff-leave",
          component: () => import("@/modules/hr/StaffLeaveView.vue"),
          meta: { title: "Staff leave", roles: HR_ROLES, flag: "manages_staff" },
        },
        {
          path: "purchase-requests",
          name: "purchase-requests",
          component: () => import("@/modules/procurement/PurchaseRequestsView.vue"),
          meta: { title: "Purchase requests", roles: ["University Staff"] },
        },
        {
          path: "check-in",
          name: "check-in",
          component: () => import("@/modules/hr/CheckInView.vue"),
          meta: { title: "Check-in", roles: [], flag: "checks_in" },
        },
        {
          path: "staff-attendance",
          name: "staff-attendance",
          component: () => import("@/modules/hr/StaffAttendanceView.vue"),
          meta: { title: "Staff attendance", roles: HR_ROLES, flag: "manages_staff" },
        },
        {
          path: "payroll",
          name: "payroll",
          component: () => import("@/modules/hr/PayrollView.vue"),
          meta: { title: "Payroll", roles: PAYROLL_ROLES, approvals: ["payroll", "salary_change"] },
        },
        {
          path: "staff-access",
          name: "staff-access",
          component: () => import("@/modules/hr/StaffAccessView.vue"),
          meta: { title: "Staff access", roles: ACCESS_ROLES, approvals: ACCESS_APPROVALS },
        },
        {
          path: "approval-matrix",
          name: "approval-matrix",
          component: () => import("@/modules/setup/ApprovalMatrixView.vue"),
          meta: { title: "Approval matrix", roles: ["Registrar", "Bursar"] },
        },
        {
          path: "integrations",
          name: "integrations",
          component: () => import("@/modules/integrations/IntegrationsView.vue"),
          meta: { title: "Integrations", roles: ICT_ROLES },
        },
        {
          path: "student-cards",
          name: "student-cards",
          component: () => import("@/modules/records/StudentCardsView.vue"),
          meta: { title: "Student cards", roles: CARD_ROLES },
        },
        {
          path: "access-audit",
          name: "access-audit",
          component: () => import("@/modules/audit/AccessAuditView.vue"),
          meta: { title: "Access audit", roles: AUDIT_ROLES },
        },
        {
          path: "view-as",
          name: "view-as",
          component: () => import("@/modules/support/ViewAsView.vue"),
          meta: { title: "View as", roles: ICT_ROLES },
        },
        {
          path: "catalogue",
          name: "catalogue",
          component: () => import("@/modules/catalogue/CatalogueView.vue"),
          meta: { title: "Catalogue", roles: CATALOGUE_ROLES, approvals: CATALOGUE_APPROVALS },
        },
        {
          path: "curriculum",
          name: "curriculum",
          component: () => import("@/modules/curriculum/CurriculumView.vue"),
          meta: { title: "Curriculum", roles: CURRICULUM_ROLES, approvals: CURRICULUM },
        },
        {
          path: "curriculum/:name",
          name: "curriculum-programme",
          component: () => import("@/modules/curriculum/CurriculumPage.vue"),
          props: (route) => ({ name: route.params.name, version: route.query.version ?? null }),
          meta: { title: "Curriculum", roles: CURRICULUM_ROLES, approvals: CURRICULUM },
        },
        {
          path: "accreditation",
          name: "accreditation",
          component: () => import("@/modules/accreditation/AccreditationView.vue"),
          meta: { title: "Accreditation", roles: ACCREDITATION_ROLES },
        },
        {
          path: "accreditation/:name",
          name: "accreditation-programme",
          component: () => import("@/modules/accreditation/AccreditationPage.vue"),
          props: true,
          meta: { title: "Accreditation", roles: ACCREDITATION_ROLES },
        },
        {
          path: "calendar",
          name: "calendar",
          component: () => import("@/modules/institution/CalendarView.vue"),
          meta: { title: "Calendar", roles: ["University Staff", "Student"] },
        },
        {
          path: "committees",
          name: "committees",
          component: () => import("@/modules/institution/CommitteesView.vue"),
          meta: { title: "Committees", roles: ["University Staff"] },
        },
        {
          path: "committees/:name",
          name: "committee",
          component: () => import("@/modules/institution/CommitteePage.vue"),
          props: true,
          meta: { title: "Committees", roles: ["University Staff"] },
        },
        {
          path: "policies",
          name: "policies",
          component: () => import("@/modules/institution/PoliciesView.vue"),
          meta: { title: "Policies", roles: ["University Staff", "Student", "Applicant"] },
        },
        {
          path: "policies/:name",
          name: "policy",
          component: () => import("@/modules/institution/PolicyPage.vue"),
          props: true,
          meta: { title: "Policies", roles: ["University Staff", "Student", "Applicant"] },
        },
        {
          path: "student-payments",
          name: "student-payments",
          component: () => import("@/modules/finance/StudentPaymentsView.vue"),
          meta: { title: "Student payments", roles: PAYMENT_ROLES },
        },
        {
          path: "timetable",
          name: "timetable",
          component: () => import("@/modules/teaching/TimetableView.vue"),
          meta: { title: "Timetable", roles: TIMETABLE_ROLES },
        },
        {
          path: "rooms",
          name: "rooms",
          component: () => import("@/modules/facilities/RoomsView.vue"),
          meta: { title: "Rooms", roles: ROOM_ROLES },
        },
        {
          path: "management",
          name: "management",
          component: () => import("@/modules/management/ManagementView.vue"),
          meta: { title: "Management", roles: MANAGEMENT_ROLES },
        },
        {
          path: "bookings",
          name: "bookings",
          component: () => import("@/modules/facilities/BookingsView.vue"),
          meta: { title: "Bookings", roles: ["University Staff"] },
        },
        {
          path: "maintenance",
          name: "maintenance",
          component: () => import("@/modules/facilities/MaintenanceView.vue"),
          meta: { title: "Maintenance", roles: ["University Staff", "Student"] },
        },
        {
          path: "returns",
          name: "returns",
          component: () => import("@/modules/institution/ReturnsView.vue"),
          meta: { title: "Returns", roles: RETURN_ROLES },
        },
        {
          path: "sponsors",
          name: "sponsors",
          component: () => import("@/modules/finance/SponsorsView.vue"),
          meta: { title: "Sponsors", roles: SPONSOR_ROLES },
        },
        {
          path: "sponsors/:name",
          name: "sponsor",
          component: () => import("@/modules/finance/SponsorPage.vue"),
          props: true,
          meta: { title: "Sponsor", roles: SPONSOR_ROLES },
        },
        {
          path: "clearance",
          name: "clearance",
          component: () => import("@/modules/finance/ClearanceView.vue"),
          meta: { title: "Clearance", roles: CLEARANCE_ROLES },
        },
        {
          path: "clearance/:name",
          name: "clearance-student",
          component: () => import("@/modules/finance/ClearancePage.vue"),
          props: true,
          meta: { title: "Clearance", roles: CLEARANCE_ROLES },
        },
        {
          path: "waivers",
          name: "waivers",
          component: () => import("@/modules/finance/WaiversView.vue"),
          meta: { title: "Fee waivers", roles: WAIVER_ROLES, approvals: ["fee_waiver"] },
        },
        {
          path: "refunds",
          name: "refunds",
          component: () => import("@/modules/finance/RefundsView.vue"),
          meta: { title: "Fee refunds", roles: REFUND_ROLES, approvals: ["fee_refund"] },
        },
        {
          path: "fee-settings",
          name: "fee-settings",
          component: () => import("@/modules/finance/FeeSettingsView.vue"),
          meta: { title: "Fee settings", roles: FEE_SETTINGS_ROLES },
        },
        {
          path: "application-fees",
          name: "application-fees",
          component: () => import("@/modules/finance/ApplicationFeesView.vue"),
          meta: { title: "Application fees", roles: FINANCE_ROLES },
        },
        // the earlier addresses
        { path: "enrolment", redirect: { path: "/registrations", query: { group: "first-year" } } },
      ],
    },
    { path: "/:pathMatch(.*)*", redirect: "/" },
  ],
});

router.beforeEach(async (to) => {
  const session = useSession();
  if (!session.loaded) {
    try {
      await session.load();
    } catch {
      // the server could not be reached: the shell shows Retry (connection.unreachable)
      return true;
    }
  }

  if (to.meta.public) {
    // signed in already, and signing in for Moodle: straight on to it
    const onward = to.name === "login" && session.isSignedIn ? signInFor(to.query["redirect-to"], window.location.origin) : null;
    if (onward) {
      window.location.assign(onward);
      return false;
    }
    // a signed-in user has no business on the login page
    return (to.name === "login" || to.name === "register") && session.isSignedIn ? { name: "home" } : true;
  }
  if (!session.isSignedIn) {
    return { name: "login", query: to.fullPath !== "/" ? { redirect: to.fullPath } : {} };
  }
  // a screen for other roles: home instead (the server refuses its data anyway)
  const flagged = Boolean(to.meta.flag && session.me?.[to.meta.flag]);
  if (to.meta.roles && !session.hasRole(...to.meta.roles) && !session.holds(...(to.meta.approvals ?? [])) && !flagged) {
    return { name: "home" };
  }
  // a student's home is their own studies (staff who also study keep the staff Home); an applicant's, their application
  if (to.name === "home" && session.isStudent && !session.hasRole("University Staff")) {
    return { name: "my-studies" };
  }
  if (to.name === "home" && session.hasRole("Applicant") && !session.hasRole("University Staff")) {
    return { name: "application" };
  }
  // a guardian's home is their wards; a sponsor's, its students; an external examiner's, the modules to review
  if (to.name === "home" && !session.hasRole("University Staff")) {
    if (session.hasRole("Guardian")) return { name: "my-wards" };
    if (session.hasRole("Sponsor")) return { name: "my-sponsorships" };
    if (session.hasRole("External Examiner")) return { name: "examiner" };
  }
  return true;
});

// a page's code from before an update (an open tab): reload once, onto the page asked for
router.onError((error, to) => {
  if (isChunkError(error) && !sessionStorage.getItem("educore_reloaded")) {
    sessionStorage.setItem("educore_reloaded", "1");
    window.location.assign(to.fullPath);
  }
});

router.afterEach((to) => {
  sessionStorage.removeItem("educore_reloaded");
  document.title = to.meta.title ? `${to.meta.title} · EduCore` : "EduCore";
});

declare module "vue-router" {
  interface RouteMeta {
    public?: boolean;
    title?: string;
    /** shown to users with any of these roles */
    roles?: string[];
    /** …or holding any of these approvals (the approval matrix, educore.access.approvals) */
    approvals?: string[];
    /** …or of whom the session says this: a staff record, staff who report to them */
    flag?: "staff_record" | "manages_staff" | "checks_in";
    /** a split view: fills the window, list and record side by side (core/ui/SplitView; setup lists) */
    fill?: boolean;
  }
}
