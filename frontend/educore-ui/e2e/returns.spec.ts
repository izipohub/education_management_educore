import { expect, test } from "@playwright/test";
import { signIn } from "./support";

test("Finance makes a sponsor's claim and downloads it", async ({ page }) => {
  await signIn(page, "bursar");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Statutory returns" }).click();
  await expect(page.getByRole("heading", { name: "Returns" })).toBeVisible();
  await expect(page.getByLabel("Sponsor")).toBeVisible();
  await expect(page.getByRole("columnheader", { name: "Credits passed" })).toBeVisible();
  await expect(page.getByText(/^1 row$/)).toBeVisible();
  await page.screenshot({ path: "e2e/results/returns.png", fullPage: true });
  const download = page.waitForEvent("download");
  await page.getByRole("link", { name: "Download Excel" }).click();
  expect((await download).suggestedFilename()).toMatch(/^Sponsor claim and progress .*2026\.xlsx$/);

  // the columns: renamed, then back to EduCore's (reruns start the same)
  await page.getByRole("button", { name: "Columns", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Heading for national_id").fill("ID number");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("columnheader", { name: "ID number" })).toBeVisible();
  await page.getByRole("button", { name: "Columns", exact: true }).click();
  await page.getByRole("dialog").getByRole("button", { name: "EduCore's columns" }).click();
  await expect(page.getByRole("columnheader", { name: "ID or passport number" })).toBeVisible();
});

test("Quality Assurance makes the NQA return", async ({ page }) => {
  await signIn(page, "quality-assurance-officer");
  await page.goto("/returns");
  await expect(page.getByLabel("Sponsor")).toHaveCount(0);
  await expect(page.getByRole("columnheader", { name: "NQA reference" })).toBeVisible();
});

test("a lecturer has no returns", async ({ page }) => {
  await signIn(page, "lecturer.comp.whk");
  await expect(page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Statutory returns" })).toHaveCount(0);
});
