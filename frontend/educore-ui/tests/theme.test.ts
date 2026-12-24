import { beforeEach, describe, expect, it } from "vitest";
import { isDark, setTheme, theme } from "@/core/theme";

describe("theme", () => {
  beforeEach(() => {
    localStorage.clear();
    document.documentElement.classList.remove("app-dark");
  });

  it("dark adds the class and is remembered", () => {
    setTheme("dark");
    expect(document.documentElement.classList.contains("app-dark")).toBe(true);
    expect(localStorage.getItem("ec-theme")).toBe("dark");
  });

  it("system follows the device and forgets the choice", () => {
    setTheme("dark");
    setTheme("system");
    expect(theme.value).toBe("system");
    expect(localStorage.getItem("ec-theme")).toBeNull();
    expect(document.documentElement.classList.contains("app-dark")).toBe(isDark("system"));
  });
});
