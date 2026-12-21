import { get, post } from "@/core/api/client";

/** Payroll (educore.api.v1.payroll; educore.staff.payroll) */
const API = "educore.api.v1.payroll";

/** who works with payroll: the Payroll Officer prepares, Finance confirms the tax tables and pays (the approver: the approval matrix) */
export const PAYROLL_ROLES = ["Payroll Officer", "HR Manager", "Bursar", "Finance Officer"];

export type RunStatus = "Draft" | "Submitted" | "Approved" | "Returned";

export interface TablesStatus {
  tax_year: string | null;
  confirmed: boolean;
  confirmed_by: string | null;
  confirmed_on: string | null;
}
export type RunType = "Regular" | "Off-cycle";
export type AdjustmentStatus = "Pending" | "In payroll" | "Paid" | "Cancelled";
export type AdjustmentKind = "Recalculation" | "Arrears" | "Final pay" | "Correction" | "Other" | "Leave paid on leaving";

export interface RunSummary {
  name: string;
  period: string;
  /** a month's regular payroll, or an extra (off-cycle) payroll once the regular one is approved */
  run_type?: RunType;
  note?: string | null;
  month: string;
  status: RunStatus;
  prepared_by_name: string | null;
  prepared_on: string | null;
  submitted_on: string | null;
  decided_by_name: string | null;
  decided_on: string | null;
  decision_note: string | null;
  staff_count: number;
  total_gross: number;
  total_paye: number;
  total_ssc: number;
  total_pension: number;
  total_net: number;
  can_decide: boolean;
}
export interface PayLine {
  name: string;
  employee: string;
  employee_name: string;
  designation: string | null;
  department: string | null;
  bank_name: string | null;
  bank_ac_no: string | null;
  working_days: number;
  paid_days: number;
  unpaid_leave_days: number;
  basic: number;
  housing_allowance: number;
  transport_allowance: number;
  other_allowance: number;
  claims?: number;
  /** pay added or (negative) deducted by Payroll Adjustments, with their reasons one to a line */
  adjustments?: number;
  adjustments_note?: string | null;
  gross: number;
  pension_employee: number;
  ssc_employee: number;
  paye: number;
  total_deductions: number;
  net: number;
  pension_employer: number;
  ssc_employer: number;
  taxable: number;
}
export interface Run extends RunSummary {
  lines: PayLine[];
  banks: { bank: string; staff: number; amount: number }[];
  /** Finance downloads the bank payment list; each download is recorded, and a second needs a reason */
  can_export?: boolean;
  exports?: string[];
  no_bank: string[];
  without_salary: { employee: string; employee_name: string; designation: string | null }[];
  /** Suspended or Inactive staff this payroll leaves out */
  left_off?: { employee: string; employee_name: string; designation: string | null; status: string }[];
  can_prepare: boolean;
  can_off_cycle?: boolean;
  own: boolean;
  settings: TablesStatus;
  /** for the approver: what changed since the last approved month (not on extra payrolls) */
  changes?: RunChange[];
}
export interface RunChange {
  employee: string;
  employee_name: string;
  kind: "salary" | "new" | "left" | "net";
  detail: string;
  net: number | null;
  net_before: number | null;
}
export interface PayrollOverview {
  runs: RunSummary[];
  settings: TablesStatus;
  can_prepare: boolean;
  can_approve: boolean;
  can_confirm: boolean;
  this_month: string;
  to_decide: number;
  pending_adjustments?: number;
  corrects_paid_months?: boolean;
  can_off_cycle?: boolean;
  salary_changes_to_decide?: number;
}
export interface Adjustment {
  name: string;
  employee: string;
  employee_name: string;
  kind: AdjustmentKind;
  for_period: string | null;
  for_month: string | null;
  reason: string;
  amount: number;
  basic_amount: number;
  status: AdjustmentStatus;
  payroll_run: string | null;
  source: "Recalculation" | "Payroll Officer" | "Leave payout";
  added_by_name: string | null;
  added_on: string | null;
  can_cancel: boolean;
  /** leave paid on leaving (educore.staff.final_pay): the days, the day's pay, and HR's confirmation */
  leave_days: number | null;
  daily_rate: number | null;
  confirmed_by_name: string | null;
  needs_confirmation: boolean;
  can_confirm: boolean;
}
export interface Adjustments {
  rows: Adjustment[];
  staff: { employee: string; employee_name: string }[];
  can_add: boolean;
}
export interface NewAdjustment {
  employee: string;
  amount: number;
  basic_amount: number;
  kind: Exclude<AdjustmentKind, "Recalculation" | "Leave paid on leaving">;
  reason: string;
  for_period?: string | null;
}
export interface Salary {
  from_date: string;
  basic: number;
  housing_allowance: number;
  transport_allowance: number;
  other_allowance: number;
  pension_member: number;
  note: string | null;
}
export interface SalaryRow {
  employee: string;
  employee_name: string;
  designation: string | null;
  department: string | null;
  bank: boolean;
  salary: Salary | null;
  /** the staff member's own record: nobody changes their own salary */
  own?: boolean;
  /** a change asked for and waiting for someone else's approval */
  waiting?: SalaryChange | null;
}
export type SalaryChangeStatus = "Pending" | "Approved" | "Declined" | "Withdrawn";
export interface SalaryChange extends Salary {
  name: string;
  employee: string;
  employee_name: string;
  status: SalaryChangeStatus;
  current_basic: number;
  current_allowances: number;
  requested_by_name: string | null;
  requested_on: string | null;
  decided_by_name: string | null;
  decided_on: string | null;
  decision_note: string | null;
  can_decide: boolean;
  can_withdraw: boolean;
}
export interface Salaries {
  rows: SalaryRow[];
  can_edit: boolean;
  /** a change the Payroll Officer or HR asks for waits for a second person (Institution Settings) */
  needs_approval?: boolean;
  /** waiting for approval first, then the last decided */
  changes?: SalaryChange[];
}
export interface TaxTables extends TablesStatus {
  brackets: { over: number; rate: number }[];
  ssc_rate: number;
  ceilings: { from_date: string; ceiling: number }[];
  pension_fund: string | null;
  pension_employee_rate: number;
  pension_employer_rate: number;
  pension_tax_cap: number;
  can_edit: boolean;
  can_confirm: boolean;
}

