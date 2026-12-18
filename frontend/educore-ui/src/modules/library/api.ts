import { get, post } from "@/core/api/client";

const API = "educore.api.v1.library";

/** the Librarian places and lifts the library's holds (educore.finance.library) */
export const LIBRARY_ROLES = ["Librarian"];

export interface LibraryHold {
  name: string;
  student: string;
  student_name: string;
  reason: string;
  placed_by_name: string;
  placed_on: string;
}

export const getLibraryHolds = () => get<{ holds: LibraryHold[] }>(`${API}.holds`);
export const placeLibraryHold = (student_id: string, reason: string) => post<{ holds: LibraryHold[] }>(`${API}.place`, { student_id, reason });
export const liftLibraryHold = (hold: string, note: string) => post<{ holds: LibraryHold[] }>(`${API}.lift`, { hold, note });
