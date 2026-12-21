// West of UTC, where a date string read as UTC midnight falls on the day before
process.env.TZ = "America/New_York";

import { afterEach, describe, expect, it, vi } from "vitest";
import { addDaysIso, fromIsoDate, setTimeZone, toIsoDate, today, todayIso } from "@/core/format";

describe("dates", () => {
  afterEach(() => {
    vi.useRealTimers();
    setTimeZone(undefined);
  });

  it("keeps a date on its day, west of UTC", () => {
    expect(toIsoDate(fromIsoDate("2027-02-01"))).toBe("2027-02-01");
    expect(toIsoDate(new Date("2027-02-01"))).toBe("2027-01-31"); // why fromIsoDate exists
  });

  it("takes today from the university's time zone, not the browser's", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2027-03-01T00:30:00+02:00")); // 00:30 on the 1st in Windhoek, still 28 Feb in New York
    setTimeZone("Africa/Windhoek");
    expect(todayIso()).toBe("2027-03-01");
    expect(toIsoDate(today())).toBe("2027-03-01");
    setTimeZone(undefined);
    expect(todayIso()).toBe("2027-02-28");
  });

  it("ignores a time zone the browser does not know", () => {
    setTimeZone("Not/AZone");
    expect(todayIso()).toMatch(/^\d{4}-\d{2}-\d{2}$/);
  });

  it("moves dates by the calendar", () => {
    expect(addDaysIso("2027-03-01", -1)).toBe("2027-02-28");
    expect(addDaysIso("2028-02-28", 1)).toBe("2028-02-29");
  });
});
