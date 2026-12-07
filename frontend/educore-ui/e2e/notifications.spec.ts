import { expect, test } from "@playwright/test";
import { signIn } from "./support";

test("the bell shows what waits, and opens it", async ({ page }) => {
  await signIn(page, "head-of-department.comp");
  await page.getByRole("button", { name: /^Notifications/ }).click();
  const panel = page.getByRole("dialog", { name: "Notifications" });
  const summary = panel.getByRole("button").filter({ hasText: "Waiting for you in EduCore" }).first();
  await expect(summary).toContainText("Leave applications to decide");
  await page.screenshot({ path: "e2e/results/notifications.png" });
  await summary.click();
  await expect(page).toHaveURL(/\/$/);
  await expect(page.getByRole("button", { name: "Notifications", exact: true })).toBeVisible(); // nothing unread now
});

test("EduCore installs as an app when the browser offers it", async ({ page }) => {
  const manifest = await (await page.request.get("/api/method/educore.api.v1.pwa.manifest")).json();
  expect(manifest.display).toBe("standalone");
  expect(manifest.icons.map((i: { sizes: string }) => i.sizes)).toContain("512x512");
  expect((await page.request.get("/sw.js")).ok()).toBeTruthy();

  await signIn(page, "student1.whk");
  const install = page.getByRole("button", { name: "Install app" });
  await expect(install).toHaveCount(0); // not offered yet
  await page.evaluate(() => {
    const offer = Object.assign(new Event("beforeinstallprompt"), {
      prompt: async () => undefined,
      userChoice: Promise.resolve({ outcome: "dismissed" }),
    });
    window.dispatchEvent(offer);
  });
  await expect(install).toBeVisible();
  await install.click();
  await expect(install).toHaveCount(0);
});
