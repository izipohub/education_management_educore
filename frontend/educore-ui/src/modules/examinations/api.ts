import type { ExaminerVerdict } from "./externalExaminers";
import { get, post } from "@/core/api/client";

export type SheetStatus = "Not started" | "Draft" | "Submitted" | "Moderated" | "Approved" | "Published";
/** the second sitting: with the lecturer, submitted (to the department, or to the board where second sittings are not
 *  moderated), moderated (with the external examiner and the board), published */
export type SuppStatus = "Open" | "Submitted" | "Moderated" | "Published";
export type Result = "Pass" | "Supplementary" | "Fail" | "Not admitted" | "Absent";

/** who sees the Examinations screen (educore.api.v1.examinations.READ_ROLES) */
export const EXAMINATION_ROLES = [
  "Head of Department",
  "Dean",
  "Examinations Officer",
  "Registrar",
  "Faculty Officer",
  "Campus Director",
  "Quality Assurance Officer",
  "Executive Management",
  ];
/** who approves assessment plans and moderates marks (educore.api.v1.examinations MODERATE_ROLES) */
export const APPROVAL_ROLES = ["Head of Department", "Dean"];
/** who reads the faculty's assessment types (educore.api.v1.assessment_types); the Dean keeps them */
export const ASSESSMENT_TYPE_ROLES = ["Dean", "Head of Department", "Faculty Officer", "Registrar", "Examinations Officer", "Quality Assurance Officer", "Executive Management"];

export type Rounding = "Half up" | "Half to even" | "One decimal";
export const ROUNDING: { value: Rounding; label: string }[] = [
  { value: "Half up", label: "To a whole mark, half up (44.5 is 45)" },
  { value: "Half to even", label: "To a whole mark, half to even (44.5 is 44, 45.5 is 46)" },
  { value: "One decimal", label: "Kept to one decimal (44.5)" },
];

export type SittingClearance = "Shown" | "Required" | "Not checked";

export interface Rules {
  /** 100: a CA-only module (no examination); 0: an examination-only one (no admission) */
  ca_weight: number;
  exam_admission_ca: number;
  /** the examination mark needed to pass whatever the CA; 0: none */
  exam_subminimum: number;
  rounding: Rounding;
  /** class attendance below it is flagged; 0: none */
  min_attendance: number;
  /** 1: attendance below the minimum bars the examination; 0: only flagged */
  attendance_bars_exam: 0 | 1;
  /** fee clearance to sit (educore.academics.exam_permits); unset: Shown */
  sitting_clearance?: SittingClearance | null;
  exam_permits?: 0 | 1;
  permit_days_before?: number;
  pass_mark: number;
  supplementary_from: number;
  supplementary_cap: number;
  /** 1: a special examination in the supplementary band earns a supplementary */
  supplementary_after_special: 0 | 1;
  /** days after publication to ask for a re-mark or appeal; 0: no limit */
  remark_days: number;
  /** days before a class's examination its CA closes by itself; 0: the lecturer closes it */
  ca_close_days: number;
  /** 1: second-sitting marks are moderated and reviewed by the external examiner before the board */
  supp_moderation: 0 | 1;
  /** most of a programme's credits that may come from exemptions and credit transfers (%); 0: no limit */
  recognition_cap: number;
  probation_share: number;
  /** the sheet follows its module's own CA weight, admission CA and sub-minimum */
  own_scheme?: boolean;
  grading_scale: string | null;
  /** 1: students see their assessment scores as marked; 0: once the results are published */
  students_see_scores: 0 | 1;
  bands: { grade: string; from: number }[];
  /** what an award is classified by */
  award_measure: AwardMeasure;
  /** the years of study that count towards the classification */
  award_years: AwardYears;
  /** 1: failed attempts count too (a cumulative GPA); 0: each module's passing result */
  award_counts_fails: 0 | 1;
  /** the classes, highest first: none, awards are not classified */
  award_bands: AwardBand[];
  /** the points each grade earns, for the GPA */
  grade_points: GradePoint[];
}

