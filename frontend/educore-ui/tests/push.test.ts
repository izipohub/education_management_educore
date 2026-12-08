import { describe, expect, it } from "vitest";
import { deviceName, keyBytes } from "@/core/push/api";

describe("push notices", () => {
  it("turns the base64url server key into the bytes the browser wants", () => {
    // "-_" in base64url is "+/" in base64: bytes 0xfb 0xff
    expect(Array.from(keyBytes("-_8"))).toEqual([0xfb, 0xff]);
    expect(keyBytes("BHp4m_xe56HlF_2rDPrr57793COwdGINOb4ScYiEXxE6U3zvLL3h-GPFcFn6qXptRdXS7rBGmmYUsuOj6CvE9a8")).toHaveLength(65);
  });

  it("names a device as a person would", () => {
    expect(deviceName("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36")).toBe("Chrome on Windows");
    expect(deviceName("Mozilla/5.0 (Windows NT 10.0) AppleWebKit/537.36 Chrome/131.0 Safari/537.36 Edg/131.0")).toBe("Edge on Windows");
    expect(deviceName("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Version/18.0 Mobile Safari/604.1")).toBe("Safari on iPhone");
    expect(deviceName("Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/131.0 Mobile Safari/537.36")).toBe("Chrome on Android");
    expect(deviceName("Mozilla/5.0 (X11; Linux x86_64; rv:133.0) Gecko/20100101 Firefox/133.0")).toBe("Firefox on Linux");
  });
});
