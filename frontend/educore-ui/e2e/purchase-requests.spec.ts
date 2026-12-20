import { expect, test } from "@playwright/test";
import { signIn } from "./support";

test("a member of staff asks to buy, and sees where the request goes", async ({ page }) => {
  await signIn(page, "registry-officer.whk");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Purchase requests", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Purchase requests" })).toBeVisible();
  await expect(page.getByRole("row").filter({ hasText: "Paper and toner for the Registry counter" })).toContainText("With Bernadette Kruger");

  await page.getByRole("button", { name: "New request" }).click();
  const dialog = page.getByRole("dialog", { name: "New purchase request" });
  await expect(dialog).toContainText("left of");
  await dialog.getByLabel("What it is for").fill("Visitor chairs for the Registry counter");
  await dialog.getByLabel("Item 1", { exact: true }).fill("Visitor chair");
  await dialog.getByLabel("Item 1 quantity").fill("4");
  await dialog.getByLabel("Item 1 price").fill("1350");
  await dialog.getByLabel("Item 1 price").blur();
  await expect(dialog).toContainText("Estimated total");
  await expect(dialog).toContainText("three quotations needed");
  await page.screenshot({ path: "e2e/results/purchase-request.png", fullPage: true });
  await dialog.getByRole("button", { name: "Send" }).click();
  const sent = page.getByRole("row").filter({ hasText: "Visitor chairs for the Registry counter" }).first();
  await expect(sent).toContainText("With budget holder");

  // taken back, so reruns start the same
  await sent.getByRole("button", { name: "Open" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Withdraw" }).click();
  await expect(sent).toContainText("Withdrawn");
});

test("the budget holder decides; returning says what to change", async ({ page }) => {
  await signIn(page, "campus-director.whk");
  await page.getByRole("link", { name: "Purchase requests pending approval" }).click();
  const row = page.getByRole("row").filter({ hasText: "Paper and toner for the Registry counter" });
  await expect(row).toContainText("Ester Nekongo");
  await row.getByRole("button", { name: "Return" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByRole("button", { name: "Return" })).toBeDisabled();
  await dialog.getByRole("button", { name: "Cancel" }).click();
});

test("the Bursar approves over the limit, and asset disposals", async ({ page }) => {
  await signIn(page, "bursar");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Purchase requests", exact: true }).click();
  await page.getByRole("tab", { name: /To approve/ }).click();
  const laptops = page.getByRole("row").filter({ hasText: "Laptops for the Examinations office" });
  await expect(laptops).toContainText("Over budget");
  await expect(laptops).toContainText("seven years old");
  await page.getByRole("tab", { name: /Asset disposals/ }).click();
  await expect(page.getByRole("row").filter({ hasText: "Data projector, Main Hall" })).toContainText("Write-off");
  await page.screenshot({ path: "e2e/results/asset-disposals.png", fullPage: true });
});

test("a custodian sees the assets in their custody", async ({ page }) => {
  await signIn(page, "registry-officer.whk");
  await page.goto("/my-hr?tab=assets");
  await expect(page.getByRole("row").filter({ hasText: "Laptop, Registry counter" })).toBeVisible();
});
