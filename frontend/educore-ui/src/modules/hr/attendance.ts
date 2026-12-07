import { get, post } from "@/core/api/client";

/** Staff check-in (educore.api.v1.staff_attendance; educore.staff.attendance) */
const API = "educore.api.v1.staff_attendance";

export type Flag = "Late" | "Left early" | "No check-out" | "Absent";
export type Outcome = "Excused" | "Not excused" | "Unpaid leave";

export interface Day {
  date: string;
  /** a weekend or university holiday */
  holiday: string | null;
  /** approved leave that day */
  leave: string | null;
  half_day: boolean;
  /** a working day since checking in began */
  judged: boolean;
  first_in: string | null;
  last_out: string | null;
  in_now: boolean;
  /** the reasons given for checking in or out away from campus */
  away: string[];
  flags: Flag[];
  explanation: string | null;
  outcome: Outcome | null;
  decision_note: string | null;
}
export interface Hours {
  starts_at: string;
  ends_at: string;
  grace_minutes: number;
}
export interface MyAttendance {
  checks_in: boolean;
  next?: "IN" | "OUT";
  today?: Day;
  days?: Day[];
  month?: string;
  hours?: Hours;
  /** HR has set at least one campus's location */
  located?: boolean;
  to_explain?: number;
}
export interface NeedsReason {
  needs_reason: true;
  log_type: "IN" | "OUT";
  located: boolean;
  campus: string | null;
  distance: number | null;
}
export type CheckResult = NeedsReason | (MyAttendance & { needs_reason: false; log_type: "IN" | "OUT"; time: string; off_campus: boolean });

export interface StaffDay extends Day {
  employee: string;
  employee_name: string;
  department?: string | null;
  designation?: string | null;
}
export interface TeamAttendance {
  today: StaffDay[];
  review: StaffDay[];
  hours: Hours;
  is_hr: boolean;
}
export interface ReportRow {
  employee: string;
  employee_name: string;
  working_days: number;
  present: number;
  late: number;
  left_early: number;
  no_check_out: number;
  absent: number;
  unpaid: number;
  on_leave: number;
  away: number;
}
export interface CampusPoint {
  name: string;
  campus_name: string;
  latitude: number | null;
  longitude: number | null;
  check_in_radius: number;
}
export interface AttendanceSetup extends Hours {
  checking_from: string | null;
  exempt: string[];
  positions: string[];
  campuses: CampusPoint[];
  can_edit: boolean;
}

export const getMine = (month?: string) => get<MyAttendance>(`${API}.mine`, month ? { month } : undefined);
export const checkInOrOut = (place: Place | null, reason?: string) =>
  post<CheckResult>(`${API}.check`, { latitude: place?.latitude, longitude: place?.longitude, accuracy: place?.accuracy, reason });
export const explainDay = (date: string, explanation: string, month?: string) => post<MyAttendance>(`${API}.explain`, { date, explanation, month });
export const getTeam = () => get<TeamAttendance>(`${API}.team`);
export const decideDay = (employee: string, date: string, outcome: Outcome, note?: string) => post<TeamAttendance>(`${API}.decide`, { employee, date, outcome, note });
export const getReport = (month: string) => get<{ month: string; rows: ReportRow[] }>(`${API}.report`, { month });
export const getSetup = () => get<AttendanceSetup>(`${API}.setup`);
export const saveSetup = (values: Pick<AttendanceSetup, "starts_at" | "ends_at" | "grace_minutes" | "checking_from" | "exempt">) =>
  post<AttendanceSetup>(`${API}.save_setup`, { values: JSON.stringify(values) });
export const saveCampus = (campus: string, latitude: number | null, longitude: number | null, radius: number) =>
  post<AttendanceSetup>(`${API}.save_campus`, { campus, latitude, longitude, radius });

export interface Place {
  latitude: number;
  longitude: number;
  accuracy: number;
}
/** The device's location, or null when it gives none (refused, unavailable or too slow) */
export function locate(timeout = 15000): Promise<Place | null> {
  return new Promise((resolve) => {
    if (!("geolocation" in navigator)) return resolve(null);
    navigator.geolocation.getCurrentPosition(
      (p) => resolve({ latitude: p.coords.latitude, longitude: p.coords.longitude, accuracy: Math.round(p.coords.accuracy) }),
      () => resolve(null),
      { enableHighAccuracy: true, timeout, maximumAge: 60000 },
    );
  });
}

/** How a day reads in a list: on leave, a holiday, its times, or nothing yet */
export function describeDay(d: Day): string {
  if (d.leave && !d.half_day) return d.leave;
  const times = d.first_in ? `${d.first_in} to ${d.in_now ? "now" : (d.last_out ?? "no check-out")}` : "";
  if (d.holiday) return times ? `${d.holiday} · ${times}` : d.holiday;
  if (times) return d.half_day && d.leave ? `${times} · half day ${d.leave.toLowerCase()}` : times;
  return d.judged ? "No check-in" : "";
}

/** a month's first day, a number of months away */
export function shiftMonth(month: string, by: number): string {
  const [y, m] = month.split("-").map(Number) as [number, number];
  const d = new Date(Date.UTC(y, m - 1 + by, 1));
  return d.toISOString().slice(0, 10);
}
