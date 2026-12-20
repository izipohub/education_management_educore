import { expect, test } from "@playwright/test";
import { signIn } from "./support";

test("a lecturer applies for leave on My HR and withdraws it", async ({ page }) => {
  await signIn(page, "lecturer.nurs.whk");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "HR self-service" }).click();
  await expect(page.getByRole("heading", { name: "My HR" })).toBeVisible();
  await expect(page.getByRole("paragraph").filter({ hasText: /^Annual Leave$/ })).toBeVisible();
  // an earlier run stopped half-way: its application would overlap this one
  const left = page.getByRole("row").filter({ hasText: "19-03-2027" }).filter({ hasText: "Waiting" });
  if (await left.count()) {
    await left.getByRole("button", { name: "Withdraw" }).click();
    await page.getByRole("dialog", { name: "Withdraw the leave" }).getByRole("button", { name: "Withdraw" }).click();
    await expect(left).toHaveCount(0);
  }
  await page.getByRole("button", { name: "Apply for leave" }).click();
  const modal = page.getByRole("dialog", { name: "Apply for leave" });
  // Friday 19 to Tuesday 23 March 2027: the weekend and Independence Day (observed) are not counted
  // under load a date picker can drop typing while its calendar opens: type again until it holds
  for (const [label, value] of [["First day", "19-03-2027"], ["Last day", "23-03-2027"]]) {
    const field = modal.getByLabel(label);
    await expect(async () => {
      await field.fill(value);
      await field.press("Escape");
      await expect(field).toHaveValue(value, { timeout: 1000 });
    }).toPass();
  }
  await expect(modal.getByText("2 days of leave")).toBeVisible();
  await modal.getByRole("button", { name: "Apply", exact: true }).click();
  // earlier runs' withdrawn applications stay listed: the waiting one is this run's
  const row = page.getByRole("row").filter({ hasText: "19-03-2027" }).filter({ hasText: "Waiting" });
  await expect(row).toHaveCount(1);
  await page.screenshot({ path: "e2e/results/my-hr.png", fullPage: true });
  await row.getByRole("button", { name: "Withdraw" }).click();
  await page.getByRole("dialog", { name: "Withdraw the leave" }).getByRole("button", { name: "Withdraw" }).click();
  await expect(row).toHaveCount(0);
});

test("the head of department sees the leave waiting for them", async ({ page }) => {
  await signIn(page, "head-of-department.comp");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Staff leave" }).click();
  const row = page.getByRole("row").filter({ hasText: "Tuhafeni Nghaamwa" });
  await expect(row).toContainText("Annual Leave");
  await row.getByRole("button", { name: "Not approved" }).click();
  const modal = page.getByRole("dialog");
  await expect(modal.getByRole("button", { name: "Not approved" })).toBeDisabled(); // a refusal says why
  await page.screenshot({ path: "e2e/results/staff-leave.png", fullPage: true });
  await modal.getByRole("button", { name: "Cancel" }).click();
  // not decided: the demo application stays waiting
});

test("HR verifies changes to staff details and keeps the entitlements", async ({ page }) => {
  await signIn(page, "hr-manager");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Staff leave" }).click();
  await page.getByRole("tab", { name: /^Detail changes/ }).click();
  const row = page.getByRole("row").filter({ hasText: "Riaan Steenkamp" });
  await expect(row).toContainText("First National Bank Namibia");
  await expect(row.getByRole("link", { name: "Document" })).toBeVisible();
  await expect(row.getByRole("button", { name: "Verified" })).toBeVisible();
  await page.getByRole("tab", { name: "Entitlements" }).click();
  await expect(page.getByLabel("Annual Leave")).toHaveValue("20 days");
});

test("a student has no My HR", async ({ page }) => {
  await signIn(page, "student1.whk");
  await expect(page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "HR self-service" })).toHaveCount(0);
});

test("a staff member sees when their carried leave must be taken", async ({ page }) => {
  await signIn(page, "registry-officer.whk");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "HR self-service" }).click();
  await expect(page.getByText(/13 days of your annual leave are carried from your last leave cycle\. Take them by \d\d-\d\d-\d{4}/)).toBeVisible();
  await page.waitForTimeout(600);
  await page.screenshot({ path: "e2e/results/my-hr-carried.png", fullPage: true });
});

test("HR sees the carried leave, warned, to extend on agreement", async ({ page }) => {
  await signIn(page, "hr-manager");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Staff leave" }).click();
  await page.getByRole("tab", { name: /^Carried leave/ }).click();
  const row = page.getByRole("row").filter({ hasText: "Ester Nekongo" });
  await expect(row).toContainText("Warned");
  await expect(row.getByRole("button", { name: "Extend to six months" })).toBeVisible();
  await page.screenshot({ path: "e2e/results/staff-leave-carried.png", fullPage: true });
});
