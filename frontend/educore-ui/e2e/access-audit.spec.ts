import { expect, test } from "@playwright/test";
import { signIn } from "./support";

test("the internal auditor sees who changed access, and ICT viewing as someone", async ({ page, browser }) => {
  // something to audit, whatever ran before: the Registrar gives an approval and takes it back, ICT views as the Bursar
  const registrar = await browser.newPage();
  await signIn(registrar, "registrar");
  await registrar.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Approval matrix" }).click();
  const row = registrar.getByRole("listitem").filter({ hasText: "Graduation" });
  const modal = registrar.getByRole("dialog", { name: "Graduation" });
  await expect(row).toContainText("Registrar");
  if (await row.getByText("Changed from the default").count()) {
    await registrar.getByRole("button", { name: "Change who gives Graduation" }).click();
    await modal.getByRole("button", { name: "Back to the default" }).click();
    await expect(row).not.toContainText("Changed from the default");
  }
  await registrar.getByRole("button", { name: "Change who gives Graduation" }).click();
  await modal.getByLabel("Student Affairs Officer").check();
  await modal.getByRole("button", { name: "Save" }).click();
  await expect(row).toContainText("Changed from the default");
  await registrar.getByRole("button", { name: "Change who gives Graduation" }).click();
  await modal.getByRole("button", { name: "Back to the default" }).click();
  await expect(row).not.toContainText("Changed from the default");
  await registrar.close();

  const ict = await browser.newPage();
  await signIn(ict, "ict-administrator");
  await ict.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "View as user" }).click();
  await ict.getByLabel("Person").pressSequentially("Shipanga");
  await ict.getByRole("option", { name: /Selma Shipanga/ }).click();
  await ict.getByLabel("Reason").fill("Checking the access audit");
  await ict.getByRole("button", { name: "View as them" }).click();
  await ict.getByRole("status").filter({ hasText: "Viewing as" }).getByRole("button", { name: "End and sign out" }).click();
  await expect(ict).toHaveURL(/\/login/);
  await ict.close();

  await signIn(page, "internal-auditor");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Access audit" }).click();
  await expect(page.getByRole("heading", { name: "Access audit" })).toBeVisible();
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
