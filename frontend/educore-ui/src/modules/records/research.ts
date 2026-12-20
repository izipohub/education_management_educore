import { get, post } from "@/core/api/client";

/** Postgraduate research candidatures (educore.api.v1.research): kept by the faculty and registry offices, the board's
 * decisions recorded by the Registrar or the Dean, progress reported by the supervisors */
const API = "educore.api.v1.research";

/** who opens the screen: the offices, deans and heads of department, and lecturers for the candidates they supervise */
export const RESEARCH_ROLES = ["Faculty Officer", "Registry Officer", "Registrar", "Dean", "Head of Department", "Lecturer"];

export type CandidatureStatus =
  | "Proposal"
  | "In progress"
  | "Submitted"
  | "Under examination"
  | "Corrections"
  | "Final copy due"
  | "Completed"
  | "Withdrawn"
  | "Not passed";
export type Outcome = "Accepted as it stands" | "Minor corrections" | "Major corrections" | "Revise and resubmit" | "Not passed";
export const OUTCOMES: Outcome[] = ["Accepted as it stands", "Minor corrections", "Major corrections", "Revise and resubmit", "Not passed"];
export type Rating = "Satisfactory" | "Some concerns" | "Unsatisfactory";
export const RATINGS: Rating[] = ["Satisfactory", "Some concerns", "Unsatisfactory"];
export type Ethics = "Pending" | "Cleared" | "Not needed";

export interface ResearchRules {
  min_supervisors: number;
  report_months: number;
  unsatisfactory_limit: number;
  ethics_before_submission: number;
  notice_days: number;
  examiners_masters: number;
  examiners_doctoral: number;
  external_examiners: number;
  minor_corrections_days: number;
  major_corrections_days: number;
}

export interface CandidatureRow {
  name: string;
  student: string;
  student_name: string;
  program: string;
  campus: string | null;
  status: CandidatureStatus;
  kind: string;
  title: string;
  started_on: string | null;
  supervisor: string | null;
  report_due: string | null;
  report_overdue: boolean;
  at_risk: boolean;
  corrections_due: string | null;
  corrections_overdue: boolean;
}

export interface Supervisor {
  instructor: string;
  instructor_name?: string | null;
  role: "Main supervisor" | "Co-supervisor";
}

export interface Examiner {
  row?: string;
  examiner_name: string;
  institution: string | null;
  external: boolean;
  email?: string | null;
  report_on?: string | null;
  recommendation?: Outcome | null;
}

export interface Candidature extends CandidatureRow {
  proposal_approved_on: string | null;
  proposal_reference: string | null;
  ethics_status: Ethics;
  ethics_reference: string | null;
  ethics_cleared_on: string | null;
  notice_on: string | null;
  submitted_on: string | null;
  examiners_appointed_on: string | null;
  examiners_reference: string | null;
  outcome: Outcome | null;
  outcome_on: string | null;
  outcome_reference: string | null;
  corrections_approved_on: string | null;
  final_copy_on: string | null;
  closed_on: string | null;
  close_note: string | null;
  supervisors: Supervisor[];
  progress_reports: { period_end: string; rating: Rating; note: string; reported_by: string | null; reported_on: string | null }[];
  examiners: Examiner[];
  earliest_submission: string | null;
  examiners_needed: number;
  external_examiners: number;
  ethics_before_submission: boolean;
  notice_days: number;
  can_keep: boolean;
  can_decide: boolean;
  can_report: boolean;
}

export const listCandidatures = () => get<{ rows: CandidatureRow[]; rules: ResearchRules; can_keep: boolean; can_set_rules: boolean }>(`${API}.candidatures`);
export const getCandidature = (name: string) => get<Candidature>(`${API}.candidature`, { name });
export const findResearchStudents = (search: string) => get<{ name: string; student_name: string; campus: string | null; program: string }[]>(`${API}.find_students`, { search });
export const researchLecturers = () => get<{ name: string; instructor_name: string }[]>(`${API}.lecturers`);
export const startCandidature = (student: string, title: string, supervisors: Supervisor[], startedOn: string) =>
  post<Candidature>(`${API}.create`, { student, title, supervisors, started_on: startedOn });
export const setSupervisors = (name: string, supervisors: Supervisor[]) => post<Candidature>(`${API}.set_supervisors`, { name, supervisors });
export const setTitle = (name: string, title: string) => post<Candidature>(`${API}.set_title`, { name, title });
export const approveProposal = (name: string, approvedOn: string, reference: string) => post<Candidature>(`${API}.approve_proposal`, { name, approved_on: approvedOn, reference });
export const recordEthics = (name: string, status: Ethics, reference: string, clearedOn: string | null) =>
  post<Candidature>(`${API}.record_ethics`, { name, status, reference, cleared_on: clearedOn });
export const reportProgress = (name: string, periodEnd: string, rating: Rating, note: string) => post<Candidature>(`${API}.report_progress`, { name, period_end: periodEnd, rating, note });
export const giveNotice = (name: string, noticeOn: string) => post<Candidature>(`${API}.give_notice`, { name, notice_on: noticeOn });
export const submitThesis = (name: string, submittedOn: string) => post<Candidature>(`${API}.submit`, { name, submitted_on: submittedOn });
export const appointExaminers = (name: string, examiners: Examiner[], appointedOn: string, reference: string) =>
  post<Candidature>(`${API}.appoint_examiners`, { name, examiners, appointed_on: appointedOn, reference });
export const recordExaminerReport = (name: string, row: string, recommendation: Outcome, reportOn: string) =>
  post<Candidature>(`${API}.examiner_report`, { name, row, recommendation, report_on: reportOn });
export const decideOutcome = (name: string, outcome: Outcome, decidedOn: string, reference: string) => post<Candidature>(`${API}.decide`, { name, outcome, decided_on: decidedOn, reference });
export const approveCorrections = (name: string, approvedOn: string) => post<Candidature>(`${API}.approve_corrections`, { name, approved_on: approvedOn });
export const lodgeFinalCopy = (name: string, lodgedOn: string) => post<Candidature>(`${API}.lodge_final_copy`, { name, lodged_on: lodgedOn });
export const withdrawCandidature = (name: string, note: string) => post<Candidature>(`${API}.withdraw`, { name, note });
export const saveResearchRules = (data: Partial<ResearchRules>) => post<ResearchRules>(`${API}.save_rules`, { data });
