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
export interface RunSummary {
  name: string;
  period: string;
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
  no_bank: string[];
  without_salary: { employee: string; employee_name: string; designation: string | null }[];
  can_prepare: boolean;
  own: boolean;
  settings: TablesStatus;
}
export interface PayrollOverview {
  runs: RunSummary[];
  settings: TablesStatus;
  can_prepare: boolean;
  can_approve: boolean;
  can_confirm: boolean;
  this_month: string;
  to_decide: number;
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
export const prepareRun = (period: string) => post<Run>(`${API}.prepare`, { period });
export const submitRun = (name: string) => post<Run>(`${API}.submit`, { name });
export const decideRun = (name: string, approve: boolean, note?: string) => post<Run>(`${API}.decide`, { name, approve: approve ? 1 : 0, note });
export const paymentListUrl = (name: string, format: "csv" | "xlsx", bank?: string) =>
  `/api/method/${API}.payment_list?name=${encodeURIComponent(name)}&format=${format}${bank ? `&bank=${encodeURIComponent(bank)}` : ""}`;
export const getSalaries = () => get<{ rows: SalaryRow[]; can_edit: boolean }>(`${API}.salaries`);
export const setSalary = (employee: string, from_date: string, values: Omit<Salary, "from_date">) =>
  post<{ rows: SalaryRow[]; can_edit: boolean }>(`${API}.set_salary`, { employee, from_date, values });
export const getTaxTables = () => get<TaxTables>(`${API}.settings`);
export const saveTaxTables = (values: Partial<TaxTables>) => post<TaxTables>(`${API}.save_settings`, { values });
export const confirmTaxTables = () => post<TaxTables>(`${API}.confirm_settings`);
