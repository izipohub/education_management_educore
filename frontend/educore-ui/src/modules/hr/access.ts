import { get, post } from "@/core/api/client";

const M = "educore.api.v1.staff_access";

/** who opens Staff access: HR and the heads who ask, the holders who confirm, the auditor who reads */
export const ACCESS_ROLES = ["HR Manager", "HR User", "Head of Department", "Dean", "Campus Director", "Registrar", "Bursar", "Executive Management", "Auditor"];
export const ACCESS_APPROVALS = ["access_academic", "access_finance", "access_other"];

export type AccessStatus = "Requested" | "Applied" | "Rejected" | "Withdrawn";
export interface AccessRequest {
  name: string;
  employee: string;
  employee_name: string;
  user: string | null;
  action: "Give" | "Remove";
  position: string;
  campuses: string | null;
  units: string | null;
  reason: string;
  status: AccessStatus;
  approval: string;
  requested_by: string;
  requested_by_name: string;
  requested_on: string;
  decided_by: string | null;
  decided_on: string | null;
  note: string | null;
  can_decide: boolean;
  mine: boolean;
}
export interface AccessOverview {
  rows: AccessRequest[];
  can_request: boolean;
  hr: boolean;
  positions: { position: string; group: string; approval: string; label: string }[];
  employees: { name: string; employee_name: string; user_id: string | null; department: string | null }[];
  campuses: string[];
  units: string[];
}

export const loadAccess = () => get<AccessOverview>(`${M}.overview`);
export const heldPositions = (employee: string) => get<string[]>(`${M}.held`, { employee });
export const requestAccess = (data: { employee: string; position: string; action: "Give" | "Remove"; campuses: string[]; units: string[]; reason: string }) =>
  post<{ name: string }>(`${M}.request`, data);
export const confirmAccess = (name: string) => post<{ name: string }>(`${M}.confirm`, { name });
export const rejectAccess = (name: string, note: string) => post<{ name: string }>(`${M}.reject`, { name, note });
export const withdrawAccess = (name: string) => post<{ name: string }>(`${M}.withdraw`, { name });
