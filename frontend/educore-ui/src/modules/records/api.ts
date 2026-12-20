import { get, http, post, toApiError } from "@/core/api/client";
import type { Personal } from "@/modules/apply/api";
import type { Semester } from "@/modules/curriculum/api";

export interface StudentRow {
  name: string;
  student_name: string;
  campus: string | null;
  student_email_id: string | null;
  standing: string | null;
  joining_date: string | null;
  program: string | null;
  offering: string | null;
  academic_year: string | null;
  year_of_study: number | null;
  owing: number;
}

export interface StudentsPage {
  rows: StudentRow[];
  campuses: string[];
  programmes: string[];
  standings: string[];
}

export interface Enrolment {
  name: string;
  program: string;
  offering: string | null;
  campus: string | null;
  academic_year: string;
  year_of_study: number | null;
  enrollment_date: string | null;
  status: string;
  courses: { course: string; course_name: string; credits: number; semester: Semester }[];
  credits: number;
}

export interface StudentRecord {
  name: string;
  student_name: string;
  /** the official photo (the Registry's), else the student's own profile photo */
  photo: string | null;
  may_set_photo: boolean;
  /** cards issued, newest first; only for the Registry (educore.academics.cards) */
  cards: StudentCard[] | null;
  enabled: boolean;
  campus: string | null;
  joining_date: string | null;
  application: string | null;
  login: string | null;
  standing: string | null;
  standing_note: string | null;
  /** the programme completed, as the Senate approved it */
  studies: { left_on: string | null; interrupted_until: string | null; note: string | null };
  completion: { on: string; programme: string | null; reference: string | null; classification?: string | null; summary?: string | null } | null;
  personal: { email: string | null; mobile: string | null; date_of_birth: string | null; gender: string | null; nationality: string | null; address: string | null; city: string | null };
  /** educore_accommodations: what Student Affairs approved for lecturers and invigilators to provide (no diagnosis) */
  particulars: Partial<Personal> & { educore_accommodations?: string | null };
  /** sees_records: the guardian sees the student's results, attendance and fees (under 18, or the student shares them) */
  guardians: {
    guardian: string;
    name: string;
    relation: string | null;
    phone: string | null;
    email: string | null;
    address: string | null;
    sees_records: boolean;
    /** signs in to EduCore as a guardian */
    has_login: boolean;
  }[];
  /** Student Affairs records the approved accommodations (setAccommodations) */
  may_set_accommodations: boolean;
  /** sponsors paying the student's fees, by year (educore.finance.sponsors) */
  /** the parts of the record this person sees (educore.api.v1.student_records.PARTS); the others are not sent */
  sees: RecordPart[];
  /** where the student stands at a glance; each figure only from parts this person sees */
  snapshot: Snapshot;
  /** what to know first, in plain words */
  alerts: string[];
  /** where they stand from application to completion, and the one next step (educore.academics.lifecycle) */
  lifecycle: Lifecycle;
  results: CourseResult[] | null;
  attendance: { group: string; course: string; code: string | null; academic_year: string; present: number; absent: number; excused: number; rate: number | null; below: boolean }[] | null;
  requests: { kind: string; name: string; what: string | null; status: string; on: string; route: string | null }[] | null;
  cases: { name: string; status: string; level: string | null; reported_on: string; charge: string | null; open: boolean }[] | null;
  /** every office's active holds (educore.finance.clearance) */
  holds: RecordHold[];
  /** the office whose holds this person places and lifts here: the Registry or Student Affairs */
  hold_office: string | null;
  /** what happened to their studies and when, newest first (educore.academics.history) */
  history: { date: string | null; event: string; detail: string | null; kind: string }[];
  sponsors: { sponsor_name: string; academic_year: string; cover: string; amount: number; status: string; sponsor_reference: string | null }[];
  enrolments: Enrolment[];
  invoices: { name: string; posting_date: string; grand_total: number; outstanding_amount: number; status: string }[];
  owing: number;
  documents: { document_type: string; status: string; file_url: string | null }[];
  /** corrections of name, date of birth, gender and identity numbers by the Registry (educore.academics.particulars);
   * only for those who see the particulars */
  corrections: Corrections | null;
}

export type CorrectableField = "first_name" | "middle_name" | "last_name" | "date_of_birth" | "gender" | "educore_national_id" | "educore_passport_number";

export interface Correction {
  name: string;
  reason: string;
  corrected_by: string;
  corrected_by_name: string;
  corrected_on: string;
  /** transcripts and certificates issued before the correction, to reissue */
  reissue: string | null;
  has_document: boolean;
  changes: { label: string; before: string; after: string }[];
}

export interface Corrections {
  can_correct: boolean;
  /** the values on record, for the Registry's form */
  current: Record<CorrectableField, string> | null;
  genders: string[];
  history: Correction[];
}

const API = "educore.api.v1.student_records";

export const listStudents = (params: { search?: string; campus?: string; program?: string; standing?: string; status?: string }) =>
  get<StudentsPage>(`${API}.students`, params);
