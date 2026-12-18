import { get, post } from "@/core/api/client";

const REG = "educore.api.v1.exam_registers";
const AMC = "educore.api.v1.academic_misconduct";

/** who keeps sitting registers: invigilators are university staff; the Examinations Officer sees every paper on their campus */
export const REGISTER_ROLES = ["University Staff", "Examinations Officer"];
/** who works on academic misconduct (the "Academic misconduct" approval opens it too); a student reaches their own case from its notice */
export const MISCONDUCT_ROLES = ["Lecturer", "Examinations Officer", "Head of Department", "Dean", "Registrar", "Student"];

export type Attendance = "Present" | "Absent" | "Arrived late" | "Left early";

export interface PaperToRegister {
  name: string;
  code: string;
  course_name: string;
  student_group: string;
  campus: string;
  exam_date: string;
  start_time: string;
  end_time: string;
  sitting: number;
  register: string | null;
  register_status: "Draft" | "Filed" | null;
  due_on: string;
  overdue: boolean;
}

export interface RegistersOverview {
  duties: PaperToRegister[];
  campus: PaperToRegister[];
  is_exams_officer: boolean;
  attendance: Attendance[];
  incidents: string[];
  suspected_of: string[];
}

export interface RegisterEntry {
  student: string;
  student_name: string;
  attendance: Attendance;
  at: string | null;
  note: string | null;
}

export interface Incident {
  name?: string;
  kind: string;
  misconduct_kind: string | null;
  student: string | null;
  student_name?: string | null;
  at: string | null;
  description: string;
  misconduct_case?: string | null;
}

export interface SittingRegister {
  name: string;
  paper: string;
  course_name: string;
  student_group: string;
  campus: string;
  exam_date: string;
  due_on: string;
  status: "Draft" | "Filed";
  chief_invigilator: string | null;
  filed_on: string | null;
  present: number;
  absent: number;
  reopen_note: string | null;
  remarks: string | null;
  entries: RegisterEntry[];
  incidents: Incident[];
  can_edit: boolean;
  can_reopen: boolean;
  marked_absent?: number;
  cases?: number;
}

export const getRegisters = () => get<RegistersOverview>(`${REG}.overview`);
export const getRegister = (name: string) => get<SittingRegister>(`${REG}.register`, { name });
export const openRegister = (paper: string) => post<SittingRegister>(`${REG}.open_register`, { paper });
export const saveRegister = (name: string, entries: RegisterEntry[], incidents: Incident[], remarks: string) =>
  post<SittingRegister>(`${REG}.save`, { name, entries: JSON.stringify(entries), incidents: JSON.stringify(incidents), remarks });
export const fileRegister = (name: string) => post<SittingRegister>(`${REG}.file`, { name });
export const reopenRegister = (name: string, note: string) => post<SittingRegister>(`${REG}.reopen`, { name, note });

export type CaseStatus = "Reported" | "Investigating" | "Decided" | "Dismissed";

export interface MisconductCase {
  name: string;
  student: string;
  student_name: string;
  campus: string;
  student_group: string;
  course_name: string;
  assessment: string;
  paper: string | null;
  register: string | null;
  kind: string;
  status: CaseStatus;
  incident_date: string;
  reported_by: string | null;
  reported_on: string | null;
  description: string;
  investigation_note?: string | null;
  student_response: string | null;
  finding: string | null;
  sanction: string | null;
  decision_note: string | null;
  decided_by: string | null;
  decided_on: string | null;
  disciplinary_case: string | null;
  to_apply: number;
  applied_on: string | null;
  applied_note: string | null;
  result_amendment?: string | null;
  can_amend?: boolean;
  can_investigate: boolean;
  can_decide: boolean;
  can_apply: boolean;
}

export interface MisconductOverview {
  cases: MisconductCase[];
  to_decide: number;
  to_apply: number;
  is_exams_officer: boolean;
  kinds: string[];
  sanctions: string[];
}

export interface ClassOption {
  name: string;
  course_name: string;
  campus: string;
}

export const getMisconduct = (tab: "all" | "decide" | "apply") => get<MisconductOverview>(`${AMC}.overview`, { tab });
export const getCase = (name: string) => get<MisconductCase>(`${AMC}.case`, { name });
export const getReportClasses = () => get<ClassOption[]>(`${AMC}.classes`);
export const getClassStudents = (student_group: string) => get<{ name: string; student_name: string }[]>(`${AMC}.students`, { student_group });
export const reportCase = (values: { student: string; student_group: string; assessment: string; kind: string; description: string; incident_date: string }) =>
  post<MisconductCase>(`${AMC}.report`, values);
export const investigateCase = (name: string, note: string, student_response: string) =>
  post<MisconductCase>(`${AMC}.investigate`, { name, note, student_response });
export const decideCase = (name: string, finding: string, sanction: string | null, reasons: string) =>
  post<MisconductCase>(`${AMC}.decide`, { name, finding, sanction, reasons });
export const raiseSanctionAmendment = (name: string) => post<MisconductCase>(`${AMC}.raise_amendment`, { name });
export const markSanctionApplied = (name: string, note: string) => post<MisconductCase>(`${AMC}.mark_applied`, { name, note });