export const AWARD_MEASURES = ["Average mark", "GPA"] as const;
export type AwardMeasure = (typeof AWARD_MEASURES)[number];
export const AWARD_YEARS = ["All years", "Final year"] as const;
export type AwardYears = (typeof AWARD_YEARS)[number];
export interface AwardBand {
  class_name: string;
  lowest: number;
}
export interface GradePoint {
  grade: string;
  points: number;
}

export interface Entry {
  student: string;
  student_name: string;
  ca_mark: number | null;
  exam_mark: number | null;
  absent: 0 | 1;
  final_mark: number | null;
  grade: string | null;
  result: Result | null;
  moderation_note: string | null;
  /** the second examination's mark (the one written now, else the last one written), and the first attempt kept */
  supp_exam_mark: number | null;
  special_exam_mark?: number | null;
  /** the second examination is still to be written or published */
  sitting_open?: boolean;
  /** decided when the CA is closed, before the examination */
  admission?: "Admitted" | "Not admitted" | null;
  admission_reason?: string | null;
  /** no longer on the class list: kept apart, without a result, until the marks are submitted */
  withdrawn?: boolean;
  first_final_mark: number | null;
  first_result: Result | null;
  writes_supplementary: boolean;
  /** the examination written at the supplementary sitting */
  sitting: "Supplementary" | "Special" | null;
  special_reason: string | null;
}

export interface Summary {
  counts: Record<Result, number>;
  average: number | null;
  pass_rate: number | null;
  complete: boolean;
}

export interface Sheet {
  group: string;
  course: string;
  code: string | null;
  campus: string | null;
  academic_year: string;
  lecturers: string[];
  status: SheetStatus;
  return_note: string | null;
  entries: Entry[];
  summary: Summary | null;
  /** the external examiner's review of the moderated marks, for the board (educore.api.v1.external_examiners) */
  examiner: ExaminerVerdict | null;
  /** the external examiners appointed to the module this year */
  examiners: string[];
  trail: Record<"submitted_by" | "submitted_on" | "moderated_by" | "moderated_on" | "approved_by" | "approved_on" | "board_reference" | "published_on", string | null>;
  rules: Rules;
  /** the CA closed before the examination, deciding who may write it */
  ca_closed?: boolean;
  ca_closed_on?: string | null;
  /** the class's main examination paper, once it is on a timetable */
  exam_day?: string | null;
  /** the examination has come with the CA still open: examination marks wait for it to close */
  exam_marks_wait?: boolean;
  /** days before the examination the CA closes by itself (0: the lecturer closes it) */
  ca_close_days?: number;
  can_reopen_ca?: boolean;
  /** students who joined or left the class since the marks left the lecturer */
  class_changes?: { joined: string[]; left: string[] } | null;
  supp_status: SuppStatus | null;
  supp_board_reference: string | null;
  /** 1: second-sitting marks are moderated by the department and reviewed by the external examiner before the board */
  supp_moderation?: boolean;
  supp_return_note?: string | null;
  supp_trail?: Record<"submitted_on" | "moderated_by" | "moderated_on" | "published_on", string | null>;
  /** the external examiner's review of the moderated second-sitting marks */
  supp_examiner?: ExaminerVerdict | null;
  can_moderate_supp?: boolean;
  can_return_supp?: boolean;
  can_publish_supp?: boolean;
  can_grant_special?: boolean;
  can_edit?: boolean;
  can_moderate?: boolean;
  /** the user teaches this class: another moderator moderates it */
  teaching?: boolean;
  can_approve?: boolean;
  can_publish?: boolean;
  /** the assessment plan: approved or returned by the department while the marks are with the lecturer */
  can_approve_plan?: boolean;
  can_return_plan?: boolean;
  /** the lecturer's assessments and each student's scores (student: assessment key: score); the CA comes from them */
  assessments: Assessment[];
  scores: Record<string, Record<string, number | null>>;
  ca_from_gradebook: boolean;
  /** null: with the lecturer (with the reason if it was returned); Proposed: with the department; Approved: scores go in */
  plan: { status: PlanStatus | null; note: string | null; approved_by: string | null; approved_on: string | null };
  /** the faculty's assessment types the lecturer chooses from */
  assessment_types?: { type_name: string; online: 0 | 1; max_share: number }[];
  /** Moodle connected, and the class's course made in it */
  moodle?: { connected: boolean; in_moodle: boolean };
  /** a connected system (KodeBook...) sends marks, for assessments linked to its activities */
  external_marks?: boolean;
}

