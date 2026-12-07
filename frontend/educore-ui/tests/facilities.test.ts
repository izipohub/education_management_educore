import { describe, expect, it } from "vitest";
import { TIMES, hireHours, when } from "@/modules/facilities/api";
import { hoursText } from "@/modules/facilities/maintenance";

describe("bookings", () => {
  it("reads the times of a booking", () => {
    expect(when("2026-12-08 17:30:00", "2026-12-08 18:30:00")).toBe("08-12-2026 17:30 to 18:30");
    expect(when("2026-12-08 07:00:00", "2026-12-09 18:00:00")).toBe("08-12-2026 07:00 to 09-12-2026 18:00");
  });

  it("offers half hours through the day", () => {
    expect(TIMES[0]).toBe("06:00");
    expect(TIMES).toContain("13:30");
    expect(TIMES.at(-1)).toBe("22:30");
  });

  it("charges outside hire to the half hour", () => {
    expect(hireHours("2026-12-12 14:00:00", "2026-12-12 18:00:00")).toBe(4);
    expect(hireHours("2026-12-12 10:00:00", "2026-12-12 13:15:00")).toBe(3.5);
    expect(hireHours("2026-12-12 10:00:00", "2026-12-12 09:00:00")).toBe(0);
  });
});

describe("maintenance", () => {
  it("reads response times aloud", () => {
    expect(hoursText(4)).toBe("4 hours");
    expect(hoursText(24)).toBe("1 day");
    expect(hoursText(72)).toBe("3 days");
    expect(hoursText(336)).toBe("2 weeks");
  });
});
