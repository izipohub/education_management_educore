import { expect, test } from "@playwright/test";
import { signIn } from "./support";

test.describe("away from campus", () => {
  // Lüderitz, 300 km from the Keetmanshoop campus
  test.use({ geolocation: { latitude: -26.6481, longitude: 15.1594 }, permissions: ["geolocation"] });

  test("a campus officer checks in or out with a reason", async ({ page }) => {
    await signIn(page, "cashier.kmp");
    await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Attendance check-in", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Check in" })).toBeVisible();
    const button = page.getByRole("button", { name: /^Check (in|out)$/ });
    const kind = (await button.textContent())?.trim() === "Check in" ? "in" : "out";
    await button.click();
    const dialog = page.getByRole("dialog", { name: `Check ${kind} away from campus` });
    await expect(dialog).toContainText("from Keetmanshoop Campus");
    await dialog.getByLabel("Where you are and why").fill("Collecting cash-up bags at the Lüderitz office");
    await dialog.getByRole("button", { name: `Check ${kind}` }).click();
    await expect(page.getByText(new RegExp(`Checked ${kind} at`)).first()).toBeVisible();
    await expect(page.getByText("away: Collecting cash-up bags").first()).toBeVisible();
    await page.screenshot({ path: "e2e/results/check-in.png", fullPage: true });
  });
});

test("lecturers do not check in", async ({ page }) => {
  await signIn(page, "lecturer.comp.whk");
  await expect(page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Attendance check-in" })).toHaveCount(0);
});

test("the line manager decides a flagged day", async ({ page }) => {
  await signIn(page, "campus-director.whk");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Staff attendance", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Staff attendance" })).toBeVisible();
  await page.getByRole("tab", { name: /To review/ }).click();
  const late = page.getByRole("row").filter({ hasText: "The taxi broke down" });
  await expect(late).toContainText("Ester Nekongo");
  await expect(late.getByRole("button", { name: "Unpaid leave" })).toHaveCount(0); // only an absence
  const absent = page.getByRole("row").filter({ hasText: "Absent" }).first();
  await absent.getByRole("button", { name: "Unpaid leave" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toContainText("deducted from the month's pay");
  await expect(dialog.getByRole("button", { name: "Unpaid leave" })).toBeDisabled(); // says why first
  await page.screenshot({ path: "e2e/results/staff-attendance.png", fullPage: true });
  await dialog.getByRole("button", { name: "Cancel" }).click();
  await page.getByRole("tab", { name: "Month" }).click();
  await expect(page.getByRole("row").filter({ hasText: "Ester Nekongo" })).toBeVisible();
});

test("HR sets the working day and campus points", async ({ page }) => {
  await signIn(page, "hr-manager");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Staff attendance", exact: true }).click();
  await page.getByRole("tab", { name: "Working day" }).click();
  await expect(page.getByLabel("Grace")).toHaveValue("15 minutes");
  await expect(page.getByLabel("Windhoek Campus latitude")).toHaveValue(/-22\.56/);
});
