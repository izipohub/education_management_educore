import { get } from "@/core/api/client";
import type { ClassAttendance, Enrolment, Fees, MyModuleAssessments, StudentOverview } from "@/modules/student/api";

/** a student whose records the signed-in guardian may see: under 18, or the student shares them */
export interface Ward {
  student: string;
  name: string;
  campus: string | null;
  relation: string | null;
}

export interface Notice {
  name: string;
  title: string;
  message: string;
  published_on: string;
}

export interface WardRecord {
  student: { number: string; name: string; campus: string | null; minor: boolean };
  enrolments: Enrolment[];
  results: { academic_year: string | null; modules: MyModuleAssessments[] };
  ahead: StudentOverview["ahead"];
  attendance: ClassAttendance[];
  holds: StudentOverview["holds"];
  /** null when the university does not show guardians the fees */
  fees: Pick<Fees, "billed" | "paid" | "owing" | "overdue" | "next_due" | "next_amount" | "entries" | "how_to_pay"> | null;
  notices: Notice[];
}

const API = "educore.api.v1.guardian";
export const getWards = () => get<{ wards: Ward[] }>(`${API}.wards`);
export const getWard = (student: string) => get<WardRecord>(`${API}.ward`, { student });
