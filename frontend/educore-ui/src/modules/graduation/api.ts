import { get, post } from "@/core/api/client";

/** who sees the Graduation screen (educore.api.v1.graduation.READ_ROLES); the Registrar confirms */
export const GRADUATION_ROLES = [
  "Registrar",
  "Registry Officer",
  "Examinations Officer",
  "Faculty Officer",
  "Dean",
  "Head of Department",
  "Campus Director",
  "Executive Management",
  ];

const API = "educore.api.v1.graduation";

export type Completion = "Eligible" | "Not yet" | "Completed";

export interface Candidate {
  name: string;
  student_name: string;
  campus: string | null;
  program: string | null;
  year_of_study: number | null;
  standing: string | null;
  /** a standing set by hand that holds back completion */
  held: string | null;
  credits_passed: number;
  credits_needed: number;
  /** required courses not yet passed */
  outstanding: string[];
  status: Completion;
  completed_on: string | null;
  reference: string | null;
  /** a result changed after completion and the requirements are no longer met: kept or withdrawn by the Registrar */
  review?: string | null;
  /** the class of the award: kept at completion, else as it stands so far; classification null when not classified */
  award?: { classification: string | null; summary: string | null };
  /** eligible students: financial clearance, which graduation needs where the university requires it */
  clearance?: { cleared: boolean; reasons: string[]; needed: boolean };
}

export interface Candidates {
  rows: Candidate[];
  programmes: string[];
  campuses: string[];
  can_confirm: boolean;
}

export const listCandidates = (params: { program?: string; campus?: string } = {}) => get<Candidates>(`${API}.candidates`, params);
export const confirmCompletion = (students: string[], reference: string, completed_on: string) =>
  post<{ confirmed: number }>(`${API}.confirm`, { students, reference, completed_on });
export const settleReview = (student: string, keep: boolean, reference: string) =>
  post<Candidate>(`${API}.settle_review`, { student, keep: keep ? 1 : 0, reference });
