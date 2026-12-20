import { get, post } from "@/core/api/client";

/** who records sponsors and the students they pay for (educore.api.v1.sponsors.SPONSOR_ROLES) */
export const SPONSOR_ROLES = ["Bursar", "Finance Officer", "Student Fees Officer", "Financial Aid Officer"];

export type SponsorshipStatus = "Waiting for approval" | "Recorded" | "Invoiced" | "Nothing to invoice" | "Withdrawn";
export type CoverType = "Full fees" | "Percent of fees" | "Amount";

export interface SponsorRow {
  name: string;
  sponsor_name: string;
  sponsor_type: string;
  disabled: 0 | 1;
  students: number;
  invoiced: number;
  owing: number;
}

export interface SponsorDetails {
  sponsor_name: string;
  sponsor_type: string;
  contact_person: string | null;
  email: string | null;
  phone: string | null;
  address: string | null;
  payment_days: number;
  /** blank: the university's setting (educore.finance.remittance) */
  payment_allocation: "" | PaymentAllocation | null;
  disabled: 0 | 1;
}

export type PaymentAllocation = "Oldest invoices first" | "By remittance";

export interface Remittance {
  name: string;
  payment_entry: string;
  payment_date: string | null;
  reference: string | null;
  total: number;
  students: number;
  recorded_on: string | null;
  recorded_by_name: string | null;
}

export interface RemittanceOptions {
  payments: { name: string; posting_date: string; paid_amount: number; unallocated_amount: number; reference_no: string | null }[];
  invoices: { invoice: string; posting_date: string; total: number; owing: number; student: string | null; student_name: string | null; academic_year: string | null }[];
}

export interface SponsoredStudent {
  name: string;
  student: string;
  student_name: string;
  program: string | null;
  campus: string | null;
  cover: string;
  amount: number;
  owing: number;
  status: SponsorshipStatus;
  sponsor_reference: string | null;
  sponsor_invoice: string | null;
  can_withdraw: boolean;
  /** waiting, recorded by someone else, and the signed-in user holds the Sponsorships approval */
  can_approve: boolean;
  recorded_by: string | null;
  approved_by: string | null;
  decision_note: string | null;
  /** the sponsor confirmed the student on its own page */
  sponsor_confirmed_on: string | null;
  /** the sponsor asked to end it: Financial Aid withdraws it */
  end_requested_on: string | null;
  end_reason: string | null;
}

export interface Sponsor extends SponsorDetails {
  name: string;
  customer: string | null;
  academic_year: string | null;
  academic_years: string[];
  students: SponsoredStudent[];
  /** registered students who named this sponsor on their application, with no sponsorship recorded yet */
  named: { student: string; student_name: string; program: string | null; campus: string | null }[];
  payments: { name: string; posting_date: string; paid_amount: number; unallocated_amount: number; reference_no: string | null }[];
  totals: { students: number; invoiced: number; owing_year: number; owing: number; waiting: number; to_approve: number };
  types: string[];
  cover_types: CoverType[];
  /** the sponsor's own login (educore.finance.sponsor_portal) */
  portal_user: string | null;
  /** the university gives sponsors logins (Institution Settings) */
  logins_on: boolean;
  can_give_login: boolean;
  /** its payments wait for Finance to set them against the students it names */
  by_remittance: boolean;
  remittance_default: boolean;
  can_allocate: boolean;
  remittances: Remittance[];
}

const API = "educore.api.v1.sponsors";
export const listSponsors = (academicYear?: string) =>
  get<{ academic_year: string | null; academic_years: string[]; rows: SponsorRow[]; types: string[] }>(`${API}.sponsors`, academicYear ? { academic_year: academicYear } : {});
export const getSponsor = (name: string, academicYear?: string) => get<Sponsor>(`${API}.sponsor`, { name, ...(academicYear ? { academic_year: academicYear } : {}) });
export const saveSponsor = (data: Partial<SponsorDetails>, name?: string) => post<Sponsor>(`${API}.save_sponsor`, { data, ...(name ? { name } : {}) });
export const addSponsoredStudent = (args: { sponsor_id: string; student: string; academic_year: string; cover_type: CoverType; cover_value?: number; sponsor_reference?: string }) =>
  post<Sponsor>(`${API}.add_student`, args);
export const withdrawSponsorship = (name: string) => post<Sponsor>(`${API}.withdraw`, { name });
export const approveSponsorship = (name: string, note?: string) => post<Sponsor>(`${API}.approve`, { name, ...(note ? { note } : {}) });
export const declineSponsorship = (name: string, note: string) => post<Sponsor>(`${API}.decline`, { name, note });
export const findSponsorStudents = (search: string) =>
  get<{ name: string; student_name: string; campus: string | null }[]>(`${API}.find_students`, { search });
export const giveSponsorLogin = (name: string) => post<{ user: string; already: boolean }>(`${API}.give_login`, { name });
export const takeSponsorLogin = (name: string) => post<{ user: null }>(`${API}.take_login`, { name });
export const getRemittanceOptions = (name: string) => get<RemittanceOptions>(`${API}.remittance_options`, { name });
export const recordRemittance = (args: { name: string; payment_entry: string; rows: { invoice?: string; student?: string; amount: number }[]; reference?: string; note?: string }) =>
  post<Sponsor>(`${API}.record_remittance`, args);
