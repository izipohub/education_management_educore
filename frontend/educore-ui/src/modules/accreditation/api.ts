import { get, http, post, toApiError } from "@/core/api/client";

/** who reads programme accreditation (educore.api.v1.accreditation.READ_ROLES); Quality Assurance keeps it */
export const ACCREDITATION_ROLES = [
  "Quality Assurance Officer",
  "System Manager",
  "Registrar",
  "Dean",
  "Head of Department",
  "Faculty Officer",
  "Admissions Officer",
  "Registry Officer",
  "Campus Director",
  "Executive Management",
];

export type AccreditationState = "In force" | "Ending" | "Lapsed" | "None";
export const STATES: AccreditationState[] = ["In force", "Ending", "Lapsed", "None"];
export const DECISIONS = ["Pending", "Accredited", "Provisionally accredited", "Not accredited", "Withdrawn"] as const;
export type Decision = (typeof DECISIONS)[number];

export interface ProgrammeRow {
  name: string;
  code: string | null;
  qualification: string | null;
  nqf_level: number | null;
  faculty: string;
  state: AccreditationState;
  bodies: string[];
  /** the earliest end of the accreditations in force today */
  until: string | null;
}

export interface AccreditationRecord {
  name: string;
  body: string;
  status: Decision;
  reference: string | null;
  nqf_level: number | null;
  conditions: string | null;
  accredited_on: string | null;
  valid_from: string | null;
  valid_until: string | null;
  has_letter: boolean;
  in_force: boolean;
}

export interface ProgrammeCourse {
  course: string;
  course_name: string;
  code: string | null;
  year: number;
  nqf_level: number | null;
  credits: number;
}

export interface Programme {
  name: string;
  code: string | null;
  faculty: string;
  qualification: string | null;
  nqf_level: number | null;
  credits: number | null;
  duration: number | null;
  qualification_types: string[];
  state: AccreditationState;
  /** why it is not accredited today */
  gaps: string[];
  intakes: { academic_year: string; blockers: string[] }[];
  records: AccreditationRecord[];
  /** the curriculum version the courses come from (the one for new intakes) */
  version: string | null;
  courses: ProgrammeCourse[];
  can_edit: boolean;
}

export interface AccreditationSettings {
  intakes_need_accreditation: boolean;
  notice_months: number;
  can_edit: boolean;
}

export type RecordInput = Partial<Pick<AccreditationRecord, "body" | "status" | "reference" | "nqf_level" | "conditions" | "accredited_on" | "valid_from" | "valid_until">>;

const API = "educore.api.v1.accreditation";
export const listProgrammes = () =>
  get<{ rows: ProgrammeRow[]; counts: Record<AccreditationState, number>; can_edit: boolean }>(`${API}.programmes`);
export const getProgramme = (name: string) => get<Programme>(`${API}.programme`, { name });
export const saveQualification = (name: string, qualification: string | null, nqf_level: number | null, credits: number | null) =>
  post<Programme>(`${API}.save_qualification`, { name, qualification, nqf_level, credits });
export const voidRecord = (record: string, reason: string) => post<Programme>(`${API}.void_record`, { record, reason });
export const getSettings = () => get<AccreditationSettings>(`${API}.get_settings`);
export const saveSettings = (intakes_need_accreditation: boolean, notice_months: number) =>
  post<AccreditationSettings>(`${API}.save_settings`, { intakes_need_accreditation, notice_months });
export const letterUrl = (record: string) => `/api/method/${API}.letter?record=${encodeURIComponent(record)}`;

/** a new decision, or one corrected, with the letter (multipart) */
export async function saveRecord(programme: string, record: string | null, values: RecordInput, file?: File | null): Promise<Programme> {
  const form = new FormData();
  form.append("programme_name", programme);
  if (record) form.append("record", record);
  for (const [k, v] of Object.entries(values)) form.append(k, v === null || v === undefined ? "" : String(v));
  if (file) form.append("file", file);
  try {
    const response = await http.post<{ message: Programme }>(`/api/method/${API}.save_record`, form);
    return response.data.message;
  } catch (error) {
    throw toApiError(error);
  }
}
