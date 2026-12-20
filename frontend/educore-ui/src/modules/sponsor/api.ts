import { get, post } from "@/core/api/client";

export interface SponsorPortalStudent {
  sponsorship: string;
  student: string;
  name: string;
  reference: string | null;
  cover: string;
  status: "Waiting for approval" | "Recorded" | "Invoiced" | "Withdrawn";
  amount: number;
  owing: number;
  program: string | null;
  year_of_study: number | null;
  confirmed_on: string | null;
  end_requested_on: string | null;
  end_reason: string | null;
  /** null when the university does not show sponsors results */
  progress: { results: number; passed: number; credits: number; modules: { code: string | null; course: string; grade: string | null; result: string }[] } | null;
}

export interface SponsorPortal {
  sponsor: { number: string; name: string; contact: string | null };
  academic_year: string | null;
  academic_years: string[];
  students: SponsorPortalStudent[];
  invoices: { name: string; posting_date: string; due_date: string; grand_total: number; outstanding_amount: number; status: string }[];
  payments: { name: string; posting_date: string; paid_amount: number; reference_no: string | null }[];
  owing: number;
  sees_results: boolean;
}

const API = "educore.api.v1.sponsor_portal";
export const getSponsorPortal = (academicYear?: string | null) => get<SponsorPortal>(`${API}.overview`, academicYear ? { academic_year: academicYear } : {});
export const confirmSponsorship = (sponsorship: string) => post<SponsorPortal>(`${API}.confirm`, { sponsorship });
export const askToEndSponsorship = (sponsorship: string, reason: string) => post<SponsorPortal>(`${API}.ask_to_end`, { sponsorship, reason });
