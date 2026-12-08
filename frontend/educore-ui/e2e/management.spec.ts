import { expect, test } from "@playwright/test";
import { readFileSync } from "node:fs";
import { signIn } from "./support";

test("the Vice-Chancellor sees every campus side by side, against last year", async ({ page }) => {
  await signIn(page, "vice-chancellor");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Management", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Management", exact: true })).toBeVisible();
  for (const name of ["Enrolment and admissions", "Results", "Fees", "Staff"]) await expect(page.getByRole("tab", { name })).toBeVisible();

  const figures = page.locator("table.figures");
  await expect(figures.getByRole("columnheader", { name: "Windhoek" })).toBeVisible();
  await expect(figures.getByRole("columnheader", { name: "Total" })).toBeVisible();
  // the 2027 intake's applications against the 2026 intake's by the same date
  await expect(figures.getByRole("row").filter({ hasText: /^Applications/ }).first()).toContainText("+");
  await page.screenshot({ path: "e2e/results/management-enrolment.png", fullPage: true });

  await page.getByRole("tab", { name: "Fees" }).click();
  await expect(figures.getByRole("row").filter({ hasText: "Overdue more than 90 days" })).toContainText("N$");
  await page.screenshot({ path: "e2e/results/management-fees.png", fullPage: true });

  await page.getByRole("tab", { name: "Staff" }).click();
  await expect(figures.getByRole("columnheader", { name: "Central offices" })).toBeVisible();
  await expect(figures.getByRole("row").filter({ hasText: "Staff cost" })).toBeVisible();

  // the page as Excel: the figures and the table by position, a sheet each
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Export to Excel" }).click();
  const file = await download;
  expect(file.suggestedFilename()).toMatch(/^Management \d{4}-\d{2}-\d{2}\.xlsx$/);
  const bytes = readFileSync((await file.path())!);
  expect(bytes.subarray(0, 2).toString()).toBe("PK"); // an xlsx is a zip
});

test("a Campus Director sees their campus only; a Head of Department only results", async ({ page, browser }) => {
  await signIn(page, "campus-director.osh");
  await page.goto("/management?view=results");
  const figures = page.locator("table.figures");
  await expect(figures.getByRole("columnheader", { name: "Oshakati Campus" })).toBeVisible();
  await expect(figures.getByRole("columnheader", { name: "Windhoek" })).toHaveCount(0);
  await expect(figures.getByRole("columnheader", { name: "Total" })).toHaveCount(0);

  const hod = await (await browser.newContext()).newPage();
  await signIn(hod, "head-of-department.accf");
  await hod.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Management", exact: true }).click();
  await expect(hod.getByRole("tab")).toHaveCount(0); // results only: no tabs
  await expect(hod.getByRole("heading", { name: /^Results, 2026/ })).toBeVisible();
  await expect(hod.getByRole("row").filter({ hasText: "ACC1511 Financial Accounting I" })).toBeVisible();
  await expect(hod.getByRole("row").filter({ hasText: "CMP1521" })).toHaveCount(0);
});

test("a list exports as it is shown; staff without a leading position see no Management", async ({ page }) => {
  await signIn(page, "registry-officer.whk");
  await expect(page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Management", exact: true })).toHaveCount(0);
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Purchase requests", exact: true }).click();
  await expect(page.getByRole("row").filter({ hasText: "Paper and toner for the Registry counter" })).toBeVisible();
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Export to Excel" }).click();
  expect((await download).suggestedFilename()).toMatch(/^Purchase requests .*\.xlsx$/);
});
