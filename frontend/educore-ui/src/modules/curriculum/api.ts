import { get, post } from "@/core/api/client";

export type Semester = "Semester 1" | "Semester 2" | "Year";
export const SEMESTERS: Semester[] = ["Semester 1", "Semester 2", "Year"];
export const semesterLabel = (s: Semester) => (s === "Year" ? "Full year" : s);

/** who lays out a curriculum (educore.api.v1.curriculum.CURRICULUM_ROLES) */
export const CURRICULUM_ROLES = [
  "Registrar",
  "Faculty Officer",
  "Head of Department",
  "Dean",
  "Timetable Officer",
  "Examinations Officer",
  "Quality Assurance Officer",
  "Registry Officer",
  "Campus Director",
  "Executive Management",
  "System Manager",
];

export interface ProgrammeRow {
  name: string;
  code: string | null;
  qualification: string | null;
  nqf_level: number | null;
  duration: number | null;
  faculty: string;
  level: string | null;
  courses: number;
  credits: number;
  years_laid_out: number;
  /** the version for new intakes */
  version: number | null;
  /** a new version being prepared: Draft, Submitted or Returned */
  draft_status: string | null;
}

/** Recommended: the Dean recommended it; it takes effect once the Registrar records the approving body's resolution */
export type VersionStatus = "Draft" | "Submitted" | "Returned" | "Recommended" | "Approved" | "Superseded";

export interface CurriculumVersion {
  name: string;
  number: number;
  /** the first intake it applies to; null: every earlier intake */
  first_intake: string | null;
  status: VersionStatus;
  /** registered students who follow it */
  students: number;
  changes: string | null;
  review_note: string | null;
  prepared_by: string | null;
  submitted_on: string | null;
  recommended_by: string | null;
  recommended_on: string | null;
  /** the approving body's resolution (e.g. the Senate's) */
  senate_reference: string | null;
  senate_date: string | null;
  approved_by: string | null;
  approved_on: string | null;
}

export const versionLabel = (v: Pick<CurriculumVersion, "number" | "first_intake">) =>
  `Version ${v.number}, ${v.first_intake ? `from the ${v.first_intake} intake` : "earlier intakes"}`;

export interface CurriculumCourse {
  course: string;
  course_name: string;
  code: string | null;
  credits: number;
  nqf_level: number | null;
  year: number;
  semester: Semester;
  required: boolean;
  /** courses to pass first (set on the course, wherever it is taught) */
  prerequisites: string[];
}

export interface CatalogueCourse {
  course: string;
  code: string | null;
  credits: number | null;
  nqf_level: number | null;
}

export interface Curriculum {
  name: string;
  code: string | null;
  qualification: string | null;
  nqf_level: number | null;
  duration: number | null;
  faculty: string;
  level: string | null;
  courses: CurriculumCourse[];
  catalogue: CatalogueCourse[];
  semesters: Semester[];
  /** the version shown, and every version of the programme (newest first) */
  version: CurriculumVersion | null;
  versions: CurriculumVersion[];
  /** the academic years a new version may start from */
  intakes: string[];
  /** the faculty changes a draft; the Registrar's office reads it */
  can_edit: boolean;
  can_draft: boolean;
  can_submit: boolean;
  /** the Dean, for a version someone else prepared */
  can_approve: boolean;
  /** the Registrar, for a version the Dean recommended */
  can_record_senate: boolean;
  /** e.g. Senate */
  approving_body: string;
  /** whether a version the Dean approved waits for the approving body */
  needs_senate: boolean;
}

export interface CurriculumSettings {
  needs_senate_approval: boolean;
  approving_body: string;
  can_edit: boolean;
}

export interface StudentVersion {
  programme: string;
  version: string;
  label: string;
  intake: string | null;
  moved: { reason: string; on: string } | null;
  /** newer versions the Registrar may move the student to */
  newer: { name: string; label: string }[];
}

const API = "educore.api.v1.curriculum";
export const listProgrammes = () => get<ProgrammeRow[]>(`${API}.programmes`);
export const getCurriculum = (name: string, version?: string | null) =>
  get<Curriculum>(`${API}.programme`, version ? { name, version } : { name });
export const newVersion = (name: string, first_intake: string, changes: string) => post<Curriculum>(`${API}.new_version`, { name, first_intake, changes });
export const saveCurriculum = (
  version: string,
  courses: Pick<CurriculumCourse, "course" | "credits" | "nqf_level" | "year" | "semester" | "required" | "prerequisites">[],
  extra: { first_intake?: string; changes?: string } = {},
) => post<Curriculum>(`${API}.save`, { version, courses, ...extra });
export const submitVersion = (version: string) => post<Curriculum>(`${API}.submit`, { version });
export const approveVersion = (version: string) => post<Curriculum>(`${API}.approve`, { version });
export const returnVersion = (version: string, reason: string) => post<Curriculum>(`${API}.return_version`, { version, reason });
export const recordSenate = (version: string, reference: string, on: string) => post<Curriculum>(`${API}.record_senate`, { version, reference, on });
export const getSettings = () => get<CurriculumSettings>(`${API}.get_settings`);
export const saveSettings = (s: Pick<CurriculumSettings, "needs_senate_approval" | "approving_body">) => post<CurriculumSettings>(`${API}.save_settings`, s);
export const discardVersion = (version: string) => post<Curriculum>(`${API}.discard`, { version });
export const getStudentVersion = (student: string) => get<StudentVersion | null>(`${API}.student_version`, { student });
export const moveStudent = (student: string, version: string, reason: string) =>
  post<StudentVersion | null>(`${API}.move_student`, { student, version, reason });
