import { get, http, post, toApiError } from "@/core/api/client";

export type Review = "Due" | "Overdue" | null;

export interface PolicyRow {
  name: string;
  title: string;
  code: string | null;
  category: string;
  owner_office: string | null;
  approving_committee: string | null;
  status: "Active" | "Withdrawn";
  for_students: boolean;
  /** the version in force */
  version: string | null;
  effective_from: string | null;
  next_review: string | null;
  review: Review;
  has_document: boolean;
  /** the only version is still to come: it takes effect on effective_from */
  not_yet_in_force?: boolean;
  /** who is asked to accept it when they sign in */
  acknowledged_by?: Acknowledge;
}

export type Acknowledge = "Nobody" | "Staff" | "Students" | "Staff and students";

export interface PolicyVersion {
  name: string;
  version: string;
  approved_on: string | null;
  effective_from: string | null;
  resolution: string | null;
  resolution_reference: string | null;
  has_document: boolean;
  changes: string | null;
  /** editorial corrections to the approved document, with the earlier files */
  corrections?: string | null;
}

export interface Policy extends PolicyRow {
  summary: string | null;
  withdrawn_on: string | null;
  versions: PolicyVersion[];
  /** the version in force */
  current: string | null;
  categories: string[];
  can_edit: boolean;
  /** who has accepted the version in force, for those who keep the register */
  acceptance?: { version: string; accepted: number; waiting: number; waiting_names: { user: string; full_name: string }[] } | null;
}

export type PolicyInput = Pick<PolicyRow, "title" | "code" | "category" | "owner_office" | "approving_committee" | "for_students" | "next_review"> & {
  summary: string | null;
  acknowledged_by?: Acknowledge;
};

export interface ToAccept {
  policy: string;
  title: string;
  version: string;
  effective_from: string;
  has_document: boolean;
}


const API = "educore.api.v1.policies";
export const policiesToAccept = () => get<{ rows: ToAccept[] }>(`${API}.to_accept`);
export const acceptPolicy = (policy_name: string) => post<{ rows: ToAccept[] }>(`${API}.accept`, { policy_name });
export const listPolicies = () =>
  get<{ rows: PolicyRow[]; categories: string[]; can_edit: boolean; staff: boolean; notice_months: number }>(`${API}.policies`);
export const getPolicy = (name: string) => get<Policy>(`${API}.policy`, { name });
export const savePolicy = (name: string | null, values: PolicyInput) => post<Policy>(`${API}.save_policy`, { ...(name ? { name } : {}), ...values });
export const setStatus = (policy_name: string, status: "Active" | "Withdrawn") => post<Policy>(`${API}.set_status`, { policy_name, status });
export const getSettings = () => get<{ notice_months: number; can_edit: boolean }>(`${API}.get_settings`);
export const saveSettings = (notice_months: number) => post<{ notice_months: number; can_edit: boolean }>(`${API}.save_settings`, { notice_months });
export const documentUrl = (policy: string, row?: string) =>
  `/api/method/${API}.document?policy_name=${encodeURIComponent(policy)}${row ? `&row=${encodeURIComponent(row)}` : ""}`;

/** a version approved (with the document), or one corrected (multipart) */
export async function saveVersion(
  policy: string,
  row: string | null,
  values: { version: string; approved_on: string; effective_from: string; resolution: string | null; changes: string; editorial?: boolean },
  file?: File | null,
): Promise<Policy> {
  const form = new FormData();
  form.append("policy_name", policy);
  if (row) form.append("row", row);
  for (const [k, v] of Object.entries(values)) form.append(k, v === null || v === undefined ? "" : typeof v === "boolean" ? (v ? "1" : "0") : String(v));
  if (file) form.append("file", file);
  try {
    const response = await http.post<{ message: Policy }>(`/api/method/${API}.save_version`, form);
    return response.data.message;
  } catch (error) {
    throw toApiError(error);
  }
}
