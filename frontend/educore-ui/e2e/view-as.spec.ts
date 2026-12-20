import { expect, test } from "@playwright/test";
import { signIn } from "./support";

test("ICT views EduCore as the Bursar, and nothing can be changed", async ({ page }) => {
  await signIn(page, "ict-administrator");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "View as user" }).click();
  await expect(page.getByRole("button", { name: "View as them" })).toBeDisabled();
  await page.getByLabel("Person").pressSequentially("Shipanga");
  await page.getByRole("option", { name: /Selma Shipanga/ }).click();
  await page.getByLabel("Reason").fill("The fee report she sent looks wrong");
  await page.getByRole("button", { name: "View as them" }).click();

  const banner = page.getByRole("status").filter({ hasText: "Viewing as" });
  await expect(banner).toContainText("Selma Shipanga");
  await expect(banner).toContainText("Kaarina Uushona");
  await expect(page.locator(".who .name")).toHaveText("Selma Shipanga");
  await page.screenshot({ path: "e2e/results/view-as.png", fullPage: true });

  // the server refuses any change while viewing
  const refused = await page.evaluate(async () => {
    const me = await (await fetch("/api/method/educore.api.v1.session.me")).json();
    const r = await fetch("/api/method/educore.api.v1.notifications.save_settings", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Frappe-CSRF-Token": me.message.csrf_token },
      body: JSON.stringify({ email_off: [], push_off: [] }),
    });
    return r.status;
  });
  expect(refused).toBe(403);

  await banner.getByRole("button", { name: "End and sign out" }).click();
  await expect(page).toHaveURL(/\/login/);
});

test("other staff have no View as", async ({ page }) => {
  await signIn(page, "registrar");
  await expect(page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "View as user" })).toHaveCount(0);
});
