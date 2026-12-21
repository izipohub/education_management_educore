import { get, post } from "@/core/api/client";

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
