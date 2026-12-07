import { get, http, post, toApiError } from "@/core/api/client";

/** The signed-in person's own profile (educore.api.v1.profile) */
const API = "educore.api.v1.profile";

export interface Profile {
  user: string;
  full_name: string;
  email: string;
  user_image: string | null;
  positions: string[];
  campuses: string[];
  units: string[];
  student: { name: string; student_name: string; student_email_id: string | null } | null;
  employee: { name: string; designation: string | null; department: string | null } | null;
  last_login: string | null;
  last_password_reset: string | null;
}

export const getProfile = () => get<Profile>(`${API}.me`);
export const removePhoto = () => post<Profile>(`${API}.remove_photo`);
export const changePassword = (old_password: string, new_password: string, sign_out_elsewhere: boolean) =>
  post<{ changed: boolean }>(`${API}.change_password`, { old_password, new_password, sign_out_elsewhere: sign_out_elsewhere ? 1 : 0 });

export async function setPhoto(file: File): Promise<Profile> {
  const form = new FormData();
  form.append("file", file);
  try {
    return (await http.post<{ message: Profile }>(`/api/method/${API}.set_photo`, form)).data.message;
  } catch (error) {
    throw toApiError(error);
  }
}
