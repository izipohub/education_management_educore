import { expect, test } from "@playwright/test";
import { signIn } from "./support";

test("the Registrar gives an approval to another position, and takes it back", async ({ page, browser }) => {
  await signIn(page, "registrar");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Approval matrix" }).click();
  await expect(page.getByRole("heading", { name: "Approval matrix" })).toBeVisible();
  const row = page.getByRole("listitem").filter({ hasText: "Graduation" });
  await expect(row).toContainText("Registrar");
  const modal = page.getByRole("dialog", { name: "Graduation" });
  // an earlier run stopped half-way: start from the default
  if (await row.getByText("Changed from the default").count()) {
    await page.getByRole("button", { name: "Change who gives Graduation" }).click();
    await modal.getByRole("button", { name: "Back to the default" }).click();
    await expect(row).not.toContainText("Changed from the default");
  }

  await page.getByRole("button", { name: "Change who gives Graduation" }).click();
  await modal.getByLabel("Student Affairs Officer").check();
  await modal.getByRole("button", { name: "Save" }).click();
  await expect(row).toContainText("Registrar, Student Affairs Officer");
  await expect(row).toContainText("Changed from the default");

  try {
    // Student Affairs, which has no Graduation screen of its own, now has it, with the confirm step
    const other = await browser.newPage();
    await signIn(other, "student-affairs-officer");
    await other.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Graduation" }).click();
    await expect(other.getByRole("heading", { name: "Graduation" })).toBeVisible();
    await other.close();
  } finally {
    await page.getByRole("button", { name: "Change who gives Graduation" }).click();
    await modal.getByRole("button", { name: "Back to the default" }).click();
    await expect(row).not.toContainText("Changed from the default");
  }
  const after = await browser.newPage();
  await signIn(after, "student-affairs-officer");
  await expect(after.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Graduation" })).toHaveCount(0);
  await after.close();
});

test("ICT does not keep the approval matrix", async ({ page }) => {
  await signIn(page, "ict-administrator");
  await expect(page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Approval matrix" })).toHaveCount(0);
});

test("the Registrar keeps the academic approvals and the Bursar the finance ones", async ({ page, browser }) => {
  await signIn(page, "registrar");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Approval matrix" }).click();
  const waivers = page.getByRole("listitem").filter({ hasText: "Fee waivers" });
  await expect(waivers).toContainText("Kept by the Bursar");
  await expect(page.getByRole("button", { name: "Change who gives Fee waivers" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Change who gives Graduation" })).toBeVisible();

  const bursar = await browser.newPage();
  await signIn(bursar, "bursar");
  await bursar.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Approval matrix" }).click();
  await expect(bursar.getByRole("button", { name: "Change who gives Fee waivers" })).toBeVisible();
  await expect(bursar.getByRole("listitem").filter({ hasText: "Graduation" })).toContainText("Kept by the Registrar");
  await bursar.close();
});
