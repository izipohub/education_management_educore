import { get, post } from "@/core/api/client";
import type { Result } from "./api";

/** a change to a published result: raised by the lecturer or the examinations office, recommended by the department,
 *  approved on the examination board's decision (educore.api.v1.result_amendments) */
export type AmendmentKind = "Correction" | "Re-mark" | "Appeal";
export type AmendmentStatus = "Requested" | "Recommended" | "Approved" | "Rejected";
export type Sitting = "Main" | "Special" | "Supplementary";
export const KINDS: { value: AmendmentKind; label: string }[] = [
  { value: "Correction", label: "Correction of an error" },
  { value: "Re-mark", label: "Re-mark" },
  { value: "Appeal", label: "Appeal" },
];

export interface Amendment {
  name: string;
  student: string;
  student_name: string;
  kind: AmendmentKind;
  sitting: Sitting;
  status: AmendmentStatus;
  reason: string;
  service_request: string | null;
  old_ca_mark: number | null;
  old_exam_mark: number | null;
  old_final_mark: number | null;
  old_result: Result | null;
  new_ca_mark: number | null;
  new_exam_mark: number | null;
  new_final_mark: number | null;
  new_result: Result | null;
  recommendation: string | null;
  board_reference: string | null;
  decision_note: string | null;
  requested_by: string | null;
  requested_on: string | null;
  recommended_by: string | null;
  recommended_on: string | null;
  decided_by: string | null;
  decided_on: string | null;
  can_recommend: boolean;
  can_decide: boolean;
  /** in the list of changes waiting for this person */
  group?: string;
  course?: string;
}

export interface ClassAmendments {
  amendments: Amendment[];
  can_raise: boolean;
  /** student: the examinations whose marks their published result rests on */
  sittings: Record<string, Sitting[]>;
}

const API = "educore.api.v1.result_amendments";
export const classAmendments = (group: string) => get<ClassAmendments>(`${API}.of_class`, { group });
export const waitingAmendments = () => get<Amendment[]>(`${API}.waiting`);
export const raiseAmendment = (
  group: string,
  data: { student: string; kind: AmendmentKind; reason: string; sitting: Sitting; ca_mark?: number | null; exam_mark?: number | null; service_request?: string | null },
) => post<ClassAmendments>(`${API}.raise_amendment`, { group, ...data });
export const recommendAmendment = (name: string, data: { ca_mark?: number | null; exam_mark?: number | null; note?: string }) =>
  post<ClassAmendments>(`${API}.recommend`, { name, ...data });
export const rejectAmendment = (name: string, note: string) => post<ClassAmendments>(`${API}.reject`, { name, note });
export const approveAmendment = (name: string, boardReference: string, note?: string) =>
  post<ClassAmendments>(`${API}.approve`, { name, board_reference: boardReference, note });
