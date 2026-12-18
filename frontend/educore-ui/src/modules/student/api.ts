import { get, post } from "@/core/api/client";

export interface Course {
  course: string;
  code: string | null;
  credits: number | null;
  nqf_level: number | null;
}

export interface Enrolment {
  name: string;
  program: string;
  programme_code: string | null;
  qualification: string | null;
  nqf_level: number | null;
  offering: string;
  campus: string;
  mode_of_study: string;
  academic_year: string;
  year_of_study: number | null;
  enrollment_date: string;
  courses: Course[];
}

export interface StatementEntry {
  date: string;
  kind: "invoice" | "payment";
  reference: string;
  description: string;
  /** charges positive, payments negative */
  amount: number;
  balance: number;
}

export interface Fees {
  billed: number;
  paid: number;
  owing: number;
  overdue: number;
  next_due: string | null;
  /** the next instalment still to pay (educore.finance.instalments) */
  next_amount: number;
  instalments: { invoice: string; due_date: string; amount: number; left: number }[];
  entries: StatementEntry[];
  /** paid and not yet set against an invoice */
  in_advance: number;
  how_to_pay: {
    bank: { bank_name: string | null; account_name: string | null; account_number: string | null; branch_code: string | null };
    /** the student number: payments are matched to the student by it */
    reference: string;
    /** paying online through DPO is on */
    online: boolean;
  };
}

/** class attendance this year, per class (educore.academics.attendance) */
export interface ClassAttendance {
  group: string;
  course: string;
  code: string | null;
  academic_year: string;
  present: number;
  absent: number;
  excused: number;
  rate: number | null;
  below: boolean;
  minimum: number;
}

export interface StudentOverview {
  attendance: ClassAttendance[];
  /** holds by Finance, the Registry or Student Affairs: registration waits until they are lifted */
  holds: { name: string; office: string; reason: string; placed_on: string }[];
  /** the overview: today's classes, assessments due in the next three weeks, examinations ahead */
  ahead: {
    lessons: { code: string | null; course: string; start_time: string; end_time: string; room_name: string; kind: string }[];
    due: { code: string | null; course: string; title: string; due_date: string; moodle_url: string | null }[];
    papers: { code: string; course_name: string; exam_date: string; start_time: string; end_time: string; rooms: { room_name: string }[] }[];
  };
  student: {
    number: string;
    name: string;
    email: string;
    campus: string | null;
    faculty: string | null;
    joining_date: string | null;
  };
  /** newest first */
  enrolments: Enrolment[];
  fees: Fees;
}

/** The signed-in student's own data: the server takes who they are from the session */
export function getOverview() {
  return get<StudentOverview>("educore.api.v1.student.overview");
}

export interface MyAssessment {
  title: string;
  kind: string;
  out_of: number;
  /** its share of the CA, in % */
  weight: number;
  due_date: string | null;
  moodle_activity: string | null;
  moodle_url: string | null;
  /** null: not marked yet, or not shown yet */
  score: number | null;
}

export interface MyModuleAssessments {
  group: string;
  code: string | null;
  course: string;
  lecturers: string[];
  /** empty until the module's assessment plan is approved */
  assessments: MyAssessment[];
  /** scores are shown as marked, or once the results are published, as the university decides */
  scores_shown: boolean;
  marked: number;
  /** the CA from the scores, once every assessment is marked */
  ca: number | null;
  /** admission to the examination, decided when the lecturer closes the CA */
  ca_closed?: boolean;
  admission?: "Admitted" | "Not admitted" | null;
  admission_reason?: string | null;
}

/** The signed-in student's modules this year, their assessments and scores */
export function getAssessments() {
  return get<{ academic_year: string | null; modules: MyModuleAssessments[] }>("educore.api.v1.student.assessments");
}

/** the student's own contact details and next of kin (educore.academics.contact_details) */
export interface MyDetails {
  values: Record<string, string>;
  relationships: string[];
  changed?: string[];
}
export const getMyDetails = () => get<MyDetails>("educore.api.v1.student.my_details");
export const updateMyDetails = (values: Record<string, string>) => post<MyDetails>("educore.api.v1.student.update_my_details", { values });

/** a guardian of the student, and whether they see the student's results, attendance and fees */
export interface MyGuardian {
  guardian: string;
  name: string;
  relation: string | null;
  /** the student shares their records with this guardian */
  shares: boolean;
  /** they see them: under 18, or shared */
  sees: boolean;
  since: string | null;
  /** has an EduCore sign-in; without one there is nothing for them to see */
  has_login: boolean;
}
export interface MyGuardians {
  /** under 18: guardians see the student's records whatever is chosen */
  minor: boolean;
  guardians: MyGuardian[];
}
export const getMyGuardians = () => get<MyGuardians>("educore.api.v1.student.my_guardians");
export const shareWithGuardian = (guardian: string, share: boolean) =>
  post<MyGuardians>("educore.api.v1.student.share_with_guardian", { guardian, share: share ? 1 : 0 });

/** the student invites a guardian who sees their records to sign in (educore.academics.guardian_portal) */
export const inviteGuardian = (guardian: string) => post<MyGuardians>("educore.api.v1.student.invite_guardian", { guardian });
