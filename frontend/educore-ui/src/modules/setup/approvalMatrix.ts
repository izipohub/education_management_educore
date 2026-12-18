import { get, post } from "@/core/api/client";

/** educore.api.v1.approvals */
export interface Approval {
  key: string;
  area: string;
  label: string;
  description: string;
  /** the positions that give it now (the built-in Administrator account always does, and is not listed) */
  positions: string[];
  defaults: string[];
  is_default: boolean;
  /** the positions it can be given to */
  eligible: string[];
  /** whether this person keeps it: the Registrar the academic approvals, the Bursar finance and campus facilities */
  can_change: boolean;
  /** the positions that choose who gives it */
  kept_by: string[];
}
export interface ApprovalMatrix {
  approvals: Approval[];
  positions: { role: string; label: string }[];
  /** approvals no enabled login holds any more (a leaver held the last one) */
  unheld?: string[];
}

const API = "educore.api.v1.approvals";
export const getMatrix = () => get<ApprovalMatrix>(`${API}.matrix`);
export const saveApproval = (key: string, positions: string[]) => post<ApprovalMatrix>(`${API}.save`, { key, positions });
export const resetApproval = (key: string) => post<ApprovalMatrix>(`${API}.reset`, { key });
