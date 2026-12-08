import { get, post } from "@/core/api/client";

/** View as, for ICT (educore.api.v1.view_as): see EduCore as one person sees it, read-only; they are told */
const API = "educore.api.v1.view_as";

export interface Viewable {
  user: string;
  full_name: string;
  positions: string[];
}

export const findPeople = (text: string) => get<Viewable[]>(`${API}.people`, { text });
export const startViewAs = (user: string, reason: string) => post<{ user: string }>(`${API}.start`, { user, reason });
