import { describe, expect, it } from "vitest";
import { changeText, figure } from "@/modules/management/api";

describe("management figures", () => {
  it("shows each kind of figure, and a dash for none", () => {
    expect(figure(1250)).toBe("1,250");
    expect(figure(35500, "money")).toBe("N$ 35,500.00");
    expect(figure(87.5, "percent")).toBe("87.5%");
    expect(figure(69.84, "number")).toBe("69.8");
    expect(figure(null, "money")).toBe("—");
  });

  it("reads a change as a percentage, or points for a rate", () => {
    expect(changeText({ change: 100, kind: "count" })).toBe("+100%");
    expect(changeText({ change: -12.5, kind: "money" })).toBe("−12.5%");
    expect(changeText({ change: -100, kind: "percent" })).toBe("−100 points");
    expect(changeText({ change: 0, kind: "count" })).toBe("0%");
    expect(changeText({ change: null, kind: "count" })).toBe("—");
  });
});
