import { get, http, post, toApiError } from "@/core/api/client";

export interface MoodleSettings {
  moodle_enabled: 0 | 1;
  moodle_url: string | null;
  sign_in: string;
  campus_categories: 0 | 1;
  student_role_id: number;
  teacher_role_id: number;
  /** leavers' Moodle accounts suspended once a day */
  suspend_leavers: 0 | 1;
  has_token: boolean;
  last_sync_on: string | null;
  last_sync_result: string | null;
}

export interface Integrations {
  moodle: MoodleSettings;
  classes: { total: number; in_moodle: number; failed: { name: string; error: string }[] };
  sign_in_options: string[];
  /** with single sign-on: what ICT gives Moodle (the setup script's --sso flags; docs/integrations/moodle.md) */
  sso: {
    base_url: string;
    client_id: string;
    client_secret: string;
    redirect_uri: string;
    authorization_endpoint: string;
    token_endpoint: string;
    userinfo_endpoint: string;
    scopes: string;
  } | null;
}

/** ICT (educore.api.v1.integrations.ICT_ROLES) */
export const ICT_ROLES = ["System Manager"];

const API = "educore.api.v1.integrations";
export const getIntegrations = () => get<Integrations>(`${API}.settings`);
export const saveIntegrations = (data: Partial<MoodleSettings> & { moodle_token?: string }) => post<Integrations>(`${API}.save`, { data });
export const testMoodle = (url?: string, token?: string) =>
  post<{ ok: boolean; site?: string; release?: string; user?: string; error?: string; missing?: string[] }>(`${API}.test`, { url, token });
export const syncMoodleNow = () => post<{ queued: boolean }>(`${API}.sync_now`, {});

/** paying online through DPO (educore.finance.online_payments) */
export interface PaymentSettings {
  enabled: 0 | 1;
  test_mode: 0 | 1;
  service_type: string | null;
  currency: string | null;
  time_limit_hours: number | null;
  bank_account: string | null;
  has_token: boolean;
  bank_accounts: string[];
}
export const getPayments = () => get<PaymentSettings>(`${API}.payments`);
export const savePayments = (data: Partial<PaymentSettings> & { company_token?: string }) => post<PaymentSettings>(`${API}.save_payments`, { data });
export const testPayments = (company_token?: string, test_mode?: boolean) =>
  post<{ ok: boolean; code?: string; answer?: string; error?: string }>(`${API}.test_payments`, {
    company_token,
    ...(test_mode === undefined ? {} : { test_mode: test_mode ? 1 : 0 }),
  });

/** formal notices also by text through Twilio (educore.sms) */
export interface TextSettings {
  enabled: 0 | 1;
  account_sid: string | null;
  sender: string | null;
  country_code: string | null;
  has_token: boolean;
}
export const getTexts = () => get<TextSettings>(`${API}.texts`);
export const saveTexts = (data: Partial<TextSettings> & { auth_token?: string }) => post<TextSettings>(`${API}.save_texts`, { data });
export const testText = (number: string) => post<{ sid: string | null; to: string }>(`${API}.test_text`, { number });

/** the AI assistant through Ollama (educore.assistant) */
export interface AssistantSettings {
  enabled: 0 | 1;
  base_url: string | null;
  model: string | null;
  timeout_seconds: number | null;
  for_students: 0 | 1;
  for_staff: 0 | 1;
  /** the asker's own record goes into the question (personal data sent to the AI service) */
  include_own_record?: 0 | 1;
  /** who runs the AI service, for the data protection register */
  processor_name?: string | null;
  has_key: boolean;
}
export const getAssistant = () => get<AssistantSettings>(`${API}.assistant_settings`);
export const saveAssistant = (data: Partial<AssistantSettings> & { api_key?: string; clear_key?: 1 }) => post<AssistantSettings>(`${API}.save_assistant`, { data });
export const testAssistant = () => post<{ ok: boolean; answer?: string; error?: string }>(`${API}.test_assistant`, {});

