import { get, http, post, toApiError } from "@/core/api/client";

/** Staff self-service and staff leave (educore.api.v1.my_hr, educore.api.v1.staff_leave) */
const MINE = "educore.api.v1.my_hr";
const TEAM = "educore.api.v1.staff_leave";

/** HR, who see every application in their scope and verify detail changes (educore.staff.leave.HR_ROLES) */
export const HR_ROLES = ["HR Manager", "HR User"];

export type LeaveStatus = "Open" | "Approved" | "Rejected" | "Cancelled";
export type ChangeKind = "Bank account" | "Identity" | "Qualification";
export type ChangeStatus = "Requested" | "Approved" | "Rejected" | "Withdrawn";

export interface Balance {
  leave_type: string;
  unpaid: boolean;
  /** none for leave given per event (a confinement) when no event is under way */
  from: string | null;
  to: string | null;
  allocated: number | null;
  taken: number;
  pending: number;
  left: number | null;
  /** annual leave carried from the last cycle, still to take, and by when (Labour Act s23(5)) */
  carried: number | null;
  carried_until: string | null;
  per_event?: boolean;
}
export interface LeaveApplication {
  name: string;
  leave_type: string;
  from_date: string;
  to_date: string;
  half_day: number;
  total_leave_days: number;
  description: string | null;
  status: LeaveStatus;
  approver_name: string;
  educore_decision_note: string | null;
  can_withdraw?: boolean;
  /** the team's view */
  employee?: string;
  employee_name?: string;
  department?: string | null;
  can_decide?: boolean;
}
export interface Payslip {
  name: string;
  start_date: string;
  end_date: string;
  gross_pay: number;
  total_deduction: number;
  net_pay: number;
  currency: string;
}
export interface Qualification {
  qualification: string;
  school_univ: string;
  level: string | null;
  year_of_passing: number | null;
  maj_opt_subj: string | null;
}
export interface DetailChange {
  name: string;
  kind: ChangeKind;
  changes: Record<string, string | null>;
  status: ChangeStatus;
  requested_on: string | null;
  decided_on: string | null;
  decision_note: string | null;
  employee?: string;
  employee_name?: string;
  document?: string | null;
  decided_by_name?: string | null;
  can_decide?: boolean;
}
export type Contact = Record<
  "cell_number" | "personal_email" | "current_address" | "permanent_address" | "person_to_be_contacted" | "emergency_phone_number" | "relation",
  string | null
>;
export interface MyHr {
  employee: string | null;
  name?: string;
  appointment?: {
    designation: string | null;
    department: string | null;
    campus: string | null;
    employment_type: string | null;
    date_of_joining: string | null;
    contract_end_date: string | null;
    reports_to: string | null;
    history: { designation: string | null; department: string | null; branch: string | null; from_date: string | null; to_date: string | null }[];
  };
  leave_approver?: string;
  contact?: Contact;
  bank?: { bank_name: string | null; bank_ac_no: string | null };
  identity?: { educore_national_id: string | null; passport_number: string | null };
  qualifications?: Qualification[];
  balances?: Balance[];
  leave_types?: string[];
  applications?: LeaveApplication[];
  payslips?: Payslip[];
  changes?: DetailChange[];
  levels?: string[];
  /** the assets in their custody (educore.procurement.assets) */
  assets?: CustodyAsset[];
}
export interface CustodyAsset {
  name: string;
  asset_name: string;
  category: string;
  campus: string;
  room: string | null;
  since: string | null;
  acknowledged_on: string | null;
}
export interface TeamLeave {
  rows: LeaveApplication[];
  to_decide: number;
  is_hr: boolean;
  changes_waiting: number;
}
export interface Entitlements {
  types: { leave_type: string; setting: string; days: number; minimum: number; cycle_years: number; calendar_days: boolean }[];
  can_edit: boolean;
  /** by leave type: given per event (a confinement), not per year */
  per_event: Record<string, boolean>;
}

