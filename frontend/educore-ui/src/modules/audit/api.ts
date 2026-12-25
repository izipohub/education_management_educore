import { get } from "@/core/api/client";

/** who reads the access audit: the Internal Auditor (educore.access.audit.AUDIT_ROLES) */
export const AUDIT_ROLES = ["Auditor"];

export type AuditKind = "Roles" | "Scope" | "Approvals" | "View as" | "Student records" | "Marks" | "Connections and sign-in";

export interface AuditEvent {
  at: string;
  kind: AuditKind;
  by: string;
  by_name: string;
  whom: string | null;
  whom_name: string | null;
  what: string;
  detail: string | null;
  /** someone changed their own access */
  own: boolean;
  /** the system's own set-up (the built-in Administrator account) */
  setup: boolean;
}

export const getAccessAudit = (since?: string) =>
  get<{ since: string; rows: AuditEvent[]; kinds: AuditKind[]; own: number; cut: boolean }>("educore.api.v1.access_audit.events", since ? { since } : {});

/** the audit since the date as CSV, its last row the SHA-256 of the rows above (for handing on, checkable later) */
export const accessAuditCsvUrl = (since: string) => `/api/method/educore.api.v1.access_audit.export?since=${encodeURIComponent(since)}`;
