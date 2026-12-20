import { get, post } from "@/core/api/client";

/** who asks for fee refunds (educore.api.v1.refunds.REFUND_ROLES); the Bursar decides */
export const REFUND_ROLES = ["Bursar", "Finance Officer", "Student Fees Officer"];
export type RefundStatus = "Requested" | "Approved" | "Paid" | "Rejected";

export interface Refund {
  name: string;
  student: string;
  student_name: string;
  campus: string | null;
  amount: number;
  reason: string;
  status: RefundStatus;
  /** the draft payment in ERPNext that Finance completes and submits */
  payment_entry: string | null;
  requested_by: string;
  requested_by_name: string | null;
  requested_on: string | null;
  decided_by: string | null;
  decided_by_name: string | null;
  decided_on: string | null;
  decision_note: string | null;
  can_decide: boolean;
}

const API = "educore.api.v1.refunds";
export const listRefunds = () => get<{ rows: Refund[]; can_decide: boolean }>(`${API}.refunds_list`);
export const requestRefund = (body: { student_id: string; amount: number; reason: string }) => post<Refund>(`${API}.request`, body);
export const approveRefund = (name: string, note?: string) => post<Refund>(`${API}.approve`, { name, note });
export const rejectRefund = (name: string, note: string) => post<Refund>(`${API}.reject`, { name, note });
