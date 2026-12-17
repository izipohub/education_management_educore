import { get, http, post, toApiError } from "@/core/api/client";

export type CoverType = "Full fees" | "Percent of fees" | "Amount";
export type ApplicationStatus = "Applied" | "Recommended" | "Awarded" | "Declined" | "Withdrawn";

export interface Scheme {
  name: string;
  scheme_name: string;
  funder: string | null;
  funder_name: string | null;
  academic_year: string;
  campus: string | null;
  cover_type: CoverType;
  cover_value: number;
  places: number;
  closes_on: string | null;
  renew_pass_rate: number;
  criteria: string | null;
  disabled: 0 | 1;
  status: "Draft" | "Open" | "Closed";
  taken: number;
  applied: number;
}

export interface Progress {
  results: number;
  passed: number;
  credits: number;
  pass_rate: number | null;
}

export interface BursaryApplication {
  name: string;
  student: string;
  student_name: string;
  campus: string | null;
  status: ApplicationStatus;
  applied_on: string;
  motivation: string | null;
  document: string | null;
  score: number | null;
  officer_note: string | null;
  recommended_by_name: string | null;
  decided_by_name: string | null;
  decision_note: string | null;
  renewal_of: string | null;
  sponsorship: string | null;
  fee_waiver: string | null;
  progress: Progress | null;
  can_decide: boolean;
}

export interface Renewal {
  name: string;
  student: string;
  student_name: string;
  progress: Progress;
  meets: boolean;
  carried: string | null;
  applied: string | null;
}

export interface BursariesOverview {
  schemes: Scheme[];
  to_award: { name: string; student_name: string; scheme_name: string; academic_year: string }[];
  can_run: boolean;
  can_award: boolean;
  academic_years: string[];
  campuses: string[];
  sponsors: { name: string; sponsor_name: string }[];
  saved?: string;
}

export interface SchemeDetail {
  scheme: Scheme;
  applications: BursaryApplication[];
  renewals: Renewal[];
  taken: number;
  carried?: number;
}

export interface MyBursaries {
  open: Pick<Scheme, "name" | "scheme_name" | "academic_year" | "campus" | "cover_type" | "cover_value" | "closes_on" | "criteria" | "funder_name">[];
  applications: { name: string; scheme: string; scheme_name: string; academic_year: string; status: ApplicationStatus; applied_on: string; decision_note: string | null }[];
}

/** who opens bursaries (educore.finance.bursaries.READER_ROLES); the approval matrix's bursary_award awards them */
export const BURSARY_ROLES = ["Financial Aid Officer", "Bursar", "Finance Officer", "Auditor"];

const API = "educore.api.v1.bursaries";
export const getBursaries = () => get<BursariesOverview>(`${API}.overview`);
export const getScheme = (name: string) => get<SchemeDetail>(`${API}.scheme`, { name });
export const saveScheme = (data: Partial<Scheme>, name?: string) => post<BursariesOverview>(`${API}.save_scheme`, { data, ...(name ? { name } : {}) });
export const setSchemeStatus = (name: string, status: Scheme["status"]) => post<BursariesOverview>(`${API}.set_status`, { name, status });
export const scoreApplication = (application: string, value: number, note: string | null) => post<SchemeDetail>(`${API}.score`, { application, value, note });
export const recommend = (application: string, note: string | null) => post<SchemeDetail>(`${API}.recommend`, { application, note });
export const notSelected = (application: string, note: string) => post<SchemeDetail>(`${API}.not_selected`, { application, note });
export const award = (application: string, note: string | null) => post<SchemeDetail>(`${API}.award`, { application, note });
export const declineAward = (application: string, note: string) => post<SchemeDetail>(`${API}.decline`, { application, note });
export const renew = (name: string) => post<SchemeDetail>(`${API}.renew`, { name });
export const documentUrl = (application: string) => `/api/method/${API}.document?application=${encodeURIComponent(application)}`;

export const getMyBursaries = () => get<MyBursaries>(`${API}.mine`);
export const withdrawMyBursary = (application: string) => post<MyBursaries>(`${API}.withdraw_mine`, { application });
export async function applyForBursary(scheme: string, motivation: string, file: File | null): Promise<MyBursaries> {
  const form = new FormData();
  form.append("scheme", scheme);
  form.append("motivation", motivation);
  if (file) form.append("file", file);
  try {
    const response = await http.post<{ message: MyBursaries }>(`/api/method/${API}.apply`, form);
    return response.data.message;
  } catch (error) {
    throw toApiError(error);
  }
}

export function coverLabel(s: { cover_type: CoverType; cover_value: number }, money: (n: number) => string): string {
  if (s.cover_type === "Full fees") return "Full fees";
  if (s.cover_type === "Percent of fees") return `${s.cover_value}% of fees`;
  return `${money(s.cover_value)} towards fees`;
}
