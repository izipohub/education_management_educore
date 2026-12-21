import { describe, expect, it } from "vitest";
import type { Entry } from "@/modules/examinations/api";
import { applyPlan, parsePasted, planImport, templateRows } from "@/modules/examinations/marksImport";

const entry = (student: string, over: Partial<Entry> = {}): Entry =>
  ({ student, student_name: `Name ${student}`, ca_mark: null, exam_mark: null, absent: 0, admission: "Admitted", withdrawn: false, ...over }) as Entry;

describe("marks import", () => {
  const entries = () => [entry("S1"), entry("S2", { ca_mark: 40 }), entry("S3", { admission: "Not admitted" }), entry("S4", { withdrawn: true })];
  const both = { ca: true, exam: true };

  it("matches by student number, whatever the column order and case", () => {
    const plan = planImport([["Name", "Examination", "student number", "CA"], ["x", "71.5", "s1", "62"], ["y", "", "S2", "40"]], entries(), both);
    expect(plan.changes).toEqual([{ student: "S1", student_name: "Name S1", ca: 62, exam: 71.5, absent: 0 }]);
    expect(plan.unmatched).toEqual([]);
  });

  it("lists what it cannot take", () => {
    const plan = planImport(
      [["Student number", "CA", "Examination"], ["S9", "50", "50"], ["S1", "120", "abc"], ["S3", "", "55"], ["S4", "60", ""]],
      entries(),
      both,
    );
    expect(plan.changes).toEqual([]);
    expect(plan.unmatched).toEqual(["S9"]);
    expect(plan.invalid).toHaveLength(2);
    expect(plan.locked).toEqual(["S3: examination", "S4: CA"]);
  });

  it("takes ABS as absent, and leaves the CA alone once it is closed", () => {
    const plan = planImport([["Student number", "CA", "Examination"], ["S1", "70", "ABS"]], entries(), { ca: false, exam: true });
    expect(plan.changes).toEqual([{ student: "S1", student_name: "Name S1", absent: 1 }]);
    expect(plan.locked).toEqual(["S1: CA"]);
  });

  it("reads pasted cells with no header into the column chosen", () => {
    const rows = parsePasted("S1\t66\nS2\t48\n\n");
    expect(planImport(rows, entries(), both, "exam").changes.map((c) => c.exam)).toEqual([66, 48]);
    expect(planImport(rows, entries(), both, "ca").changes.map((c) => c.ca)).toEqual([66, 48]);
  });

  it("fills the sheet without saving, and the template lists the class", () => {
    const list = entries();
    const n = applyPlan(list, planImport([["Student number", "Examination"], ["S1", "59"], ["S2", "ABS"]], list, both));
    expect(n).toBe(2);
    expect(list[0]!.exam_mark).toBe(59);
    expect(list[1]!.absent).toBe(1);
    const t = templateRows(list, true);
    expect(t.columns).toEqual(["Student number", "Name", "CA", "Examination"]);
    expect(t.rows.map((r) => r[0])).toEqual(["S1", "S2", "S3"]);
    expect(t.rows[1]![3]).toBe("ABS");
  });
});
