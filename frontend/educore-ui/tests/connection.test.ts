import { describe, expect, it } from "vitest";
import { checkSession, connection, isChunkError, markSignedIn } from "@/core/api/connection";

describe("connection", () => {
  it("asks to sign in again only when a signed-in person is refused and Frappe says they are a guest", async () => {
    markSignedIn(false);
    await checkSession(403, async () => "Guest");
    expect(connection.sessionEnded).toBe(false);
    markSignedIn(true);
    await checkSession(500, async () => "Guest");
    expect(connection.sessionEnded).toBe(false);
    await checkSession(403, async () => "someone@example.edu");
    expect(connection.sessionEnded).toBe(false);
    await checkSession(403, async () => "Guest");
    expect(connection.sessionEnded).toBe(true);
    markSignedIn(true);
    expect(connection.sessionEnded).toBe(false);
  });

  it("knows a page's code that failed to load after an update", () => {
    expect(isChunkError(new TypeError("Failed to fetch dynamically imported module: /assets/MarksTab-abc.js"))).toBe(true);
    expect(isChunkError(new Error("Not permitted"))).toBe(false);
  });
});
