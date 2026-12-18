import { get, post } from "@/core/api/client";

const M = "educore.api.v1.catalogue";

/** who opens the catalogue (educore.api.v1.catalogue.SCREEN_ROLES); the Dean also by the "catalogue" approval */
export const CATALOGUE_ROLES = ["Faculty Officer", "Head of Department", "Dean", "Registrar", "Auditor"];
export const CATALOGUE_APPROVALS = ["catalogue"];

export type ProposalKind = "Course" | "Programme";
export type ProposalStatus = "Proposed" | "Approved" | "Returned" | "Withdrawn";

export interface Proposal {
  name: string;
  kind: ProposalKind;
  title: string;
  code: string;
  credits: number;
  nqf_level: number;
  department: string;
  status: ProposalStatus;
  rationale: string;
  qualification_type: string | null;
  duration_years: number | null;
  study_level: string | null;
  proposed_by: string;
  proposed_by_name: string;
  proposed_on: string;
  decided_by: string | null;
  decided_on: string | null;
  note: string | null;
  created_name: string | null;
  mine: boolean;
  can_decide: boolean;
}

export interface Offering {
  name: string;
  program: string;
  code: string | null;
  campus: string;
  mode_of_study: string;
  department: string | null;
  is_active: number | boolean;
  intake_capacity: number;
  notes: string | null;
}

export interface Unit {
  name: string;
  department_name: string;
  unit_type: string;
  code: string | null;
  parent_department: string | null;
  disabled: number | boolean;
  campuses: string[];
}

export interface CampusRow {
  name: string;
  campus_name: string;
  campus_code: string | null;
  city: string | null;
  region: string | null;
  disabled: number | boolean;
}

export interface Catalogue {
  proposals: Proposal[];
  offerings: Offering[];
  units: Unit[];
  campuses: CampusRow[];
  my_units: string[];
  programmes: string[];
  can: { propose: boolean; decide: boolean; offerings: boolean; structure: boolean };
  options: { modes: string[]; qualification_types: string[]; unit_types: string[]; study_levels: string[] };
}

export const loadCatalogue = () => get<Catalogue>(`${M}.overview`);
export const propose = (kind: ProposalKind, data: Record<string, unknown>, name?: string | null) =>
  post<{ name: string }>(`${M}.propose`, { kind, data, name: name ?? null });
export const approveProposal = (name: string) => post<{ name: string; created: string }>(`${M}.approve`, { name });
export const returnProposal = (name: string, note: string) => post<{ name: string }>(`${M}.return_proposal`, { name, note });
export const withdrawProposal = (name: string) => post<{ name: string }>(`${M}.withdraw`, { name });
export const saveOffering = (data: Record<string, unknown>, name?: string | null) => post<{ name: string }>(`${M}.save_offering`, { data, name: name ?? null });
export const saveUnit = (data: Record<string, unknown>, name?: string | null) => post<{ name: string }>(`${M}.save_unit`, { data, name: name ?? null });
export const saveCampus = (data: Record<string, unknown>, name?: string | null) => post<{ name: string }>(`${M}.save_campus`, { data, name: name ?? null });