export const getStudent = (name: string) => get<StudentRecord>(`${API}.student`, { name });
export const placeRecordHold = (student: string, reason: string) => post<StudentRecord>(`${API}.place_hold`, { student_id: student, reason });
export async function setStudentPhoto(student: string, file: File): Promise<StudentRecord> {
  const form = new FormData();
  form.append("file", file);
  form.append("student_id", student);
  try {
    return (await http.post<{ message: StudentRecord }>(`/api/method/${API}.set_photo`, form)).data.message;
  } catch (error) {
    throw toApiError(error);
  }
}
export const replaceCard = (student: string, reason: string, lost: boolean) =>
  post<StudentRecord>(`${API}.replace_card`, { student_id: student, reason, lost: lost ? 1 : 0 });
export interface StudentCard {
  name: string;
  academic_year: string;
  valid_until: string;
  status: "Active" | "Replaced" | "Lost" | "Withdrawn";
  issued_on: string;
  issued_by: string;
  replaces: string | null;
  replacement_reason: string | null;
  fee_invoice: string | null;
  printed: number;
  /** each print: the first, then reprints with their reason */
  prints: { printed_on: string; printed_by: string; reason: string | null; fee_invoice: string | null }[];
}
export interface CardsWaiting {
  academic_year: string | null;
  ready: { name: string; student_name: string; campus: string; program: string }[];
  no_photo: { name: string; student_name: string; campus: string; program: string }[];
  campuses: string[];
}
export const cardsWaiting = (campus?: string) => get<CardsWaiting>("educore.api.v1.cards.waiting", campus ? { campus } : {});
/** Student Affairs: what lecturers and invigilators provide (extra time, a reader); empty clears it */
export const setAccommodations = (student: string, accommodations: string) =>
  post<{ accommodations: string | null }>(`${API}.set_accommodations`, { student_id: student, accommodations });
export const liftRecordHold = (hold: string, note: string) => post<StudentRecord>(`${API}.lift_hold`, { hold, note });

export type RecordPart = "results" | "attendance" | "fees" | "requests" | "discipline" | "particulars" | "documents" | "support";

export type LifecycleState = "done" | "current" | "upcoming" | "blocked" | "paused" | "ended";
export interface LifecycleStage {
  key: string;
  label: string;
  state: LifecycleState;
  date: string | null;
  detail: string | null;
}
export interface Lifecycle {
  /** one word: Registered, On hold, Interrupted, Suspended, Completed, Withdrawn… */
  status: string;
  stages: LifecycleStage[];
  /** block: nothing moves until it is cleared; action: someone has a step to take; info: nothing is due */
  next_step: { title: string; tone: "block" | "action" | "info"; office: string | null; detail: string | null };
  /** every reason registration for the coming year is stopped (registration's own check) */
  blockers: string[];
}

export interface Snapshot {
  year_of_study: number | null;
  academic_year: string | null;
  program: string | null;
  registered: boolean;
  credits_needed: number | null;
  /** where the academic calendar stands today: the semester in session, or the recess and what comes next */
  period: { in_session: boolean; label: string; academic_year?: string; until?: string; next?: string | null; next_on?: string | null };
  credits_earned?: number;
  results?: { academic_year: string | null; passed: number; courses: number; average: number | null };
  attendance?: { average: number | null; below: number };
  owing?: number;
}

export interface CourseResult {
  academic_year: string;
  course: string;
  code: string | null;
  credits: number;
  final_mark: number | null;
  grade: string | null;
  result: string;
  /** a result recognised without a class mark sheet: an earlier result, an exemption or a credit transfer */
  recognised?: "Earlier result" | "Exemption" | "Credit transfer" | null;
  from_institution?: string | null;
}

/** how a result reads: an exemption or credit transfer has no mark, and says so */
export const resultLabel = (r: { result: string | null; recognised?: CourseResult["recognised"]; from_institution?: string | null }) =>
  r.recognised === "Exemption" ? "Exempted" : r.recognised === "Credit transfer" ? `Credit transfer${r.from_institution ? `, ${r.from_institution}` : ""}` : (r.result ?? "");

export interface RecordHold {
  name: string;
  office: string;
  reason: string;
  placed_on: string;
  placed_by: string | null;
}

/** "the Registry", "Finance", "Student Affairs": who to contact about a hold */
export const officeName = (office: string) => (office === "Registry" ? "the Registry" : office);

/** who opens student records (educore.api.v1.student_records.RECORD_ROLES) */
export const RECORD_ROLES = [
  "Registrar",
  "Registry Officer",
  "Faculty Officer",
  "Dean",
  "Head of Department",
  "Campus Director",
  "Executive Management",
  "Examinations Officer",
  "Student Affairs Officer",
  "Financial Aid Officer",
  "Accommodation Officer",
  "Librarian",
  ];

export async function correctParticulars(student: string, changes: Partial<Record<CorrectableField, string>>, reason: string, file: File): Promise<StudentRecord> {
  const form = new FormData();
  form.append("student_id", student);
  form.append("changes", JSON.stringify(changes));
  form.append("reason", reason);
  form.append("file", file);
  try {
    return (await http.post<{ message: StudentRecord }>(`/api/method/${API}.correct_particulars`, form)).data.message;
  } catch (error) {
    throw toApiError(error);
  }
}
export const correctionDocumentUrl = (name: string) => `/api/method/${API}.correction_document?name=${encodeURIComponent(name)}`;

/** the registry invites a guardian who may see the student's records to sign in (educore.academics.guardian_portal) */
export const inviteGuardian = (student: string, guardian: string) =>
  post<{ guardian: string; user: string; already: boolean }>(`${API}.invite_guardian`, { student_id: student, guardian });