export type PlanStatus = "Proposed" | "Approved";

export interface Assessment {
  assessment_key?: string;
  title: string;
  kind: string;
  out_of: number;
  weight: number;
  due_date?: string | null;
  /** an online assessment's Moodle activity */
  moodle_cmid?: number | null;
  moodle_activity?: string | null;
  moodle_url?: string | null;
  /** its activity in KodeBook or another connected system */
  external_activity?: string | null;
}

export interface MoodleActivity {
  cmid: number;
  name: string;
  kind: string;
  section: string | null;
  url: string | null;
}

export interface AssessmentType {
  name?: string;
  type_name: string;
  online: 0 | 1;
  max_share: number;
  disabled: 0 | 1;
  /** used in assessment plans: its name is kept */
  used?: boolean;
}

export interface FacultyTypes {
  faculty: string;
  label: string;
  types: AssessmentType[];
}

/** a student's CA from the gradebook: the weighted sum of their scores, once every assessment is scored */
export function caFrom(assessments: Assessment[], scores: Record<string, number | null | undefined> | undefined): number | null {
  if (!assessments.length) return null;
  let total = 0;
  for (const a of assessments) {
    const score = a.assessment_key ? scores?.[a.assessment_key] : undefined;
    if (score === null || score === undefined) return null;
    total += (score / a.out_of) * a.weight;
  }
  return Math.round(total * 10) / 10;
}

export interface SheetRow {
  group: string;
  course: string;
  code: string | null;
  campus: string | null;
  lecturers: string[];
  students: number;
  status: SheetStatus;
  plan_status: PlanStatus | null;
  pass_rate: number | null;
  supp_status: SuppStatus | null;
  /** the user teaches it: they neither approve its plan nor moderate its marks */
  teaching: boolean;
}

export interface SheetsPage {
  academic_year: string | null;
  academic_years: string[];
  rows: SheetRow[];
  can_publish: boolean;
  can_set_rules: boolean;
  /** second-sitting marks are moderated by the department before the board */
  supp_moderation?: boolean;
}

export type MarkInput = Pick<Entry, "student" | "ca_mark" | "exam_mark" | "absent">;

const API = "educore.api.v1.examinations";
export const mySheet = (group: string) => get<Sheet>(`${API}.my_sheet`, { group });
export const saveMarks = (group: string, entries: MarkInput[]) => post<Sheet>(`${API}.save_marks`, { group, entries });
export const saveGradebook = (group: string, assessments: Assessment[], scores: Record<string, Record<string, number | null>>) =>
  post<Sheet>(`${API}.save_gradebook`, { group, assessments, scores });
export const submitMarks = (group: string) => post<Sheet>(`${API}.submit`, { group });
export const listSheets = (academicYear?: string) => get<SheetsPage>(`${API}.sheets`, academicYear ? { academic_year: academicYear } : {});
export const getSheet = (group: string) => get<Sheet>(`${API}.sheet`, { group });
export const moderate = (group: string, entries?: MarkInput[], note?: string) => post<Sheet>(`${API}.moderate`, { group, entries, note });
export const returnSheet = (group: string, note: string) => post<Sheet>(`${API}.return_sheet`, { group, note });
export const approve = (group: string, boardReference: string) => post<Sheet>(`${API}.approve`, { group, board_reference: boardReference });
export const publish = (groups: string[]) => post<{ published: number }>(`${API}.publish`, { groups });
export const getRules = () => get<Rules & { grading_scales: string[]; can_edit: boolean }>(`${API}.rules`);
export const saveRules = (data: Partial<Rules>) => post<Rules & { grading_scales: string[]; can_edit: boolean }>(`${API}.save_rules`, { data });
export const saveSupplementary = (group: string, entries: { student: string; supp_exam_mark: number | null }[]) =>
  post<Sheet>(`${API}.save_supplementary`, { group, entries });
