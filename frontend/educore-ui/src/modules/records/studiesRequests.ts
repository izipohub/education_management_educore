import { get, post } from "@/core/api/client";

const API = "educore.api.v1.studies_requests";

/** who decides requests to interrupt or cancel studies by default; the approval matrix ("studies_request") may add others */
export const DECIDE_ROLES = ["Registrar", "Registry Officer"];

export type RequestType = "Interruption" | "Cancellation" | "Campus transfer";
export type RequestStatus = "Submitted" | "Approved" | "Declined";

export interface StudiesRequest {
  name: string;
  request_type: RequestType;
  student: string;
  student_name: string;
  program: string | null;
  campus: string | null;
  academic_year: string | null;
  last_day: string | null;
  return_year: string | null;
  to_offering: string | null;
  to_campus: string | null;
  from_year: string | null;
  reason: string;
  status: RequestStatus;
  submitted_on: string | null;
  reviewed_on: string | null;
  review_note: string | null;
  /** the modules the student came off when the request was approved */
  courses_withdrawn?: string | null;
  /** waiting requests: why the last day attending needs the Registry's check (approved only with a note) */
  flags?: string[];
  /** approved cancellations and interruptions: what the refund schedule credited */
  refunded?: number | null;
}

export interface MyStudiesRequests {
  requests: StudiesRequest[];
  can_request: boolean;
  academic_year: string | null;
  return_years: string[];
  interrupted_until: string | null;
  campus: string | null;
  /** the registration date: the earliest last day attending that can be given */
  registered_on: string | null;
  /** the programme at the other campuses, and the years a move can start from */
  transfer_offerings: { name: string; campus: string; mode_of_study: string }[];
  transfer_years: string[];
}

export interface RequestQueue {
  rows: StudiesRequest[];
  counts: Record<RequestStatus, number>;
}

export const myStudiesRequests = () => get<MyStudiesRequests>(`${API}.mine`);
export const requestStudiesChange = (
  request_type: RequestType,
  last_day: string | null,
  reason: string,
  return_year?: string | null,
  move?: { to_offering: string; from_year: string },
) => post<MyStudiesRequests>(`${API}.request`, { request_type, last_day, reason, return_year, ...move });

/** a request in words */
export function describeRequest(r: Pick<StudiesRequest, "request_type" | "return_year" | "to_campus" | "from_year">): string {
  if (r.request_type === "Interruption") return `Interrupt studies, returning in ${r.return_year}`;
  if (r.request_type === "Campus transfer") return `Move to ${r.to_campus} from ${r.from_year}`;
  return "Cancel studies";
}
export const requestQueue = (status: RequestStatus) => get<RequestQueue>(`${API}.queue`, { status });
/** a flagged last day needs a note; the Registry may correct the day, with a note */
export const approveRequest = (name: string, note?: string, last_day?: string | null) =>
  post<RequestQueue>(`${API}.approve`, { name, note: note || undefined, last_day: last_day || undefined });
export const declineRequest = (name: string, note: string) => post<RequestQueue>(`${API}.decline`, { name, note });
export const resumeStudies = (student: string) => post<{ student: string }>(`${API}.resume`, { student });
