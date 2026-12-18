import { get, post } from "@/core/api/client";

const API = "educore.api.v1.announcements";

/** who sends announcements (each within their own reach); students read theirs; the auditor reads what was sent */
export const SEND_ROLES = ["Registrar", "Executive Management", "Student Affairs Officer", "Dean", "Faculty Officer", "Head of Department", "Lecturer"];
export const ANNOUNCEMENT_ROLES = [...SEND_ROLES, "Student", "Internal Auditor"];

export type Audience = "All students" | "Campus" | "Faculty" | "Programme" | "Year group" | "Class";

export interface Received {
  name: string;
  title: string;
  message: string;
  published_by: string;
  published_on: string;
}

export interface Announcement {
  name: string;
  title: string;
  message: string;
  audience: Audience;
  campus: string | null;
  faculty: string | null;
  program: string | null;
  year: number;
  student_group: string | null;
  status: "Draft" | "Published" | "Withdrawn";
  by_email: number;
  by_text: number;
  to_guardians: number;
  shown_until: string | null;
  published_by: string | null;
  published_on: string | null;
  recipients: number;
  read: number;
}

export interface ComposeOptions {
  audiences: Audience[];
  campuses: string[];
  faculties: string[];
  programmes: string[];
  classes: string[];
  by_text: boolean;
  to_guardians: boolean;
  days: number;
}

export interface AnnouncementsOverview {
  received: Received[];
  can_send: boolean;
  sent: Announcement[];
  options: ComposeOptions | null;
}

export interface Draft {
  title: string;
  message: string;
  audience: Audience | null;
  campus: string | null;
  faculty: string | null;
  program: string | null;
  year: number | null;
  student_group: string | null;
  by_email: boolean;
  by_text: boolean;
  to_guardians: boolean;
  shown_until: string | null;
}

export const getAnnouncements = () => get<AnnouncementsOverview>(`${API}.overview`);
export const saveAnnouncement = (data: Draft, name?: string | null) => post<Announcement>(`${API}.save`, { data: JSON.stringify(data), name: name ?? null });
export const publishAnnouncement = (name: string) => post<Announcement>(`${API}.publish`, { name });
export const withdrawAnnouncement = (name: string) => post<Announcement>(`${API}.withdraw`, { name });
export const discardAnnouncement = (name: string) => post<{ ok: boolean }>(`${API}.discard`, { name });
