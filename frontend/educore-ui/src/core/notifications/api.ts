import { get, post } from "@/core/api/client";

/** The signed-in person's inbox (educore.api.v1.notifications) */
const API = "educore.api.v1.notifications";

export interface Notice {
  name: string;
  subject: string;
  message: string | null;
  link: string | null;
  read: boolean;
  creation: string;
  kind: "Message" | "Waiting";
}
export interface Inbox {
  rows: Notice[];
  unread: number;
  /** unread notices that wait on the person (an approval, a decision) */
  waiting: number;
}
/** the inbox's views: everything, what is not yet read, what waits on the person */
export type InboxView = "all" | "unread" | "waiting";

export const getInbox = (params: { start?: number; view?: InboxView; limit?: number } = {}) => get<Inbox>(`${API}.inbox`, params);
export const getUnread = () => get<{ unread: number }>(`${API}.unread`);
export const markRead = (name?: string) => post<Inbox>(`${API}.mark_read`, name ? { name } : {});

/** "just now", "5 min ago", "3 h ago", "yesterday", else the date */
export function ago(value: string, now: Date = new Date()): string {
  const then = new Date(value.replace(" ", "T"));
  const minutes = Math.round((now.getTime() - then.getTime()) / 60000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours} h ago`;
  if (hours < 48) return "yesterday";
  const [date] = value.split(" ");
  const [y, m, d] = (date ?? "").split("-");
  return `${d}-${m}-${y}`;
}
