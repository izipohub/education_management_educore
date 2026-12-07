import { describe, expect, it } from "vitest";
import { quotesFor, totalOf } from "@/modules/procurement/api";

const limits = { one_quote: 5000, three_quotes: 100000, bursar_over: 50000 };

describe("purchase requests", () => {
  it("adds up the lines", () => {
    expect(totalOf([{ description: "Paper", qty: 20, rate: 95 }, { description: "Toner", qty: 2, rate: 1100 }])).toBe(4100);
    expect(totalOf([{ description: "Nothing yet", qty: 1, rate: 0 }])).toBe(0);
  });

  it("needs quotations by value", () => {
    expect(quotesFor(5000, limits)).toBe("One quotation");
    expect(quotesFor(5000.01, limits)).toBe("Three quotations");
    expect(quotesFor(100000, limits)).toBe("Three quotations");
    expect(quotesFor(100001, limits)).toBe("Bid committee");
  });
});
