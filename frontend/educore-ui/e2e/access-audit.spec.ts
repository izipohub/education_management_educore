import { expect, test } from "@playwright/test";
import { signIn } from "./support";

test("the internal auditor sees who changed access, and ICT viewing as someone", async ({ page }) => {
  await signIn(page, "internal-auditor");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Access audit" }).click();
  await expect(page.getByRole("heading", { name: "Access audit" })).toBeVisible();
  // the approval matrix changes the Registrar made, and the View as sessions (approval-matrix and view-as specs)
  await page.getByRole("tab", { name: /Approvals/ }).click();
  await expect(page.getByText("Approval given").first()).toBeVisible();
  await page.getByRole("tab", { name: /View as/ }).click();
  await expect(page.getByText("Viewed EduCore as them").first()).toBeVisible();
  await page.screenshot({ path: "e2e/results/access-audit.png", fullPage: true });
});

test("nobody else opens the access audit", async ({ page }) => {
  await signIn(page, "ict-administrator");
  await expect(page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Access audit" })).toHaveCount(0);
});
