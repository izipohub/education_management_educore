import { get, post } from "@/core/api/client";

/** Returns and claims for outside bodies (educore.api.v1.returns) */
const API = "educore.api.v1.returns";

/** who makes them (educore.institution.returns): Finance and Financial Aid the sponsor claim; QA and the Registrar the returns */
export const RETURN_ROLES = [
  "Bursar",
  "Finance Officer",
  "Student Fees Officer",
  "Financial Aid Officer",
  "Quality Assurance Officer",
  "Registrar",
  ];

export interface Column {
  field: string;
  heading: string;
}
export interface Report {
  key: string;
  title: string;
  about: string;
  params: ("academic_year" | "sponsor")[];
  fields: Column[];
  columns: Column[];
}
export interface Reports {
  reports: Report[];
  academic_years: string[];
  current_year: string | null;
  sponsors: { name: string; sponsor_name: string; sponsor_type: string }[];
}
export interface Preview {
  columns: Column[];
  rows: (string | null)[][];
  total: number;
}

export const getReports = () => get<Reports>(`${API}.reports`);
export const getPreview = (report: string, academic_year: string, sponsor?: string) => get<Preview>(`${API}.preview`, { report, academic_year, sponsor });
export const saveLayout = (report: string, columns: Column[]) => post<{ columns: Column[] }>(`${API}.save_layout`, { report, columns: JSON.stringify(columns) });
export const resetLayout = (report: string) => post<{ columns: Column[] }>(`${API}.reset_layout`, { report });

export function downloadUrl(report: string, academic_year: string, sponsor: string | undefined, format: "xlsx" | "csv"): string {
  const q = new URLSearchParams({ report, academic_year, format });
  if (sponsor) q.set("sponsor", sponsor);
  return `/api/method/${API}.download?${q}`;
}

/** a column moved up (-1) or down (+1) */
export function move(columns: Column[], index: number, by: -1 | 1): Column[] {
  const to = index + by;
  if (to < 0 || to >= columns.length) return columns;
  const out = [...columns];
  [out[index], out[to]] = [out[to] as Column, out[index] as Column];
  return out;
}
