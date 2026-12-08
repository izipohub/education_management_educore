import { http, toApiError } from "@/core/api/client";

/**
 * Excel export of what a page shows: every table on it (already filtered, and within the person's scope as the
 * server sent it), a sheet each, named after the panel it sits in. The server writes amounts, dates and
 * percentages as numbers (educore.api.v1.export).
 */
export interface Sheet {
  name: string;
  columns: string[];
  rows: string[][];
}

const text = (el: Element) => ((el as HTMLElement).innerText ?? el.textContent ?? "").trim();

/** what a cell shows: its export value if it gives one, the value of a field in it, or its lines joined */
export function cellText(td: Element): string {
  const given = td.getAttribute("data-export");
  if (given !== null) return given;
  const shown = text(td);
  if (!shown) {
    const field = td.querySelector<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>("input:not([type=hidden]):not([type=radio]):not([type=checkbox]), select, textarea");
    if (field) return field.value.trim();
    const check = td.querySelector<HTMLInputElement>("input[type=checkbox]");
    if (check) return check.checked ? "Yes" : "No";
  }
  return shown
    .split(/\n+/)
    .map((l) => l.trim())
    .filter(Boolean)
    .join(" · ");
}

/** the name of the panel or section a table sits in */
function sheetName(table: HTMLTableElement, root: HTMLElement, fallback: string): string {
  let el: HTMLElement | null = table.parentElement;
  while (el && el !== root) {
    const heading = el.querySelector(":scope > header h2, :scope > header h3, :scope > h2, :scope > h3");
    if (heading && text(heading)) return text(heading);
    const label = el.getAttribute("aria-label");
    if (label && el.tagName === "SECTION") return label.charAt(0).toUpperCase() + label.slice(1);
    el = el.parentElement;
  }
  return fallback;
}

/** a table Export to Excel takes: not marked data-no-export, and not hidden unless it stands in for cards (a list
 * shown as a grid) */
export function exportable(table: HTMLTableElement): boolean {
  if (table.closest("[data-no-export]")) return false;
  return !table.closest("[hidden]") || Boolean(table.closest("[data-export-hidden]"));
}

/** whether the page has anything to export (cheap: no cells are read) */
export function hasTables(root: HTMLElement): boolean {
  return Array.from(root.querySelectorAll<HTMLTableElement>("table")).some(exportable);
}

export function collectTables(root: HTMLElement, title: string): Sheet[] {
  const sheets: Sheet[] = [];
  for (const table of Array.from(root.querySelectorAll<HTMLTableElement>("table"))) {
    if (!exportable(table)) continue;
    const head = table.tHead?.rows[table.tHead.rows.length - 1];
    const headers = head ? Array.from(head.cells).map(text) : [];
    // a column with no heading holds the row's buttons
    const keep = headers.map((h, i) => (h ? i : -1)).filter((i) => i >= 0);
    if (!keep.length) continue;
    const rows: string[][] = [];
    for (const body of Array.from(table.tBodies)) {
      for (const tr of Array.from(body.rows)) {
        if (tr.cells.length < keep.length) continue; // a note across the table
        rows.push(keep.map((i) => (tr.cells[i] ? cellText(tr.cells[i]!) : "")));
      }
    }
    sheets.push({ name: sheetName(table, root, title), columns: keep.map((i) => headers[i]!), rows });
  }
  return sheets;
}

export async function downloadXlsx(title: string, sheets: Sheet[]) {
  const form = new FormData();
  form.append("title", title);
  form.append("sheets", JSON.stringify(sheets));
  try {
    const response = await http.post<Blob>("/api/method/educore.api.v1.export.xlsx", form, { responseType: "blob" });
    const disposition = String(response.headers["content-disposition"] ?? "");
    const name = /filename="?([^";]+)"?/.exec(disposition)?.[1] ?? `${title}.xlsx`;
    const url = URL.createObjectURL(response.data);
    const a = document.createElement("a");
    a.href = url;
    a.download = decodeURIComponent(name);
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 10_000);
  } catch (error) {
    // the error body came back as a blob: read it for the message
    const data = (error as { response?: { data?: unknown } }).response?.data;
    if (data instanceof Blob) {
      try {
        (error as { response: { data: unknown } }).response.data = JSON.parse(await data.text());
      } catch {
        // not JSON: the generic message
      }
    }
    throw toApiError(error);
  }
}
