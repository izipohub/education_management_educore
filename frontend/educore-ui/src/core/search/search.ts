/** The top bar's search: screens from the person's own menu, matched on their words, best first */
export interface Screen {
  label: string;
  to: string;
  section?: string;
}

const words = (s: string) => s.toLowerCase().split(/[^\p{L}\p{N}]+/u).filter(Boolean);

/**
 * Screens whose name (or section) holds every word typed, as the start of one of its words: "exam tim" finds
 * Examination timetable. A name that starts with the query comes first, then shorter names.
 */
export function matchScreens(screens: Screen[], query: string, limit = 6): Screen[] {
  const typed = words(query);
  if (!typed.length) return [];
  const seen = new Set<string>();
  return screens
    .filter((s) => {
      const have = [...words(s.label), ...words(s.section ?? "")];
      return typed.every((t) => have.some((w) => w.startsWith(t)));
    })
    .filter((s) => (seen.has(s.to) ? false : (seen.add(s.to), true)))
    .sort((a, b) => {
      const q = query.trim().toLowerCase();
      const starts = (s: Screen) => (s.label.toLowerCase().startsWith(q) ? 0 : 1);
      return starts(a) - starts(b) || a.label.length - b.label.length;
    })
    .slice(0, limit);
}

/** a query worth sending to the student search: a student number, or a name of three letters or more */
export const asksForStudent = (query: string) => /\d{3,}/.test(query) || query.trim().length >= 3;
