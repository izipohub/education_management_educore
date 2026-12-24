import { beforeEach, describe, expect, it } from "vitest";
import { isCurrent, plainQuery, readHidden, readViews, removeView, saveView, toCsv, writeHidden } from "@/core/ui/tableViews";

describe("table views", () => {
  beforeEach(() => localStorage.clear());

  it("keeps hidden columns per list", () => {
    writeHidden("students", ["campus"]);
    expect(readHidden("students")).toEqual(["campus"]);
    expect(readHidden("applications")).toEqual([]);
  });

  it("saves a view of the filters, replacing one of the same name", () => {
    saveView("students", "/students", "Unpaid", { status: "Unpaid", q: "" });
    const views = saveView("students", "/students", "unpaid", { status: "Unpaid", campus: "Main" });
    expect(views).toEqual([{ name: "unpaid", query: { status: "Unpaid", campus: "Main" } }]);
    expect(readViews("students", "/other")).toEqual([]);
    expect(isCurrent(views[0], { campus: "Main", status: "Unpaid" })).toBe(true);
    expect(isCurrent(views[0], { status: "Unpaid" })).toBe(false);
    expect(removeView("students", "/students", "unpaid")).toEqual([]);
  });

  it("takes the first value of a repeated filter and drops empty ones", () => {
    expect(plainQuery({ a: ["1", "2"], b: "", c: null })).toEqual({ a: "1" });
  });

  it("writes CSV a spreadsheet will not run as formulas", () => {
    const csv = toCsv([{ name: '=HYPERLINK("x")', n: 5 }], [
      { key: "name", label: "Name" },
      { key: "n", label: "Number" },
    ]);
    expect(csv).toBe('\uFEFFName,Number\r\n"\'=HYPERLINK(""x"")",5\r\n');
  });
});
