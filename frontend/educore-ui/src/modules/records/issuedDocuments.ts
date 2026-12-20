import { get, post } from "@/core/api/client";

/** A document the university issued, from its register (educore.academics.issued_documents) */
export interface IssuedDocument {
  name: string;
  document_type: "Proof of registration" | "Academic record" | "Interim academic record" | "Award certificate";
  reference: string | null;
  summary: string;
  status: "Valid" | "Replaced" | "Revoked";
  issued_by: string;
  issued_on: string;
  replaced_by: string | null;
  revoked_reason: string | null;
  revoked_on: string | null;
}

export interface IssuedDocuments {
  documents: IssuedDocument[];
  can_revoke: boolean;
}

const API = "educore.api.v1.documents";
export const listIssued = (student: string) => get<IssuedDocuments>(`${API}.issued`, { student });
export const revokeDocument = (name: string, reason: string) => post<IssuedDocuments>(`${API}.revoke_document`, { name, reason });