export const getPayroll = () => get<PayrollOverview>(`${API}.overview`);
export const getRun = (name: string) => get<Run>(`${API}.run`, { name });
export const prepareRun = (period: string, name?: string) => post<Run>(`${API}.prepare`, name ? { period, name } : { period });
export const prepareOffCycle = (period: string, employees: string[], note: string) => post<Run>(`${API}.prepare_off_cycle`, { period, employees, note });
export const getAdjustments = (status?: "all") => get<Adjustments>(`${API}.adjustments`, status ? { status } : {});
export const addAdjustment = (values: NewAdjustment) => post<Adjustments>(`${API}.add_adjustment`, { ...values });
export const cancelAdjustment = (name: string) => post<Adjustments>(`${API}.cancel_adjustment`, { name });
export const confirmLeavePayout = (name: string, days: number) => post<Adjustments>(`${API}.confirm_leave_payout`, { name, days });
export const submitRun = (name: string) => post<Run>(`${API}.submit`, { name });
export const decideRun = (name: string, approve: boolean, note?: string) => post<Run>(`${API}.decide`, { name, approve: approve ? 1 : 0, note });
export const paymentListUrl = (name: string, format: "csv" | "xlsx", bank?: string, reason?: string) =>
  `/api/method/${API}.payment_list?name=${encodeURIComponent(name)}&format=${format}${bank ? `&bank=${encodeURIComponent(bank)}` : ""}${reason ? `&reason=${encodeURIComponent(reason)}` : ""}`;
export const getSalaries = () => get<Salaries>(`${API}.salaries`);
export const setSalary = (employee: string, from_date: string, values: Omit<Salary, "from_date">) =>
  post<Salaries>(`${API}.set_salary`, { employee, from_date, values });
export const decideSalaryChange = (name: string, approve: boolean, note?: string) =>
  post<Salaries>(`${API}.decide_salary_change`, { name, approve: approve ? 1 : 0, note });
export const withdrawSalaryChange = (name: string) => post<Salaries>(`${API}.withdraw_salary_change`, { name });
export const getTaxTables = () => get<TaxTables>(`${API}.settings`);
export const saveTaxTables = (values: Partial<TaxTables>) => post<TaxTables>(`${API}.save_settings`, { values });
export const confirmTaxTables = () => post<TaxTables>(`${API}.confirm_settings`);
