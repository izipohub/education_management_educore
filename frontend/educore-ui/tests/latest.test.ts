import { describe, expect, it } from "vitest";
import { useLatest } from "@/core/latest";

const later = <T,>(value: T, ms: number) => new Promise<T>((r) => setTimeout(() => r(value), ms));

describe("useLatest", () => {
  it("drops an older, slower answer", async () => {
    const turn = useLatest();
    const shown: string[] = [];
    const load = async (q: string, ms: number) => {
      const t = turn();
      shown.push(await t.only(later(q, ms)));
    };
    void load("Nam", 30);
    await load("Namu", 5);
    await later(null, 40);
    expect(shown).toEqual(["Namu"]);
  });
});
