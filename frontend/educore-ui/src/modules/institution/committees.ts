import { get, post } from "@/core/api/client";

export interface CommitteeRow {
  name: string;
  kind: string;
  faculty: string | null;
  active: boolean;
  chair: string | null;
  secretary: string | null;
  /** in office today */
  members: number;
  next_meeting: string | null;
  resolutions: number;
}

export interface Member {
  name?: string;
  member_name: string;
  user: string | null;
  role: string;
  from_date: string | null;
  until: string | null;
  in_office?: boolean;
}

export interface Meeting {
  name: string;
  meeting_date: string;
  status: "Scheduled" | "Held" | "Cancelled";
  venue: string | null;
  notes: string | null;
  /** who attended a meeting held, and whether enough were present to decide */
  attendance?: Attendance[];
  present?: number;
  quorum?: number;
  quorate?: 0 | 1;
  /** a draft until a later meeting confirms them */
  minutes?: string | null;
  minutes_status?: "Draft" | "Confirmed" | null;
  minutes_confirmed_at?: string | null;
}
export interface Attendance {
  member_name: string;
  user?: string | null;
  member_role?: string | null;
  attendance: "Present" | "Apologies" | "Absent";
}

export interface Resolution {
  name: string;
  reference: string;
  resolved_on: string;
  title: string;
  decision: string | null;
  meeting: string | null;
  /** the record it decided, if any */
  subject: { doctype: string; name: string; programme?: string } | null;
  status: "In force" | "Rescinded";
  rescinded_on: string | null;
  rescinded_reason: string | null;
}

export interface Committee {
  name: string;
  kind: string;
  faculty: string | null;
  faculty_name: string | null;
  active: boolean;
  terms_of_reference: string | null;
  /** members present for it to decide; own_quorum is the committee's own number, if set */
  quorum: number;
  own_quorum: number | null;
  members: Member[];
  meetings: Meeting[];
  resolutions: Resolution[];
  kinds: string[];
  roles: string[];
  /** the Registrar's office: the committee and its members */
  can_edit: boolean;
  /** its secretary or the Registrar's office: meetings and resolutions */
  can_record: boolean;
  /** a disciplinary or appeals committee this person does not sit on: its notes and resolutions are not sent */
  confidential?: boolean;
}

export type CommitteeInput = {
  committee_name?: string;
  kind: string;
  faculty: string | null;
  active: boolean;
  terms_of_reference: string;
  members: Member[];
  quorum?: number | null;
};

const API = "educore.api.v1.committees";
export const listCommittees = () => get<{ rows: CommitteeRow[]; can_edit: boolean; secretary_of: string[] }>(`${API}.committees`);
export const getCommittee = (name: string) => get<Committee>(`${API}.committee`, { name });
export const listFaculties = () => get<{ value: string; label: string }[]>(`${API}.faculties`);
export const listStaff = () => get<{ value: string; label: string }[]>(`${API}.staff`);
export const committeeNames = () => get<string[]>(`${API}.names`);
export const saveCommittee = (name: string | null, values: CommitteeInput) => post<Committee>(`${API}.save_committee`, { ...(name ? { name } : {}), ...values });
export const saveMeeting = (committee_name: string, name: string | null, values: Omit<Meeting, "name">) =>
  post<Committee>(`${API}.save_meeting`, { committee_name, ...(name ? { name } : {}), ...values });
export const saveResolution = (
  committee_name: string,
  name: string | null,
  values: { reference: string; resolved_on: string; title: string; decision: string; meeting: string | null },
) => post<Committee>(`${API}.save_resolution`, { committee_name, ...(name ? { name } : {}), ...values });
export const saveAttendance = (meeting: string, rows: Attendance[]) => post<Committee>(`${API}.save_attendance`, { meeting, rows: JSON.stringify(rows) });
export const saveMinutes = (meeting: string, minutes: string) => post<Committee>(`${API}.save_minutes`, { meeting, minutes });
export const confirmMinutes = (meeting: string, at_meeting: string) => post<Committee>(`${API}.confirm_minutes`, { meeting, at_meeting });
export const rescindResolution = (name: string, reason: string) => post<Committee>(`${API}.rescind_resolution`, { name, reason });
export const listResolutions = (committee_name: string) =>
  get<{ value: string; label: string; resolved_on: string }[]>(`${API}.resolutions`, { committee_name });

/** where a record a resolution decided is opened */
export function subjectLink(s: Resolution["subject"]): { to: string; label: string } | null {
  if (!s) return null;
  if (s.doctype === "Curriculum Version" && s.programme)
    return { to: `/curriculum/${encodeURIComponent(s.programme)}?version=${encodeURIComponent(s.name)}`, label: `${s.programme}, curriculum version ${s.name.split("-V")[1] ?? s.name}` };
  if (s.doctype === "Disciplinary Case") return { to: `/discipline/${encodeURIComponent(s.name)}`, label: `Disciplinary case ${s.name}` };
  return { to: "", label: `${s.doctype} ${s.name}` };
}
