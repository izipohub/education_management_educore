import { get, post } from "@/core/api/client";

const API = "educore.api.v1.external_examiners";

/** who appoints external examiners (educore.api.v1.external_examiners.APPOINT_ROLES) */
export const APPOINT_ROLES = ["Registrar"];
export const EXAMINER_ROLES = ["External Examiner"];

export interface Appointment {
  name: string;
  examiner: string;
  examiner_name: string | null;
  institution: string | null;
  course: string;
  code: string | null;
  academic_year: string;
  /** null: the module's classes on every campus */
  campus: string | null;
  status: "Active" | "Ended";
  appointed_on: string | null;
  /** the examining fee the examiner claims once (educore.staff.claims); 0 when none */
  fee: number;
}

export interface AppointmentsPage {
  academic_year: string | null;
  academic_years: string[];
  rows: Appointment[];
  courses: { name: string; code: string | null }[];
  campuses: string[];
}

export const listAppointments = (academicYear?: string) => get<AppointmentsPage>(`${API}.appointments`, { academic_year: academicYear });
export const appointExaminer = (values: { email: string; full_name?: string; institution?: string; course: string; academic_year: string; campus?: string | null; fee?: number | null }) =>
  post<Appointment>(`${API}.appoint`, values);
export const endAppointment = (name: string) => post<Appointment>(`${API}.end_appointment`, { name });

export type Verdict = "Endorsed" | "Concerns raised";
export interface ExaminerVerdict {
  verdict: Verdict;
  report: string | null;
  by: string | null;
  on: string | null;
}

export interface ExaminerClass {
  group: string;
  course: string;
  code: string | null;
  campus: string | null;
  academic_year: string;
  students: number;
  /** "Not ready" until the department has moderated the marks */
  status: string;
  ready: boolean;
  verdict: Verdict | null;
  /** moderated, waiting for the board, and not reviewed yet */
  to_review: boolean;
}

export interface ExaminerEntry {
  /** the student number; the examiner does not see names or the rest of the record */
  student: string;
  ca_mark: number | null;
  exam_mark: number | null;
  final_mark: number | null;
  grade: string | null;
  result: string | null;
  moderation_note: string | null;
  moderated: boolean;
}

export interface ExaminerSheet {
  group: string;
  course: string;
  code: string | null;
  campus: string | null;
  academic_year: string;
  status: string;
  entries: ExaminerEntry[];
  summary: { counts: Record<string, number>; average: number | null; pass_rate: number | null; complete: boolean };
  rules: { ca_weight: number | null; pass_mark: number | null; supplementary_from: number | null };
  moderated_on: string | null;
  examiner: ExaminerVerdict | null;
  /** the board has not approved the marks yet */
  can_report: boolean;
  /** the supplementary and special examinations, once the department has moderated their marks */
  second_sitting: SecondSitting | null;
}

export interface SecondSitting {
  status: "Moderated" | "Published";
  entries: {
    student: string;
    sitting: "Supplementary" | "Special";
    first_final_mark: number | null;
    exam_mark: number | null;
    final_mark: number | null;
    result: string | null;
  }[];
  examiner: ExaminerVerdict | null;
  /** the board has not published the second sitting's results yet */
  can_report: boolean;
}

export const myExaminerClasses = () => get<{ rows: ExaminerClass[] }>(`${API}.my_sheets`);
export const examinerSheet = (group: string) => get<ExaminerSheet>(`${API}.sheet`, { group });
export const reportOnSheet = (group: string, verdict: Verdict, report: string) => post<ExaminerSheet>(`${API}.report`, { group, verdict, report });
export const reportOnSecondSitting = (group: string, verdict: Verdict, report: string) =>
  post<ExaminerSheet>(`${API}.report_supplementary`, { group, verdict, report });
