import { get, post } from "@/core/api/client";

export type Category = "Holiday" | "Teaching" | "Registration" | "Examinations" | "Graduation" | "Meeting" | "Other";

/** a date on the calendar; source says where it is kept (only "event" is changed on the calendar itself) */
export interface CalendarDate {
  title: string;
  category: Category;
  starts_on: string;
  /** null: one day */
  ends_on: string | null;
  source: "term" | "registration" | "examinations" | "event" | "meeting";
  name: string;
  no_classes?: boolean;
  for_students?: boolean;
  notes?: string | null;
  /** a date for one campus or mode of study only (blank: everyone) */
  campus?: string | null;
  mode_of_study?: string | null;
  committee?: string;
  /** an examination session not yet published (staff only) */
  draft?: boolean;
}

export interface Semester {
  name: string;
  term_name: string;
  starts_on: string;
  ends_on: string;
}

export interface CalendarYear {
  years: string[];
  academic_year: string | null;
  starts_on: string | null;
  ends_on: string | null;
  semesters: Semester[];
  dates: CalendarDate[];
  categories: Category[];
  today: string;
  /** the Registrar */
  can_edit: boolean;
  staff: boolean;
  /** for the Registrar: a date may be for one campus */
  campuses: string[];
}

export interface DateInput {
  title: string;
  category: Category;
  starts_on: string;
  ends_on: string;
  no_classes: boolean;
  for_students: boolean;
  notes: string;
  campus: string | null;
  mode_of_study: string | null;
}

const API = "educore.api.v1.calendar";
export const getYear = (academic_year?: string | null) => get<CalendarYear>(`${API}.year`, academic_year ? { academic_year } : {});
export const saveYear = (academic_year: string, starts_on: string, ends_on: string, semesters: Omit<Semester, "name">[]) =>
  post<CalendarYear>(`${API}.save_year`, { academic_year, starts_on, ends_on, semesters });
export const saveDate = (academic_year: string, name: string | null, values: DateInput) =>
  post<CalendarYear>(`${API}.save_date`, { academic_year, ...(name ? { name } : {}), ...values });
export const importHolidays = (academic_year: string, country: string, subdivision?: string | null) =>
  post<CalendarYear & { holidays_added: number }>(`${API}.import_holidays`, { academic_year, country, ...(subdivision ? { subdivision } : {}) });
export const holidayCountries = () => get<{ code: string; name: string; subdivisions: string[] }[]>(`${API}.holiday_countries`);
export const MODES = ["Full-time", "Part-time", "Distance", "Blended"];
export const cancelDate = (academic_year: string, name: string) => post<CalendarYear>(`${API}.cancel_date`, { academic_year, name });

const DAY = new Intl.DateTimeFormat("en-GB", { weekday: "short", day: "numeric", month: "short" });
const parse = (iso: string) => {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y ?? 1970, (m ?? 1) - 1, d ?? 1);
};
/** "Mon 1 Feb", or "Mon 25 Jan to Fri 29 Jan" */
export const when = (d: Pick<CalendarDate, "starts_on" | "ends_on">) =>
  d.ends_on ? `${DAY.format(parse(d.starts_on))} to ${DAY.format(parse(d.ends_on))}` : DAY.format(parse(d.starts_on));
const MONTH = new Intl.DateTimeFormat("en-GB", { month: "long", year: "numeric" });
export const monthOf = (iso: string) => MONTH.format(parse(iso));
