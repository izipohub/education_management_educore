import { get, http, post, toApiError } from "@/core/api/client";

/** Maintenance requests (educore.api.v1.maintenance; educore.facilities.maintenance) */
const API = "educore.api.v1.maintenance";

export type Priority = "Urgent" | "High" | "Normal" | "Low";
export type FaultStatus = "Reported" | "Assigned" | "On hold" | "Done" | "Withdrawn";
export interface Fault {
  name: string;
  title: string;
  campus: string;
  room: string | null;
  room_name: string | null;
  asset: string | null;
  asset_name: string | null;
  status: FaultStatus;
  priority: Priority;
  due_by: string | null;
  description: string;
  photo: boolean;
  reported_by: string;
  reporter_name: string;
  reporter_kind: "Staff" | "Student";
  technician: string | null;
  technician_name: string | null;
  contractor: string | null;
  assigned_on: string | null;
  done_on: string | null;
  done_note: string | null;
  reopened: number;
  reopen_note: string | null;
  creation: string;
  overdue: boolean;
  can_assign: boolean;
  can_done: boolean;
  can_reopen: boolean;
  can_withdraw: boolean;
  /** on hold: waiting for parts or a contractor, the clock stopped */
  hold_reason: string | null;
  held_since: string | null;
  /** 1: the Facilities Managers were told it is overdue; 2: their line managers too */
  escalated: number;
  can_hold: boolean;
  can_resume: boolean;
}
export type FaultClock = "Working hours" | "All hours";
export interface ClockSettings {
  fault_clock: FaultClock;
  work_day_starts: string;
  work_day_ends: string;
  escalate_after: number;
}
export interface Maintenance {
  mine: Fault[];
  campus: Fault[];
  assigned: Fault[];
  manages: string[];
  campuses: string[];
  priorities: { value: Priority; hours: number }[];
  reopen_days: number;
  clock: ClockSettings;
  technicians: { name: string; employee_name: string }[];
  contractors: string[];
  can_edit_settings: boolean;
}
export interface Places {
  rooms: { name: string; room_name: string }[];
  assets: { name: string; asset_name: string; room: string | null }[];
}
export interface FaultValues {
  campus: string;
  room?: string | null;
  asset?: string | null;
  title: string;
  description: string;
}

export const getMaintenance = () => get<Maintenance>(`${API}.overview`);
export const getPlaces = (campus: string) => get<Places>(`${API}.places`, { campus });
export async function reportFault(values: FaultValues, photo: File | null): Promise<Maintenance> {
  const form = new FormData();
  form.append("values", JSON.stringify(values));
  if (photo) form.append("photo", photo);
  try {
    return (await http.post<{ message: Maintenance }>(`/api/method/${API}.report`, form)).data.message;
  } catch (error) {
    throw toApiError(error);
  }
}
export const assignFault = (name: string, priority: Priority, to: { technician?: string | null; contractor?: string | null }) =>
  post<Maintenance>(`${API}.assign`, { name, priority, technician: to.technician ?? undefined, contractor: to.contractor ?? undefined });
export const faultDone = (name: string, note: string) => post<Maintenance>(`${API}.done`, { name, note });
export const reopenFault = (name: string, note: string) => post<Maintenance>(`${API}.reopen`, { name, note });
export const withdrawFault = (name: string) => post<Maintenance>(`${API}.withdraw`, { name });
export const holdFault = (name: string, reason: string) => post<Maintenance>(`${API}.hold`, { name, reason });
export const resumeFault = (name: string) => post<Maintenance>(`${API}.resume`, { name });
export const saveResponseTimes = (values: Record<Priority | "reopen_days", number> & ClockSettings) => post<Maintenance>(`${API}.save_settings`, { values: JSON.stringify(values) });
export const photoUrl = (name: string) => `/api/method/${API}.photo?name=${encodeURIComponent(name)}`;

/** "4 hours", "3 days", "2 weeks": a response time read aloud */
export function hoursText(hours: number): string {
  if (hours % 168 === 0) return `${hours / 168} week${hours === 168 ? "" : "s"}`;
  if (hours % 24 === 0) return `${hours / 24} day${hours === 24 ? "" : "s"}`;
  return `${hours} hour${hours === 1 ? "" : "s"}`;
}
