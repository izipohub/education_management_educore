import { expect, test } from "@playwright/test";
import { signIn } from "./support";

// a 1×1 PNG
const PNG = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==", "base64");

test("the avatar opens the profile: photo and password", async ({ page }) => {
  await signIn(page, "lecturer.comp.whk");
  await page.getByRole("button", { name: "Your profile" }).click();
  const menu = page.getByRole("menu", { name: "Your profile" });
  await expect(menu).toContainText("lecturer.comp.whk@educore.localhost");
  await expect(menu.getByRole("menuitem", { name: "My HR" })).toBeVisible();
  await menu.getByRole("menuitem", { name: "My profile" }).click();
  await expect(page.getByRole("heading", { name: "My profile" })).toBeVisible();
  await expect(page.getByText("Staff number")).toBeVisible();

  // a photo, then back to none (reruns start the same)
  await page.getByLabel("Photo", { exact: true }).setInputFiles({ name: "me.png", mimeType: "image/png", buffer: PNG });
  await expect(page.getByRole("button", { name: "Remove photo" })).toBeVisible();
  await page.screenshot({ path: "e2e/results/profile.png", fullPage: true });
  await expect(page.getByRole("button", { name: "Export to Excel" })).toHaveCount(0);
  await page.getByRole("button", { name: "Remove photo" }).click();
  await expect(page.getByRole("button", { name: "Add a photo" })).toBeVisible();

  // the password: both new ones must match before it can change
  await page.getByLabel("Current password").fill("Campus-Demo-2026");
  await page.getByLabel("New password", { exact: true }).fill("Kalahari-Sunrise-2027");
  await page.getByLabel("New password again").fill("Kalahari-Sunrise-2028");
  await expect(page.getByText("The two new passwords differ")).toBeVisible();
  await expect(page.getByRole("button", { name: "Change password" })).toBeDisabled();

  // notices by topic: email off for one, then back on (reruns start the same)
  await expect(page.getByText("Decisions about you and legal deadlines are always emailed")).toBeVisible();
  const email = () => page.getByRole("switch", { name: "Requests pending your decision by email" });
  const was = await email().isChecked();
  await email().click();
  await expect(email()).toBeChecked({ checked: !was });
  await page.reload();
  await expect(email()).toBeChecked({ checked: !was });
  await email().click();
  await expect(email()).toBeChecked({ checked: was });
});

test("a student's menu leads to My studies", async ({ page }) => {
  await signIn(page, "student1.whk");
  await page.getByRole("button", { name: "Your profile" }).click();
  await expect(page.getByRole("menuitem", { name: "My studies" })).toBeVisible();
  await expect(page.getByRole("menuitem", { name: "My HR" })).toHaveCount(0);
  await page.getByRole("menuitem", { name: "My profile" }).click();
  await expect(page.getByRole("switch", { name: "Results and examinations by email" })).toBeVisible();
  await expect(page.getByRole("switch", { name: "Requests pending your decision by email" })).toHaveCount(0);
  await page.getByRole("button", { name: "Your profile" }).click();
  await page.getByRole("menuitem", { name: "Sign out of EduCore" }).click();
  await expect(page.getByRole("dialog", { name: "Sign out?" })).toBeVisible();
});
