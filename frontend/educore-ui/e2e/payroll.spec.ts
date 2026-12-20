import { expect, test } from "@playwright/test";
import { signIn } from "./support";

test("the Payroll Officer calculates December", async ({ page }) => {
  await signIn(page, "payroll-officer");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Payroll" }).click();
  await expect(page.getByRole("heading", { name: "Payroll", exact: true })).toBeVisible();
  // the demo paid October and November
  await expect(page.getByRole("row").filter({ hasText: "November 2026" })).toContainText("Approved");
  const december = page.getByRole("row").filter({ hasText: "December 2026" });
  if (await december.count()) {
    await december.getByRole("button", { name: "Open" }).click();
    await page.getByRole("button", { name: "Recalculate" }).click();
  } else {
    await page.getByRole("button", { name: "Calculate" }).click();
  }
  await expect(page.getByRole("heading", { name: "Payroll for December 2026" })).toBeVisible();
  await expect(page.getByText("Staff paid")).toBeVisible();
  await expect(page.getByRole("button", { name: "Send for approval" })).toBeEnabled();
  await page.screenshot({ path: "e2e/results/payroll-run.png", fullPage: true });
  await page.getByRole("tab", { name: "Tax tables" }).click();
  await expect(page.getByText(/Confirmed by/)).toBeVisible();
  await expect(page.getByLabel("Bracket 2 from")).toHaveValue("100,000");
});

test("the Bursar downloads the bank payments of an approved month", async ({ page }) => {
  await signIn(page, "bursar");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Payroll" }).click();
  await page.getByRole("row").filter({ hasText: "November 2026" }).getByRole("button", { name: "Open" }).click();
  await expect(page.getByRole("heading", { name: "Bank payments" })).toBeVisible();
  const download = page.waitForEvent("download");
  await page.getByRole("link", { name: "All banks (CSV)" }).click();
  expect((await download).suggestedFilename()).toBe("Payments 2026-11.csv");
});

test("a lecturer has their November payslip on My HR", async ({ page }) => {
  await signIn(page, "lecturer.comp.whk");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "HR self-service" }).click();
  await page.getByRole("tab", { name: "Payslips" }).click();
  await expect(page.getByRole("row").filter({ hasText: "11-2026" })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Payroll" })).toHaveCount(0);
});
