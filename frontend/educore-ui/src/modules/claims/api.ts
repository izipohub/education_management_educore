import { get, post } from "@/core/api/client";

const API = "educore.api.v1.claims";

/** who opens Claims: claimants, verifiers and those who pay (the "Staff claims" approval opens it too) */
export const CLAIM_ROLES = ["University Staff", "External Examiner", "Head of Department", "Examinations Officer", "Bursar", "Finance Officer"];

export type ClaimKind = "Part-time teaching" | "Marking" | "Invigilation" | "External examining";
export type ClaimStatus = "Submitted" | "Verified" | "Approved" | "Paid" | "Returned" | "Withdrawn";
export const KINDS: ClaimKind[] = ["Part-time teaching", "Marking", "Invigilation", "External examining"];
/** what one unit of each kind is */
export const UNIT: Record<ClaimKind, string> = {
  "Part-time teaching": "hours",
  Marking: "scripts",
  Invigilation: "hours",
  "External examining": "fee",
};

export interface ClaimLine {
  date: string;
  student_group: string | null;
  description: string | null;
  quantity: number;
  rate: number;
  amount: number;
}

export interface Claim {
  name: string;
  claimant: string;
  claimant_name: string;
  employee: string | null;
  kind: ClaimKind;
  period: string;
  department: string | null;
  appointment: string | null;
  status: ClaimStatus;
  total: number;
  submitted_on: string | null;
  verified_by: string | null;
  verified_on: string | null;
  approved_by: string | null;
  approved_on: string | null;
  return_reason: string | null;
  payroll_run: string | null;
  paid_reference: string | null;
  paid_on: string | null;
  lines: ClaimLine[];
  can_verify: boolean;
  can_approve: boolean;
  can_pay: boolean;
}

export interface ClaimClass {
  name: string;
  student_group_name: string;
  course: string | null;
  academic_year: string | null;
  department: string | null;
}

export interface ClaimAppointment {
  name: string;
  course: string;
  academic_year: string;
  fee: number;
  status: string;
  claimed: boolean;
}

export interface ClaimsOverview {
  can_claim: boolean;
  is_staff: boolean;
  mine: Claim[];
  classes: ClaimClass[];
  appointments: ClaimAppointment[];
  rates: Partial<Record<ClaimKind, number>>;
  own_classes_only: boolean;
  verify: Claim[];
  approve: Claim[];
  pay: Claim[];
}

export interface NewLine {
  date: string;
  student_group?: string | null;
  description?: string | null;
  quantity: number;
}

export const getClaims = () => get<ClaimsOverview>(`${API}.overview`);
export const submitClaim = (values: { kind: ClaimKind; lines?: NewLine[]; appointment?: string | null; name?: string | null }) =>
  post<ClaimsOverview>(`${API}.submit`, { ...values, lines: JSON.stringify(values.lines ?? []) });
export const withdrawClaim = (name: string) => post<ClaimsOverview>(`${API}.withdraw`, { name });
export const verifyClaim = (name: string) => post<ClaimsOverview>(`${API}.verify`, { name });
export const approveClaim = (name: string) => post<ClaimsOverview>(`${API}.approve`, { name });
export const returnClaim = (name: string, reason: string) => post<ClaimsOverview>(`${API}.return_claim`, { name, reason });
export const markClaimPaid = (name: string, reference: string) => post<ClaimsOverview>(`${API}.mark_paid`, { name, reference });
