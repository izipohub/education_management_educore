import { get, post } from "@/core/api/client";
import type { Result } from "./api";

/** results that do not come from a class mark sheet: earlier results the Registrar loads, and exemptions and credit
 *  transfers requested by the registry, a faculty or the examinations office and approved by the holder of the
 *  "recognition" approval (educore.api.v1.recognition) */
export type RecognitionKind = "Earlier result" | "Exemption" | "Credit transfer";
export type RecognitionStatus = "Requested" | "Approved" | "Rejected";

export interface Recognition {
  name: string;
  student: string;
  student_name: string;
  course: string;
  code: string | null;
  kind: RecognitionKind;
  status: RecognitionStatus;
  academic_year: string | null;
  final_mark: number | null;
  grade: string | null;
  result: Result | null;
  from_institution: string | null;
  from_module: string | null;
  from_year: string | null;
  reason: string | null;
  board_reference: string | null;
  decision_note: string | null;
  requested_by: string | null;
  requested_on: string | null;
  decided_by: string | null;
  decided_on: string | null;
  can_decide: boolean;
}

export interface StudentRecognition {
  rows: Recognition[];
  can_request: boolean;
  courses: { name: string; code: string | null }[];
}

export interface HistoryRow {
  student: string;
  course: string;
  academic_year: string;
  final_mark?: string;
  grade?: string;
  result?: string;
}

export interface HistoryResult {
  loaded: number;
  students?: number;
  problems: { row: number; student?: string; course?: string; problem: string }[];
}

const API = "educore.api.v1.recognition";
export const studentRecognition = (student: string) => get<StudentRecognition>(`${API}.of_student`, { student });
export const waitingRecognition = () => get<Recognition[]>(`${API}.waiting`);
export const requestRecognition = (data: {
  student: string;
  course: string;
  kind: RecognitionKind;
  reason: string;
  from_institution?: string | null;
  from_module?: string | null;
  from_year?: string | null;
}) => post<StudentRecognition>(`${API}.request`, data);
export const approveRecognition = (name: string, boardReference: string, note?: string) =>
  post<StudentRecognition>(`${API}.approve`, { name, board_reference: boardReference, note });
export const rejectRecognition = (name: string, note: string) => post<StudentRecognition>(`${API}.reject`, { name, note });
export const importHistory = (rows: HistoryRow[], reference: string) => post<HistoryResult>(`${API}.import_history`, { rows, reference });

/** a pasted table (comma or tab separated, with a heading row) as history rows */
export function parseHistory(text: string): { rows: HistoryRow[]; missing: string[] } {
  const lines = text.split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
  if (!lines.length) return { rows: [], missing: [] };
  const sep = lines[0].includes("\t") ? "\t" : ",";
  const split = (l: string) => l.split(sep).map((c) => c.trim().replace(/^"(.*)"$/, "$1"));
  const head = split(lines[0]).map((h) => h.toLowerCase().replace(/[\s-]+/g, "_"));
  const missing = ["student", "course", "academic_year"].filter((h) => !head.includes(h));
  const rows = lines.slice(1).map((l) => {
    const cells = split(l);
    const row: Record<string, string> = {};
    head.forEach((h, i) => (row[h] = cells[i] ?? ""));
    return row as unknown as HistoryRow;
  });
  return { rows, missing };
}
