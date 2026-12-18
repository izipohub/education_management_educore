import { describe, expect, it } from "vitest";
import { UNSAVED_MESSAGE, mayLeave } from "@/core/guards/unsaved";

describe("leaving a page with unsaved work", () => {
  it("lets the page go when nothing is unsaved, without asking", () => {
    let asked = false;
    expect(mayLeave(false, () => ((asked = true), false))).toBe(true);
    expect(asked).toBe(false);
  });
  it("asks when work is unsaved, and stays when the answer is no", () => {
    let question = "";
    expect(mayLeave(true, (m) => ((question = m), false))).toBe(false);
    expect(question).toBe(UNSAVED_MESSAGE);
    expect(mayLeave(true, () => true)).toBe(true);
  });
});
