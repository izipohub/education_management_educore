import { get, post } from "@/core/api/client";

/** Purchase requests and asset disposals (educore.api.v1.purchase_requests; educore.procurement) */
const API = "educore.api.v1.purchase_requests";

export type RequestStatus =
  | "With budget holder"
  | "With Bursar"
  | "Approved"
  | "Ordered"
  | "Received"
  | "Returned"
  | "Not approved"
  | "Withdrawn"
  | "Closed";

export interface RequestItem {
  description: string;
  qty: number;
  uom?: string | null;
  rate: number;
  amount?: number;
}
export interface PurchaseRequest {
  name: string;
  status: RequestStatus;
  employee_name: string;
  requester: string;
  department: string;
  campus: string | null;
  purpose: string;
  needed_by: string | null;
  total: number;
  quotes_needed: string | null;
  budget_year: number;
  budget: number;
  budget_left: number;
  over_budget: boolean;
  sent_on: string | null;
  items: RequestItem[];
  budget_holder_name: string | null;
  budget_holder_on: string | null;
  budget_holder_note: string | null;
  bursar_name: string | null;
  bursar_on: string | null;
  bursar_note: string | null;
  closed_note: string | null;
  orders: { supplier: string; total: number; received: number; date: string }[];
  can_decide: boolean;
  needs_bursar: boolean;
  can_withdraw: boolean;
  can_change: boolean;
}
export interface Disposal {
  name: string;
  asset: string;
  asset_name: string;
  method: "Write-off" | "Sale" | "Donation";
  reason: string;
  proceeds: number | null;
  recipient: string | null;
  requested_by_name: string;
  requested_on: string;
}
export interface Purchasing {
  can_request: boolean;
  mine: PurchaseRequest[];
  to_decide: PurchaseRequest[];
  decides: boolean;
  disposals: Disposal[];
  decides_disposals: boolean;
  units: { name: string; department_name: string }[];
  campuses: string[];
  my_unit: string | null;
  my_campus: string | null;
  limits: { one_quote: number; three_quotes: number; bursar_over: number };
}
export interface Budget {
  year: number;
  /** how the financial year is written: "2026", or "2026-2027" when it runs across two calendar years */
  label?: string;
  set: boolean;
  amount: number;
  committed: number;
  left: number;
}
export interface RequestValues {
  department: string;
  campus: string | null;
  purpose: string;
  needed_by: string | null;
  items: RequestItem[];
}

export const getPurchasing = () => get<Purchasing>(`${API}.overview`);
export const getBudget = (department: string) => get<Budget>(`${API}.budget`, { department });
export const sendRequest = (values: RequestValues, name?: string) => post<Purchasing>(`${API}.send`, { values: JSON.stringify(values), name });
export const withdrawRequest = (name: string) => post<Purchasing>(`${API}.withdraw`, { name });
export const decideRequest = (name: string, action: "approve" | "return" | "reject", note?: string) => post<Purchasing>(`${API}.decide`, { name, action, note });
export const decideDisposal = (name: string, approve: boolean, note?: string) => post<Purchasing>(`${API}.decide_disposal`, { name, approve: approve ? 1 : 0, note });

/** the estimated total of the lines */
export const totalOf = (items: RequestItem[]) => items.reduce((sum, i) => sum + (Number(i.qty) || 0) * (Number(i.rate) || 0), 0);

/** the quotations a purchase of this amount needs, by the university's limits */
export function quotesFor(amount: number, limits: Purchasing["limits"]): string {
  if (amount <= limits.one_quote) return "One quotation";
  if (amount <= limits.three_quotes) return "Three quotations";
  return "Bid committee";
}