export const getMyHr = () => get<MyHr>(`${MINE}.overview`);
export const leaveDays = (leave_type: string, from_date: string, to_date: string, half_day: boolean) =>
  get<{ days: number }>(`${MINE}.leave_days`, { leave_type, from_date, to_date, half_day: half_day ? 1 : 0 });
export const applyLeave = (leave_type: string, from_date: string, to_date: string, reason: string, half_day: boolean) =>
  post<MyHr>(`${MINE}.apply_leave`, { leave_type, from_date, to_date, reason, half_day: half_day ? 1 : 0 });
export const withdrawLeave = (name: string) => post<MyHr>(`${MINE}.withdraw_leave`, { name });
export const acknowledgeAsset = (asset: string) => post<MyHr>(`${MINE}.acknowledge_asset`, { asset });
export const saveContact = (values: Partial<Contact>) => post<MyHr>(`${MINE}.save_contact`, { values });
export const withdrawChange = (name: string) => post<MyHr>(`${MINE}.withdraw_change`, { name });
export const payslipUrl = (name: string) => `/api/method/${MINE}.payslip?name=${encodeURIComponent(name)}`;

/** a change for HR to verify, with its supporting document (multipart) */
export async function requestChange(kind: ChangeKind, values: Record<string, string | number | null>, file: File | null): Promise<MyHr> {
  const form = new FormData();
  form.append("kind", kind);
  form.append("values", JSON.stringify(values));
  if (file) form.append("file", file);
  try {
    return (await http.post<{ message: MyHr }>(`/api/method/${MINE}.request_change`, form)).data.message;
  } catch (error) {
    throw toApiError(error);
  }
}

export const getTeamLeave = () => get<TeamLeave>(`${TEAM}.queue`);
export const decideLeave = (name: string, approve: boolean, note?: string) => post<TeamLeave>(`${TEAM}.decide`, { name, approve: approve ? 1 : 0, note });
export const getChanges = () => get<{ rows: DetailChange[] }>(`${TEAM}.changes`);
export const decideChange = (name: string, approve: boolean, note?: string) =>
  post<{ rows: DetailChange[] }>(`${TEAM}.decide_change`, { name, approve: approve ? 1 : 0, note });
export const changeDocumentUrl = (name: string) => `/api/method/${TEAM}.change_document?name=${encodeURIComponent(name)}`;
export interface CarriedLeave {
  name: string;
  employee: string;
  employee_name: string;
  carried: number;
  left: number;
  until: string;
  extended: boolean;
  agreement: boolean;
  warned_on: string | null;
  can_extend: boolean;
}
export const getCarried = () => get<{ rows: CarriedLeave[] }>(`${TEAM}.carried`);
export const carryAgreementUrl = (name: string) => `/api/method/${TEAM}.carry_agreement?name=${encodeURIComponent(name)}`;
/** six months instead of four, on the staff member's signed agreement */
export async function extendCarry(name: string, file: File): Promise<{ rows: CarriedLeave[] }> {
  const form = new FormData();
  form.append("name", name);
  form.append("file", file);
  try {
    return (await http.post<{ message: { rows: CarriedLeave[] } }>(`/api/method/${TEAM}.extend_carry`, form)).data.message;
  } catch (error) {
    throw toApiError(error);
  }
}
export const getEntitlements = () => get<Entitlements>(`${TEAM}.settings`);
export const saveEntitlements = (values: Record<string, number | Record<string, boolean>>) => post<Entitlements>(`${TEAM}.save_settings`, { values });

/** the field labels of a detail change */
export const FIELD_LABELS: Record<string, string> = {
  bank_name: "Bank",
  bank_ac_no: "Account number",
  educore_national_id: "National ID number",
  passport_number: "Passport number",
  qualification: "Qualification",
  school_univ: "Institution",
  level: "Level",
  year_of_passing: "Year awarded",
  maj_opt_subj: "Field of study",
};
