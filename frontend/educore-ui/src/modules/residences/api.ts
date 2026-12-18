import { get, post } from "@/core/api/client";

export type ApplicationStatus = "Applied" | "Allocated" | "Checked in" | "Checked out" | "Not placed" | "Withdrawn";

export interface Room {
  name: string;
  room_number: string;
  beds: number;
  fee: number;
  accessible: 0 | 1;
  disabled: 0 | 1;
  taken: number;
}

export interface Residence {
  name: string;
  residence_name: string;
  campus: string;
  gender: "Mixed" | "Female" | "Male";
  warden: string | null;
  disabled: 0 | 1;
  description: string | null;
  rooms: Room[];
  beds: number;
  taken: number;
}

export interface Waiting {
  name: string;
  student: string;
  student_name: string;
  campus: string | null;
  priority: number;
  first_year: 0 | 1;
  needs_accessible: 0 | 1;
  distance_km: number;
  preferred_residence: string | null;
  applied_on: string;
  note: string | null;
}

export interface Resident {
  name: string;
  student: string;
  student_name: string;
  status: ApplicationStatus;
  residence: string;
  room: string;
  fee_invoice: string | null;
  checked_in_on: string | null;
  checked_out_on: string | null;
  damage_amount: number;
  damage_note: string | null;
}

export interface ResidencesOverview {
  academic_year: string | null;
  academic_years: string[];
  residences: Residence[];
  waiting: Waiting[];
  residents: Resident[];
  campuses: string[];
  can_run: boolean;
  fee_when: string;
  result?: { placed: number; waiting: number };
}

/** who opens residences (educore.facilities.residences.READER_ROLES); the Accommodation Officer runs them */
export const RESIDENCE_ROLES = ["Accommodation Officer", "Registrar", "Student Affairs Officer", "Auditor"];

const API = "educore.api.v1.residences";
export const getResidences = (academicYear?: string | null) => get<ResidencesOverview>(`${API}.overview`, academicYear ? { academic_year: academicYear } : {});
export const saveResidence = (data: Partial<Residence>, name?: string) => post<ResidencesOverview>(`${API}.save_residence`, { data, ...(name ? { name } : {}) });
export const saveRoom = (data: Partial<Room> & { residence: string }, name?: string) => post<ResidencesOverview>(`${API}.save_room`, { data, ...(name ? { name } : {}) });
export const allocate = (application: string, room: string) => post<ResidencesOverview>(`${API}.allocate`, { application, room });
export const allocateAll = (academicYear: string | null) => post<ResidencesOverview>(`${API}.allocate_all`, academicYear ? { academic_year: academicYear } : {});
export const notPlaced = (application: string, note: string) => post<ResidencesOverview>(`${API}.not_placed`, { application, note });
export const checkIn = (application: string) => post<ResidencesOverview>(`${API}.check_in`, { application });
export const checkOut = (application: string, damage: number, note: string) => post<ResidencesOverview>(`${API}.check_out`, { application, damage, note });
export const withdrawApplication = (application: string) => post<ResidencesOverview>(`${API}.withdraw`, { application });

export interface MyResidence {
  academic_year: string | null;
  applications: { name: string; academic_year: string; status: ApplicationStatus; preferred_residence: string | null; residence: string | null; room: string | null; checked_in_on: string | null; checked_out_on: string | null; damage_amount: number; applied_on: string }[];
  residences: { name: string; residence_name: string; gender: string }[];
}
export const getMyResidence = () => get<MyResidence>(`${API}.mine`);
export const applyForResidence = (args: { distance_km: number; preferred_residence?: string | null; note?: string }) => post<MyResidence>(`${API}.apply`, args);
export const withdrawMyApplication = (application: string) => post<MyResidence>(`${API}.withdraw_mine`, { application });
