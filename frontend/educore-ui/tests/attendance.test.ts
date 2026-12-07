import { describe, expect, it } from "vitest";
import { type Day, describeDay, shiftMonth } from "@/modules/hr/attendance";

const day = (d: Partial<Day>): Day => ({
  date: "2026-12-01",
  holiday: null,
  leave: null,
  half_day: false,
  judged: true,
  first_in: null,
  last_out: null,
  in_now: false,
  away: [],
  flags: [],
  explanation: null,
  outcome: null,
  decision_note: null,
  ...d,
});

describe("staff check-in", () => {
  it("reads a day as its times, leave or holiday", () => {
    expect(describeDay(day({ first_in: "07:55", last_out: "17:02" }))).toBe("07:55 to 17:02");
    expect(describeDay(day({ first_in: "07:55", in_now: true }))).toBe("07:55 to now");
    expect(describeDay(day({ first_in: "07:55" }))).toBe("07:55 to no check-out");
    expect(describeDay(day({}))).toBe("No check-in");
    expect(describeDay(day({ leave: "Annual Leave" }))).toBe("Annual Leave");
    expect(describeDay(day({ holiday: "Saturday", judged: false }))).toBe("Saturday");
    expect(describeDay(day({ judged: false }))).toBe("");
  });

  it("moves between months, across years", () => {
    expect(shiftMonth("2026-12-01", 1)).toBe("2027-01-01");
    expect(shiftMonth("2026-01-01", -1)).toBe("2025-12-01");
  });
});
