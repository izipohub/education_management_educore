import { describe, expect, it } from "vitest";
import { ago } from "@/core/notifications/api";

describe("ago", () => {
  const now = new Date("2026-12-07T15:00:00");
  it("says how long ago, then the date", () => {
    expect(ago("2026-12-07 14:59:40", now)).toBe("just now");
    expect(ago("2026-12-07 14:45:00", now)).toBe("15 min ago");
    expect(ago("2026-12-07 12:00:00", now)).toBe("3 h ago");
    expect(ago("2026-12-06 12:00:00", now)).toBe("yesterday");
    expect(ago("2026-12-01 09:00:00.123", now)).toBe("01-12-2026");
  });
});
