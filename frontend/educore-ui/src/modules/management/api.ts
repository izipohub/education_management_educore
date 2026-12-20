import { get } from "@/core/api/client";
import { formatMoney } from "@/core/format";

/** Management dashboards (educore.api.v1.management): the campuses side by side, against last year */
const API = "educore.api.v1.management";

export type Section = "enrolment" | "results" | "fees" | "staff";
export type Kind = "count" | "money" | "percent" | "number";

/** who sees which dashboard; the server checks again, and narrows each to the person's campuses and faculty */
export const SECTION_ROLES: Record<Section, string[]> = {
  enrolment: ["Executive Management", "Registrar", "Campus Director", "Dean"],
  results: ["Executive Management", "Registrar", "Campus Director", "Dean", "Head of Department"],
  fees: ["Executive Management", "Bursar", "Finance Officer", "Campus Director"],
  staff: ["Executive Management", "Campus Director", "HR Manager", "HR User"],
};
export const MANAGEMENT_ROLES = [...new Set(Object.values(SECTION_ROLES).flat())];
export const SECTION_LABELS: Record<Section, string> = {
  enrolment: "Enrolment and admissions",
  results: "Results",
  fees: "Fees",
  staff: "Staff",
};

export interface Measure {
  label: string;
  kind: Kind;
  values: Record<string, number | null>;
  last_values: Record<string, number | null> | null;
  total: number | null;
  last: number | null;
  change: number | null;
  note: string | null;
}
export interface DetailTable {
  title: string;
  columns: { key: string; label: string; kind?: Kind }[];
  rows: Record<string, string | number | null>[];
}
export interface Dashboard {
  section: Section;
  year: string | number;
  years: (string | number)[];
  /** how each year is written, where a financial year runs across two calendar years ("2026-2027") */
  year_labels?: Record<string, string>;
  campuses: string[];
  as_of: string | null;
  last_as_of: string | null;
  measures: Measure[];
  tables: DetailTable[];
}

export const getOverview = () => get<{ sections: Section[]; campuses: string[]; all_campuses: boolean }>(`${API}.overview`);
export const getDashboard = (section: Section, year?: string | number | null) => get<Dashboard>(`${API}.${section}`, year ? { year } : {});

const COUNT = new Intl.NumberFormat("en");
const DECIMAL = new Intl.NumberFormat("en", { maximumFractionDigits: 1 });

/** a figure as the dashboard shows it; nothing to show is a dash */
export function figure(value: number | null | undefined, kind: Kind = "count"): string {
  if (value === null || value === undefined) return "—";
  if (kind === "money") return formatMoney(value);
  if (kind === "percent") return `${DECIMAL.format(value)}%`;
  if (kind === "number") return DECIMAL.format(value);
  return COUNT.format(value);
}

/** the change against last year: a percentage, or percentage points for a rate */
export function changeText(m: Pick<Measure, "change" | "kind">): string {
  if (m.change === null || m.change === undefined) return "—";
  const sign = m.change > 0 ? "+" : m.change < 0 ? "−" : "";
  const size = DECIMAL.format(Math.abs(m.change));
  return m.kind === "percent" ? `${sign}${size} points` : `${sign}${size}%`;
}
