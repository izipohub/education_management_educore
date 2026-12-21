/** educore.api.v1.session.me */
export interface Me {
  user: string;
  full_name: string;
  first_name: string;
  user_image: string | null;
  /** Role Profiles: Registrar, Lecturer, … */
  positions: string[];
  roles: string[];
  /** Campuses the user is limited to; empty means the whole university */
  campuses: string[];
  /** Faculties / departments the user is limited to; empty means all */
  units: string[];
  /** The user's Student record, if they are a student */
  student: string | null;
  /** The approvals this user may give (the approval matrix, educore.access.approvals) */
  approvals: string[];
  /** Has a staff record (HRMS Employee): leave, payslips and details on My HR */
  staff_record?: boolean;
  /** Decides the leave of staff who report to them */
  manages_staff?: boolean;
  /** Checks in and out (administrative staff; educore.staff.attendance) */
  checks_in?: boolean;
  /** The AI assistant (educore.assistant): questions for applicants and students, drafts for staff */
  assistant?: "ask" | "draft" | null;
  /** View as (educore.access.view_as): ICT seeing this person's EduCore, read-only */
  viewing_by?: { user: string; full_name: string } | null;
  /** The university's time zone (IANA name): "today" and deadlines follow it, not the browser's */
  time_zone?: string;
  /** The university's currency: amounts in the app are shown with its symbol */
  currency?: { code: string; symbol: string };
  /** The qualifications framework: its short name (NQF, NCQF) and highest level */
  framework?: { name: string; top: number };
  csrf_token: string;
}

/** educore_theme.branding.public_branding */
export interface Branding {
  institution_name: string;
  login_subtitle: string;
  logo: string;
  logo_on_dark: string;
  mark: string;
  favicon: string;
  primary_color: string;
  accent_color: string;
  background_color: string;
  text_on_accent: string;
  login_heading: string;
  login_heading_accent: string;
  login_text: string;
  facts: [string, string][];
  login_background: string;
}
