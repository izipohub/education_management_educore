import { expect, test } from "@playwright/test";
import { openRow, record, signIn } from "./support";

// a simulated camera, allowed without asking
test.use({ launchOptions: { args: ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"] }, permissions: ["camera"] });

test("the registry photographs a student with the camera for the student card", async ({ page }) => {
  await signIn(page, "registrar");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Students", exact: true }).click();
  await openRow(page, "Martha Shilongo");
  // where the student stands now: the semester in session or the recess
  await expect(record(page).getByText(/^(Recess · Semester \d \d{4} begins|\d{4}, semester ends)/)).toBeVisible();
  await expect(page.getByRole("link", { name: "Statement" })).toBeVisible();
  // no photograph yet: the card waits for one
  await expect(page.getByText("A photograph is required to print the student card.")).toBeVisible();
  await expect(page.getByRole("link", { name: "Student card" })).toHaveCount(0);

  await page.getByRole("button", { name: "Take photograph" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.locator("video")).toBeVisible();
  await expect.poll(() => dialog.locator("video").evaluate((v: HTMLVideoElement) => v.videoWidth)).toBeGreaterThan(0);
  await dialog.getByRole("button", { name: "Take" }).click();
  await expect(dialog.getByRole("img", { name: "The photograph taken" })).toBeVisible();
  await expect(dialog.getByRole("button", { name: "Use photograph" })).toBeEnabled();
  await dialog.getByRole("button", { name: "Retake" }).click();
  await expect(dialog.locator("video")).toBeVisible();
  // a test picture is not kept on a demo student
  await dialog.getByRole("button", { name: "Cancel" }).click();
  await expect(dialog).toHaveCount(0);
});

test("a student prints their own statement", async ({ page }) => {
  await signIn(page, "student1.osh");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Fees" }).click();
  const href = await page.getByRole("link", { name: "Print statement (PDF)" }).getAttribute("href");
  const pdf = await page.request.get(href!);
  expect(pdf.headers()["content-type"]).toContain("application/pdf");
});
