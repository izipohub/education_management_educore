import { get, post } from "@/core/api/client";
import type { Waiver } from "./waivers";
import type { Refund } from "./refunds";

/** who places and lifts holds (educore.api.v1.clearance.CLEARANCE_ROLES) */
export const CLEARANCE_ROLES = ["Bursar", "Finance Officer", "Student Fees Officer"];

export interface ClearanceRow {
  name: string;
  student_name: string;
  campus: string | null;
  owing: number;
  holds: number;
  cleared: boolean;
}

export interface Hold {
  name: string;
  /** the office that placed it; Finance lifts only its own */
  office?: string;
  reason: string;
  status?: "Active" | "Lifted";
  placed_by: string;
  placed_on: string;
  lifted_by?: string | null;
  lifted_on?: string | null;
  lift_note?: string | null;
}

export interface StudentClearance {
  name: string;
  student_name: string;
  campus: string | null;
  student_email_id: string | null;
  cleared: boolean;
  owing: number;
  holds: Hold[];
  reasons: string[];
  invoices: { name: string; posting_date: string; due_date: string; grand_total: number; outstanding_amount: number; remarks: string | null; is_return: 0 | 1 }[];
  history: Hold[];
  sponsors: { sponsor_name: string; academic_year: string; amount: number; status: string }[];
  /** fee waivers, newest first, and the years one can be requested for */
  waivers: Waiver[];
  waiver_years: string[];
  /** refunds of a credit balance, newest first, and what can still be refunded */
  refunds: Refund[];
  credit_balance: number;
}

const API = "educore.api.v1.clearance";
export const listClearance = () => get<{ rows: ClearanceRow[]; max_owing: number }>(`${API}.students`);
export const getClearance = (name: string) => get<StudentClearance>(`${API}.student`, { name });
export const placeHold = (student: string, reason: string) => post<StudentClearance>(`${API}.place_hold`, { student_id: student, reason });
export const liftHold = (hold: string, note: string) => post<StudentClearance>(`${API}.lift_hold`, { hold, note });
