import { post } from "@/core/api/client";

/** Paying online through DPO (educore.api.v1.online_payments): card details are given on DPO's page, never here */
const API = "educore.api.v1.online_payments";

export interface Started {
  name: string;
  url: string;
}
export type PaymentStatus = "Started" | "Paid" | "Not paid" | "Cancelled" | "Expired" | "Test";
export interface PaymentResult {
  name: string;
  purpose: "Student fees" | "Application fee";
  amount: number;
  status: PaymentStatus;
  back: string;
}

export const payFees = (amount: number) => post<Started>(`${API}.pay_fees`, { amount });
export const payApplicationFee = (applicant: string) => post<Started>(`${API}.pay_application_fee`, { applicant });
export const paymentResult = (ref: string) => post<PaymentResult>(`${API}.result`, { ref });

/** what the person is told, by status */
export const RESULT: Record<PaymentStatus, { title: string; text: string; severity: "success" | "info" | "warn" | "error" }> = {
  Paid: { title: "Payment received", text: "Thank you. It is on your account now.", severity: "success" },
  Started: {
    title: "Waiting for DPO",
    text: "DPO has not confirmed the payment yet. It appears on your account as soon as it does; you need not pay again.",
    severity: "info",
  },
  "Not paid": { title: "Not paid", text: "The payment was declined. Nothing was taken; you can try again or pay by EFT.", severity: "error" },
  Cancelled: { title: "Cancelled", text: "You cancelled the payment. Nothing was taken.", severity: "warn" },
  Expired: { title: "Time ran out", text: "The payment page closed before payment. Nothing was taken; you can start again.", severity: "warn" },
  Test: {
    title: "Test payment",
    text: "Online payments are in test mode, so no money moved and nothing was added to your account.",
    severity: "warn",
  },
};