export const submitSupplementary = (group: string) => post<Sheet>(`${API}.submit_supplementary`, { group });
export const moderateSupplementary = (group: string, entries?: { student: string; supp_exam_mark: number | null }[], note?: string) =>
  post<Sheet>(`${API}.moderate_supplementary`, { group, entries, note });
export const returnSupplementary = (group: string, note: string) => post<Sheet>(`${API}.return_supplementary`, { group, note });
export const publishSupplementary = (group: string, boardReference: string) =>
  post<Sheet>(`${API}.publish_supplementary`, { group, board_reference: boardReference });

export const grantSpecial = (group: string, student: string, reason: string) => post<Sheet>(`${API}.grant_special`, { group, student, reason });

export const closeCa = (group: string) => post<Sheet>(`${API}.close_ca`, { group });
export const reopenCa = (group: string, note: string) => post<Sheet>(`${API}.reopen_ca`, { group, note });

const blank = (v: unknown) => v === null || v === undefined || v === "";
type Worked = Pick<Entry, "final_mark" | "grade" | "result">;
const none: Worked = { final_mark: null, grade: null, result: null };

/** the final mark as the server works it out: CA and examination by the CA weight, rounded as the university rounds
 *  (educore.academics.results.final_of) */
export function finalOf(ca: number | null | undefined, exam: number | null | undefined, rules: Pick<Rules, "ca_weight" | "rounding">): number {
  const w = Number(rules.ca_weight);
  // in hundredths of a mark, so that 44.5 stays 44.5 and not 44.4999...
  const raw = Math.round(((ca ?? 0) * w + (exam ?? 0) * (100 - w)) * 1000) / 100000;
  if (rules.rounding === "One decimal") return Math.floor(raw * 10 + 0.5 + 1e-9) / 10;
  if (rules.rounding === "Half to even") {
    const whole = Math.floor(raw);
    if (Math.abs(raw - whole - 0.5) < 1e-9) return whole % 2 === 0 ? whole : whole + 1;
    return Math.round(raw);
  }
  return Math.floor(raw + 0.5 + 1e-9);
}

const belowPass = (rules: Rules) => rules.pass_mark - (rules.rounding === "One decimal" ? 0.1 : 1);
const gradeOf = (final: number, rules: Rules) => [...rules.bands].sort((a, b) => b.from - a.from).find((b) => final >= b.from)?.grade ?? null;
export const caOnly = (rules: Rules) => Number(rules.ca_weight) >= 100;
export const examOnly = (rules: Rules) => Number(rules.ca_weight) <= 0;

/** the final mark, grade and result as the server works them out (shown live while marks are typed) */
export function workOut(e: Pick<Entry, "ca_mark" | "exam_mark" | "absent"> & Partial<Pick<Entry, "admission">>, rules: Rules): Worked {
  const ca = blank(e.ca_mark) ? null : Number(e.ca_mark);
  if (caOnly(rules)) {
    if (ca === null) return none;
    const final = finalOf(ca, 0, rules);
    return { final_mark: final, grade: gradeOf(final, rules), result: final >= rules.pass_mark ? "Pass" : "Fail" };
  }
  if (!examOnly(rules)) {
    if (ca === null) return none;
    if (e.admission === "Not admitted" || (e.admission !== "Admitted" && ca < rules.exam_admission_ca)) return { ...none, result: "Not admitted" };
  } else if (e.admission === "Not admitted") return { ...none, result: "Not admitted" };
  if (e.absent) return { ...none, result: "Absent" };
  if (blank(e.exam_mark)) return none;
  const exam = Number(e.exam_mark);
  let final = finalOf(ca, exam, rules);
  let result: Result;
  if (exam < (rules.exam_subminimum ?? 0)) {
    final = Math.min(final, belowPass(rules));
    result = final >= rules.supplementary_from ? "Supplementary" : "Fail";
  } else result = final >= rules.pass_mark ? "Pass" : final >= rules.supplementary_from ? "Supplementary" : "Fail";
  return { final_mark: final, grade: gradeOf(final, rules), result };
}

