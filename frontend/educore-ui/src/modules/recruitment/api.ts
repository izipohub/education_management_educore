import { get, post } from "@/core/api/client";

const API = "educore.api.v1.post_requests";

/** heads request posts, Deans and HR decide; any member of staff can be named on a shortlisting panel */
export const POST_REQUEST_ROLES = ["Head of Department", "Dean", "HR Manager", "HR Officer", "Internal Auditor"];
export const PANEL_ROLES = ["University Staff", ...POST_REQUEST_ROLES];

export type Status = "Draft" | "With the Dean" | "With HR" | "Approved" | "Declined" | "Withdrawn";

export interface PanelMember {
  user: string;
  full_name: string;
  chair: number;
}

export interface Shortfall {
  academic_year: string | null;
  semester: string;
  max_hours: number;
  overload_hours: number;
  unstaffed_hours: number;
  unstaffed_classes: number;
  lecturers_over: number;
  lecturers: number;
  shortfall_hours: number;
  posts: number;
}

export interface PostRequest {
  name: string;
  department: string;
  department_label: string;
  faculty_label: string;
  campus: string | null;
  designation: string;
  posts: number;
  employment_type: string;
  justification: string;
  duties: string;
  status: Status;
  academic_year: string | null;
  semester: string | null;
  overload_hours: number;
  unstaffed_hours: number;
  shortfall_hours: number;
  max_hours: number;
  requested_by: string;
  requested_by_name: string;
  requested_on: string | null;
  dean_by_name: string;
  dean_on: string | null;
  dean_note: string | null;
  hr_by_name: string;
  hr_on: string | null;
  hr_note: string | null;
  declined_note: string | null;
  job_opening: string | null;
  panel: PanelMember[];
  mine: boolean;
  can_edit: boolean;
  can_withdraw: boolean;
  can_support: boolean;
  can_approve: boolean;
  can_manage: boolean;
  can_link_vacancy: boolean;
  on_panel: boolean;
  hr_step: number;
}

export interface Options {
  departments: { value: string; label: string; shortfall: Shortfall }[];
  designations: string[];
  campuses: string[];
  employment: string[];
  recommendations: string[];
  criteria: string[];
  scale: number;
}

export interface Overview {
  can_request: boolean;
  mine: PostRequest[];
  decide: PostRequest[];
  approved: PostRequest[];
  panels: PostRequest[];
  options: Options;
}

export interface Score {
  panel_member: string;
  member?: string;
  scores: Record<string, number>;
  total: number;
  out_of: number;
  recommendation: string;
  comment: string | null;
  scored_on: string;
}

export interface Applicant {
  name: string;
  applicant_name: string;
  email_id: string | null;
  phone_number: string | null;
  cover_letter: string | null;
  resume_attachment: string | null;
  resume_link: string | null;
  mine: Score | null;
  scores: Score[];
  scored: number;
  average: number | null;
  recommended: number;
}

export interface Panel {
  name: string;
  designation: string;
  department: string;
  criteria: string[];
  scale: number;
  on_panel: boolean;
  sees_all: boolean;
  members: PanelMember[];
  applicants: Applicant[];
}

export interface Draft {
  department: string | null;
  designation: string | null;
  posts: number;
  employment_type: string;
  campus: string | null;
  justification: string;
  duties: string;
  panel: { user: string; chair: number }[];
}

export const getPostRequests = () => get<Overview>(`${API}.overview`);
export const savePostRequest = (data: Draft, name?: string | null) => post<PostRequest>(`${API}.save`, { data: JSON.stringify(data), name: name ?? null });
export const sendPostRequest = (name: string) => post<PostRequest>(`${API}.send`, { name });
export const withdrawPostRequest = (name: string) => post<{ ok: boolean }>(`${API}.withdraw`, { name });
export const supportPostRequest = (name: string, note: string) => post<PostRequest>(`${API}.support`, { name, note });
export const approvePostRequest = (name: string, note: string) => post<PostRequest>(`${API}.approve`, { name, note });
export const declinePostRequest = (name: string, reason: string) => post<PostRequest>(`${API}.decline`, { name, reason });
export const setPanel = (name: string, panel: { user: string; chair: number }[]) => post<PostRequest>(`${API}.set_panel`, { name, panel: JSON.stringify(panel) });
export const linkVacancy = (name: string, job_opening: string) => post<PostRequest>(`${API}.link_vacancy`, { name, job_opening });
export const getPanel = (name: string) => get<Panel>(`${API}.panel`, { name });
export const scoreApplicant = (name: string, job_applicant: string, scores: Record<string, number>, recommendation: string, comment: string) =>
  post<Panel>(`${API}.score`, { name, job_applicant, scores: JSON.stringify(scores), recommendation, comment });
export const searchStaff = (query: string) => get<{ user: string; full_name: string }[]>(`${API}.staff`, { query });