/** systems connected by signed events: KodeBook, a learning platform, a finance system (educore.learning.events) */
export interface ConnectedSystem {
  name: string;
  endpoint_name: string;
  enabled: 0 | 1;
  kind: string;
  url: string | null;
  /** one event per line; empty sends every event */
  events: string | null;
  /** marks it sends wait in the lecturer's gradebook */
  receives: 0 | 1;
  has_secret: boolean;
  has_access: boolean;
  last_sent_on: string | null;
  last_error: string | null;
  waiting: number;
  failed: number;
  /** KodeBook: its address, and whether its API key and webhook secret are saved (never read back) */
  kodebook_url?: string | null;
  has_kodebook_key?: boolean;
  has_webhook_secret?: boolean;
  /** where KodeBook's results.released webhook is pointed */
  webhook_url?: string | null;
}
export interface Systems {
  systems: ConnectedSystem[];
  events: { event: string; label: string }[];
  receive_method: string;
}
/** shown once, when made */
export interface Shown {
  secret?: string | null;
  api_key?: string;
  api_secret?: string;
}
export interface Delivery {
  name: string;
  endpoint: string;
  event: string;
  event_id: string;
  status: "Pending" | "Sent" | "Failed";
  attempts: number;
  occurred_at: string;
  sent_on: string | null;
  next_try_on: string | null;
  response_code: number | null;
  last_error: string | null;
}
export const getSystems = () => get<Systems>(`${API}.systems`);
export const saveSystem = (data: Partial<ConnectedSystem> & { kodebook_key?: string; webhook_secret?: string }) => post<ConnectedSystem & Shown>(`${API}.save_system`, { data });
export const newSecret = (name: string) => post<ConnectedSystem & Shown>(`${API}.new_secret`, { name });
export const issueAccess = (name: string) => post<ConnectedSystem & Shown>(`${API}.issue_access`, { name });
export const testSystem = (name: string) => post<{ ok: boolean; response_code: number | null; error: string | null }>(`${API}.test_system`, { name });
export const getDeliveries = (name?: string, status?: string) => get<Delivery[]>(`${API}.deliveries`, { name, status });
export const sendAgain = (name: string) => post<{ ok: boolean; status: string; last_error: string | null }>(`${API}.send_again`, { name });
export const fetchKodebook = (name: string) => post<{ new: number; changed: number; skipped: number }>(`${API}.fetch_kodebook`, { name });

/** signing in with the university's own accounts (educore.access.sign_in) */
export interface SignInProvider {
  provider: "microsoft" | "google" | "keycloak";
  label: string;
  enabled: boolean;
  client_id: string | null;
  has_secret: boolean;
  /** Microsoft: the directory (tenant) ID or domain; empty allows any Microsoft work or school account */
  tenant: string | null;
  /** Keycloak: the realm's address */
  base_url: string | null;
  /** registered with the provider as the redirect address */
  redirect_uri: string;
}
export interface SignInSettings {
  providers: SignInProvider[];
  domains: string;
  password_sign_in_off: 0 | 1;
}
const SIGN_IN = "educore.api.v1.sign_in";
export const getSignIn = () => get<SignInSettings>(`${SIGN_IN}.settings`);
export const saveSignInProvider = (provider: string, data: { enabled: 0 | 1; client_id?: string; client_secret?: string; tenant?: string; base_url?: string }) =>
  post<SignInProvider>(`${SIGN_IN}.save_provider`, { provider, data });
export const saveSignInRules = (domains: string, password_sign_in_off: 0 | 1) => post<SignInSettings>(`${SIGN_IN}.save_rules`, { domains, password_sign_in_off });

/** OneRoster 1.1 CSV out and results in (educore.learning.oneroster) */
export const getOneRoster = () => get<{ years: string[]; systems: string[] }>(`${API}.oneroster`);
export const oneRosterExportUrl = (year: string) => `/api/method/${API}.oneroster_export?academic_year=${encodeURIComponent(year)}`;
export async function importOneRoster(system: string, file: File) {
  const form = new FormData();
  form.append("file", file, file.name);
  form.append("system", system);
  try {
    const response = await http.post<{ message: { new: number; changed: number; skipped: number } }>(`/api/method/${API}.oneroster_import`, form);
    return response.data.message;
  } catch (error) {
    throw toApiError(error);
  }
}
