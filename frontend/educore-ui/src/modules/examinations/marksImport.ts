import { http, toApiError } from "@/core/api/client";
import type { Entry } from "./api";

/**
 * Marks from a spreadsheet: a file the lecturer downloaded as a template and filled in, or cells pasted from Excel.
 * Rows are matched to the class by student number; nothing is saved here. The sheet is filled and the lecturer
 * still checks it and presses Save.
 */
export type Column = "ca" | "exam";

export interface Planned {
  student: string;
  student_name: string;
  ca?: number | null;
  exam?: number | null;
  absent?: 0 | 1;
}

export interface Plan {
  /** marks that would change, by student */
  changes: Planned[];
  /** rows whose student number is not in this class */
  unmatched: string[];
  /** values that are not a mark from 0 to 100 (or ABS in the examination column) */
  invalid: string[];
  /** marks this sheet cannot take now: the CA closed or from the gradebook, a student not admitted, or one who left */
  locked: string[];
  /** a row named a student twice: the last one counts */
  repeated: string[];
}

export interface Allowed {
  ca: boolean;
  exam: boolean;
}

const norm = (s: string) => s.trim().toLowerCase();

/** cells pasted from Excel (tab-separated) or typed as CSV */
export function parsePasted(text: string): string[][] {
  return text
    .split(/\r?\n/)
    .map((line) => (line.includes("\t") ? line.split("\t") : line.split(/[,;]/)).map((c) => c.trim()))
    .filter((row) => row.some(Boolean));
}

function columnsOf(header: string[]): { student: number; ca: number; exam: number; absent: number } | null {
  const find = (test: (h: string) => boolean) => header.findIndex((h) => test(norm(h)));
  const student = find((h) => h === "student number" || h === "student no" || h === "student" || h === "student id" || h === "number");
  if (student < 0) return null;
  return {
    student,
    ca: find((h) => h === "ca" || h.startsWith("ca ") || h.includes("continuous")),
    exam: find((h) => h.startsWith("exam")),
    absent: find((h) => h === "absent"),
  };
}

/** a mark as typed: blank is no change; "ABS" in the examination column marks the student absent */
function readMark(raw: string): number | "absent" | null | undefined {
  const value = raw.trim();
  if (!value) return null;
  if (/^(abs|absent)$/i.test(value)) return "absent";
  const n = Number(value.replace(",", "."));
  if (!Number.isFinite(n) || n < 0 || n > 100) return undefined;
  return Math.round(n * 10) / 10;
}

/**
 * What importing these rows would change. A header row (Student number, CA, Examination, Absent) says which column
 * is which; without one, the first column is the student number and the second goes into `into`.
 */
export function planImport(rows: string[][], entries: Entry[], allowed: Allowed, into: Column = "exam"): Plan {
  const plan: Plan = { changes: [], unmatched: [], invalid: [], locked: [], repeated: [] };
  if (!rows.length) return plan;
  let cols = columnsOf(rows[0]!);
  let body = rows.slice(1);
  if (!cols) {
    cols = { student: 0, ca: into === "ca" ? 1 : -1, exam: into === "exam" ? 1 : -1, absent: -1 };
    body = rows;
  }
  const byNumber = new Map(entries.map((e) => [norm(e.student), e]));
  const planned = new Map<string, Planned>();
  for (const row of body) {
    const number = (row[cols.student] ?? "").trim();
    if (!number) continue;
    const entry = byNumber.get(norm(number));
    if (!entry) {
      plan.unmatched.push(number);
      continue;
    }
    if (planned.has(entry.student)) plan.repeated.push(entry.student);
    const change: Planned = { student: entry.student, student_name: entry.student_name };
    const canExam = allowed.exam && !entry.withdrawn && entry.admission !== "Not admitted";
    const canCa = allowed.ca && !entry.withdrawn;
    if (cols.ca >= 0) {
      const mark = readMark(row[cols.ca] ?? "");
      if (mark === undefined || mark === "absent") plan.invalid.push(`${number}: CA "${row[cols.ca]}"`);
      else if (mark !== null && mark !== entry.ca_mark) {
        if (canCa) change.ca = mark;
        else plan.locked.push(`${number}: CA`);
      }
    }
    if (cols.exam >= 0) {
      const mark = readMark(row[cols.exam] ?? "");
      if (mark === undefined) plan.invalid.push(`${number}: examination "${row[cols.exam]}"`);
      else if (mark === "absent") {
        if (!entry.absent) {
          if (canExam) change.absent = 1;
          else plan.locked.push(`${number}: examination`);
        }
      } else if (mark !== null && (mark !== entry.exam_mark || entry.absent)) {
        if (canExam) Object.assign(change, { exam: mark, absent: 0 as const });
        else plan.locked.push(`${number}: examination`);
      }
    }
    if (cols.absent >= 0 && /^(yes|y|1|x|absent|true)$/i.test((row[cols.absent] ?? "").trim()) && !entry.absent && change.exam === undefined) {
      if (canExam) change.absent = 1;
      else plan.locked.push(`${number}: absent`);
    }
    if (change.ca !== undefined || change.exam !== undefined || change.absent !== undefined) planned.set(entry.student, change);
    else planned.delete(entry.student);
  }
  plan.changes = [...planned.values()];
  return plan;
}

/** the planned marks written into the sheet's rows (in place); the lecturer still saves */
export function applyPlan(entries: Entry[], plan: Plan): number {
  const byStudent = new Map(entries.map((e) => [e.student, e]));
  let n = 0;
  for (const c of plan.changes) {
    const e = byStudent.get(c.student);
    if (!e) continue;
    if (c.ca !== undefined) e.ca_mark = c.ca;
    if (c.exam !== undefined) e.exam_mark = c.exam;
    if (c.absent !== undefined) {
      e.absent = c.absent;
      if (c.absent) e.exam_mark = null;
    }
    n++;
  }
  return n;
}

/** the class as a sheet to fill in: student number and name, with the marks already entered */
export function templateRows(entries: Entry[], withExam: boolean): { columns: string[]; rows: string[][] } {
  const columns = withExam ? ["Student number", "Name", "CA", "Examination"] : ["Student number", "Name", "CA"];
  const rows = entries
    .filter((e) => !e.withdrawn)
    .map((e) => {
      const row = [e.student, e.student_name, e.ca_mark == null ? "" : String(e.ca_mark)];
      if (withExam) row.push(e.absent ? "ABS" : e.exam_mark == null ? "" : String(e.exam_mark));
      return row;
    });
  return { columns, rows };
}

/** an .xlsx or .csv the lecturer chose, read by the server (it keeps nothing) */
export async function readSheet(file: File): Promise<string[][]> {
  const form = new FormData();
  form.append("file", file, file.name);
  try {
    const response = await http.post<{ message: { rows: string[][] } }>("/api/method/educore.api.v1.export.read_sheet", form);
    return response.data.message.rows;
  } catch (error) {
    throw toApiError(error);
  }
}
