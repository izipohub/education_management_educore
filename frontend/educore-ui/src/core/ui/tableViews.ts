/**
 * What a person keeps about a list on this browser (DataTable): the columns they hid, and their saved views. A view is
 * the list's filters and search as they stand in the address (the route's query), under a name, so "My campus,
 * unpaid" is one click away. Kept per list (its noun and path), in localStorage; private browsing keeps them for the
 * visit only.
 */
import type { LocationQuery } from "vue-router";

export interface SavedView {
  name: string;
  query: Record<string, string>;
}

function read<T>(key: string, fallback: T): T {
  try {
    const raw = localStorage.getItem(key);
    return raw ? (JSON.parse(raw) as T) : fallback;
  } catch {
    return fallback;
  }
}
function write(key: string, value: unknown) {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch {
    // private browsing or full: kept for this visit only
  }
}

export const hiddenKey = (noun: string) => `ec-hidden:${noun}`;
export const viewsKey = (noun: string, path: string) => `ec-views:${path}:${noun}`;

export function readHidden(noun: string): string[] {
  const got = read<unknown>(hiddenKey(noun), []);
  return Array.isArray(got) ? got.filter((k): k is string => typeof k === "string") : [];
}
export function writeHidden(noun: string, keys: string[]) {
  write(hiddenKey(noun), keys);
}

/** the query as plain strings (a view keeps one value per filter), without empty ones */
export function plainQuery(query: LocationQuery): Record<string, string> {
  const out: Record<string, string> = {};
  for (const [k, v] of Object.entries(query)) {
    const value = Array.isArray(v) ? v[0] : v;
    if (typeof value === "string" && value !== "") out[k] = value;
  }
  return out;
}

export function readViews(noun: string, path: string): SavedView[] {
  const got = read<unknown>(viewsKey(noun, path), []);
  return Array.isArray(got) ? got.filter((v): v is SavedView => Boolean(v && typeof v.name === "string" && v.query && typeof v.query === "object")) : [];
}

/** a view saved under its name; the same name replaces the older one */
export function saveView(noun: string, path: string, name: string, query: LocationQuery): SavedView[] {
  const clean = name.trim().slice(0, 60);
  if (!clean) return readViews(noun, path);
  const views = [...readViews(noun, path).filter((v) => v.name.toLowerCase() !== clean.toLowerCase()), { name: clean, query: plainQuery(query) }];
  views.sort((a, b) => a.name.localeCompare(b.name));
  write(viewsKey(noun, path), views);
  return views;
}

export function removeView(noun: string, path: string, name: string): SavedView[] {
  const views = readViews(noun, path).filter((v) => v.name !== name);
  write(viewsKey(noun, path), views);
  return views;
}

/** is the list showing this view now */
export function isCurrent(view: SavedView, query: LocationQuery): boolean {
  const now = plainQuery(query);
  const a = Object.keys(view.query);
  return a.length === Object.keys(now).length && a.every((k) => now[k] === view.query[k]);
}

/** The selected rows as CSV, with the columns shown: a cell a spreadsheet would run as a formula starts with an
 * apostrophe, as on the server's exports (educore.api.v1.export.safe_text) */
export function toCsv<T extends Record<string, unknown>>(rows: T[], columns: { key: string; label: string }[]): string {
  const cell = (v: unknown) => {
    let s = v === null || v === undefined ? "" : typeof v === "object" ? JSON.stringify(v) : String(v);
    if (/^[=+\-@\t\r]/.test(s)) s = `'${s}`;
    return /[",\n\r]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  const lines = [columns.map((c) => cell(c.label)).join(","), ...rows.map((r) => columns.map((c) => cell(r[c.key])).join(","))];
  return `\uFEFF${lines.join("\r\n")}\r\n`;
}