/** a supplementary sitting as the server works it out: CA still counts, the sub-minimum still applies, a pass is capped */
export function workOutSupplementary(e: Pick<Entry, "ca_mark" | "supp_exam_mark">, rules: Rules): Worked {
  if (blank(e.supp_exam_mark)) return none;
  const supp = Number(e.supp_exam_mark);
  let final = finalOf(e.ca_mark, supp, rules);
  const pass = final >= rules.pass_mark && supp >= (rules.exam_subminimum ?? 0);
  final = pass ? Math.min(final, rules.supplementary_cap || rules.pass_mark) : Math.min(final, belowPass(rules));
  return { final_mark: final, grade: gradeOf(final, rules), result: pass ? "Pass" : "Fail" };
}

/** the second sitting as the server works it out: a special stands as the first attempt (normal rules, no cap);
 *  a supplementary keeps the CA, and a pass is capped */
export function workOutSitting(e: Pick<Entry, "ca_mark" | "supp_exam_mark" | "sitting">, rules: Rules): Worked {
  if (e.sitting === "Special") return workOut({ ca_mark: e.ca_mark, exam_mark: e.supp_exam_mark, absent: 0, admission: "Admitted" }, rules);
  return workOutSupplementary(e, rules);
}

export const myResults = () =>
  get<{
    results: {
      academic_year: string;
      course: string;
      code: string | null;
      credits: number;
      final_mark: number | null;
      grade: string | null;
      result: Result | null;
      student_group: string | null;
      recognised?: "Earlier result" | "Exemption" | "Credit transfer" | null;
      from_institution?: string | null;
    }[];
  }>(
    `${API}.my_results`,
  );

export const proposePlan = (group: string) => post<Sheet>(`${API}.propose_plan`, { group });
export const approvePlan = (group: string) => post<Sheet>(`${API}.approve_plan`, { group });
export const returnPlan = (group: string, note: string) => post<Sheet>(`${API}.return_plan`, { group, note });
export const moodleActivities = (group: string) => get<MoodleActivity[]>(`${API}.moodle_activities`, { group });
export const moodleScores = (group: string, assessmentKey: string) =>
  get<{ scores: Record<string, number>; not_graded: number }>(`${API}.moodle_scores`, { group, assessment_key: assessmentKey });

export const externalScores = (group: string, assessmentKey: string) =>
  get<{ scores: Record<string, number>; not_graded: number }>(`${API}.external_scores`, { group, assessment_key: assessmentKey });

/** a module's own CA weight, admission CA and sub-minimum, set by the faculty (the rest follow the university's) */
export interface CourseScheme {
  course: string;
  course_name: string;
  code: string | null;
  own: boolean;
  ca_weight?: number;
  exam_admission_ca?: number;
  exam_subminimum?: number;
}
export const courseSchemes = () => get<{ courses: CourseScheme[]; can_edit: boolean }>(`${API}.course_schemes`);
export const saveCourseScheme = (course: string, own: boolean, scheme: Partial<Pick<CourseScheme, "ca_weight" | "exam_admission_ca" | "exam_subminimum">> = {}) =>
  post<{ courses: CourseScheme[]; can_edit: boolean }>(`${API}.save_course_scheme`, { course, own: own ? 1 : 0, ...scheme });

const TYPES_API = "educore.api.v1.assessment_types";
export const getAssessmentTypes = () => get<{ faculties: FacultyTypes[]; can_edit: boolean }>(`${TYPES_API}.types`);
export const saveAssessmentTypes = (faculty: string, rows: AssessmentType[]) =>
  post<{ faculties: FacultyTypes[]; can_edit: boolean }>(`${TYPES_API}.save`, { faculty, rows });
