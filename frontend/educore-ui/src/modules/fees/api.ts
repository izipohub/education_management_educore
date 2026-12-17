import { get, post } from "@/core/api/client";

const COUNTER = "educore.api.v1.counter";
const FIX = "educore.api.v1.fee_corrections";

/** who opens the counter (educore.finance.counter.RECEIPT_ROLES); the "Cash-ups" approval opens it too */
export const COUNTER_ROLES = ["Cashier"];
/** who opens fee corrections (educore.finance.corrections.REQUEST_ROLES and the auditor); the approval opens it too */
export const CORRECTION_ROLES = ["Student Fees Officer", "Finance Officer", "Bursar", "Internal Auditor"];

export type Method = "Cash" | "Card" | "Cheque";

export interface CounterReceipt {
  name: string;
  student: string;
  student_name: string;
  method: Method;
  amount: number;
  reference: string | null;
  received_on: string;
  status: "Issued" | "Reversed";
  cash_up: string | null;
}

export interface CashUp {
  name: string;
  cashier: string;
  cashier_name: string;
  date: string;
  campus: string | null;
  receipts: number;
  status: "Submitted" | "Signed off" | "Returned";
  expected_cash: number;
  expected_card: number;
  expected_cheque: number;
  counted_cash: number;
  counted_card: number;
  counted_cheque: number;
  variance: number;
  note: string | null;
  submitted_on: string | null;
  signed_off_by: string | null;
  signed_off_on: string | null;
  decision_note: string | null;
  can_sign: boolean;
}

export interface CounterOverview {
  is_cashier: boolean;
  can_sign: boolean;
  methods: Method[];
  today: { receipts: CounterReceipt[]; expected: Record<Method, number>; cash_up: CashUp | null } | null;
  cash_ups: CashUp[];
}

export interface FoundStudent {
  name: string;
  student_name: string;
  campus: string | null;
  owing: number;
}

export const getCounter = () => get<CounterOverview>(`${COUNTER}.overview`);
export const findCounterStudents = (search: string) => get<FoundStudent[]>(`${COUNTER}.find_students`, { search });
export const takePayment = (values: { student: string; method: Method; amount: number; reference?: string | null; remarks?: string | null }) =>
  post<CounterOverview & { receipt: string }>(`${COUNTER}.take`, values);
export const submitCashUp = (values: { counted_cash: number; counted_card: number; counted_cheque: number; note?: string | null }) =>
  post<CounterOverview>(`${COUNTER}.cash_up`, values);
export const signOffCashUp = (name: string, note?: string) => post<CounterOverview>(`${COUNTER}.sign_off`, { name, note });
export const returnCashUp = (name: string, reason: string) => post<CounterOverview>(`${COUNTER}.return_cash_up`, { name, reason });
export const receiptUrl = (name: string) => `/api/method/${COUNTER}.receipt?name=${encodeURIComponent(name)}`;

// --- corrections -----------------------------------------------------------------------------------------------------

export type CorrectionType = "Payment Reversal" | "Fee Adjustment" | "Payment Arrangement";
export type CorrectionStatus = "Requested" | "Approved" | "Declined" | "Withdrawn" | "Ended";

interface CorrectionBase {
  name: string;
  kind_of: CorrectionType;
  student: string;
  student_name: string;
  status: CorrectionStatus;
  reason: string;
  requested_by_name: string | null;
  requested_on: string | null;
  decided_by_name: string | null;
  decided_on: string | null;
  decision_note: string | null;
  can_decide: boolean;
  can_withdraw: boolean;
}

export interface Reversal extends CorrectionBase {
  payment_entry: string;
  amount: number;
  source: "Bank statement" | "Counter" | "Online" | "Other";
  counter_receipt: string | null;
  reassign_to: string | null;
  new_payment_entry: string | null;
}

export interface Adjustment extends CorrectionBase {
  kind: "Credit" | "Charge";
  invoice: string | null;
  item: string | null;
  amount: number;
  credit_note: string | null;
  charge_invoice: string | null;
}

export interface Arrangement extends CorrectionBase {
  owing: number;
  total: number;
  starts_on: string | null;
  state: "" | "Kept" | "Behind" | "Completed" | null;
  instalments: { due_date: string; amount: number }[];
  standing: { paid: number; due: number; state: "Kept" | "Behind" | "Completed"; next_due: string | null; covers: number } | null;
}

export interface CorrectionsOverview {
  can_request: boolean;
  can_decide: boolean;
  arrangements_allowed: boolean;
  max_months: number;
  fee_items: string[];
  reversals: Reversal[];
  adjustments: Adjustment[];
  arrangements: Arrangement[];
}

export interface StudentAccount {
  student: string;
  student_name: string;
  owing: number;
  invoices: { name: string; posting_date: string; grand_total: number; outstanding_amount: number; remarks: string | null; creditable: number }[];
  payments: { name: string; posting_date: string; paid_amount: number; reference_no: string | null; source: Reversal["source"]; cashed_up?: boolean }[];
}

export const getCorrections = () => get<CorrectionsOverview>(`${FIX}.overview`);
export const getStudentAccount = (student: string) => get<StudentAccount>(`${FIX}.student`, { student });
export const requestReversal = (values: { payment_entry: string; reason: string; reassign_to?: string | null }) => post<CorrectionsOverview>(`${FIX}.request_reversal`, values);
export const requestAdjustment = (values: { student: string; kind: "Credit" | "Charge"; amount: number; reason: string; invoice?: string | null; item?: string | null }) =>
  post<CorrectionsOverview>(`${FIX}.request_adjustment`, values);
export const requestArrangement = (values: { student: string; instalments: { due_date: string; amount: number }[]; reason: string }) =>
  post<CorrectionsOverview>(`${FIX}.request_arrangement`, { ...values, instalments: JSON.stringify(values.instalments) });
export const approveCorrection = (doctype: CorrectionType, name: string, note?: string) => post<CorrectionsOverview>(`${FIX}.approve`, { doctype, name, note });
export const declineCorrection = (doctype: CorrectionType, name: string, note: string) => post<CorrectionsOverview>(`${FIX}.decline`, { doctype, name, note });
export const withdrawCorrection = (doctype: CorrectionType, name: string) => post<CorrectionsOverview>(`${FIX}.withdraw`, { doctype, name });
export const endArrangement = (name: string, note: string) => post<CorrectionsOverview>(`${FIX}.end_arrangement`, { name, note });
