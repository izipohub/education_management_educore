import type { WorkItem } from "./api";

/**
 * The home's "Action required" list, grouped by the part of the job each queue belongs to, so a person who holds several
 * positions (a Head of Department who also teaches, a Registrar who also decides appeals) sees one block per hat.
 * The group comes from where the item leads: the same screen is always the same part of the job, whatever the
 * position that sees it, and no server change is needed when a queue is added to a screen that has a group.
 */
export const AREAS: { area: string; paths: string[] }[] = [
  { area: "Teaching", paths: ["/my-modules", "/marks", "/attendance", "/gradebook", "/my-timetable"] },
  { area: "Department", paths: ["/approvals", "/workload", "/teaching", "/academic-staff"] },
  { area: "Admissions", paths: ["/admissions", "/application-fees"] },
  { area: "Registry", paths: ["/registrations", "/transcripts", "/changes-to-studies", "/student-cards", "/students"] },
  { area: "Student enquiries", paths: ["/enquiries"] },
  { area: "Examinations", paths: ["/examinations", "/examination-timetable", "/exam-registers", "/academic-misconduct", "/graduation", "/external-examiners", "/examiner"] },
  { area: "Curriculum and quality", paths: ["/curriculum", "/catalogue", "/accreditation", "/policies", "/returns"] },
  { area: "Timetable and rooms", paths: ["/timetable", "/rooms"] },
  { area: "Finance", paths: ["/student-payments", "/waivers", "/counter", "/fee-corrections", "/bursaries", "/sponsors", "/clearance"] },
  { area: "Staff", paths: ["/staff-leave", "/staff-attendance", "/staff-access", "/post-requests", "/payroll", "/claims"] },
  { area: "Student affairs", paths: ["/discipline", "/residences"] },
  { area: "Campus", paths: ["/bookings", "/maintenance", "/purchase-requests"] },
];

/** anything not listed above: still shown, under one heading */
export const OTHER = "Other";

export function areaOf(path: string): string {
  for (const { area, paths } of AREAS) {
    if (paths.some((p) => path === p || path.startsWith(`${p}/`))) return area;
  }
  return OTHER;
}

export interface WorkGroup {
  area: string;
  items: WorkItem[];
  /** how many things wait in the group */
  total: number;
  /** some of it is late (the server marks queues past their date) */
  urgent: boolean;
}

/**
 * The items in groups, in the order the server sent them (the menu's order), except that a group with something late
 * comes first, and within a group the late queues come first.
 */
export function groupWork(items: WorkItem[]): WorkGroup[] {
  const groups = new Map<string, WorkGroup>();
  for (const item of items) {
    if (!item.count) continue;
    const area = areaOf(item.to.path);
    let g = groups.get(area);
    if (!g) groups.set(area, (g = { area, items: [], total: 0, urgent: false }));
    g.items.push(item);
    g.total += item.count;
    g.urgent ||= Boolean(item.urgent);
  }
  const list = [...groups.values()];
  for (const g of list) g.items = [...g.items.filter((i) => i.urgent), ...g.items.filter((i) => !i.urgent)];
  return [...list.filter((g) => g.urgent), ...list.filter((g) => !g.urgent)];
}

/** "3 items, 1 overdue" for a group's heading */
export function groupNote(g: WorkGroup): string {
  const late = g.items.filter((i) => i.urgent).reduce((n, i) => n + i.count, 0);
  return `${g.total} ${g.total === 1 ? "item" : "items"}${late ? `, ${late} overdue` : ""}`;
}

/** the calendar's next dates within this many days of today show as deadlines beside the work */
export const DEADLINE_DAYS = 14;

/** whole days from today to a date (YYYY-MM-DD), both read as local dates */
export function daysUntil(date: string, today: string): number {
  const at = (d: string) => new Date(`${d.slice(0, 10)}T12:00:00`).getTime();
  return Math.round((at(date) - at(today)) / 86_400_000);
}

/** "Today", "Tomorrow", "In 5 days", or the date itself further out */
export function whenLabel(date: string, today: string): string {
  const n = daysUntil(date, today);
  if (n === 0) return "Today";
  if (n === 1) return "Tomorrow";
  if (n > 1 && n < 7) return `In ${n} days`;
  return new Date(`${date.slice(0, 10)}T12:00:00`).toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" });
}

/** under a queue's name: when it is due, else how long its oldest item has waited; nothing when the server sent neither */
export function waitLabel(item: WorkItem, today: string): string | null {
  if (item.due) {
    const n = daysUntil(item.due, today);
    return n < 0 ? `Overdue since ${whenLabel(item.due, today)}` : `Due ${whenLabel(item.due, today).replace(/^In /, "in ").replace(/^(Today|Tomorrow)$/, (d) => d.toLowerCase())}`;
  }
  if (item.since) {
    const n = -daysUntil(item.since, today);
    if (n <= 0) return "Received today";
    return `Oldest item: ${n} ${n === 1 ? "day" : "days"}`;
  }
  return null;
}
