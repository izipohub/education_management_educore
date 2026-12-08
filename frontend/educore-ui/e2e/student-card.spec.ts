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
  await expect(page.getByRole("link", { name: /card$/ }).filter({ hasText: /Issue and print card|Reprint card/ })).toHaveCount(0);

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

test("the card desk lists who waits for a card this year", async ({ page }) => {
  await signIn(page, "registrar");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Student cards" }).click();
  await expect(page.getByRole("heading", { name: "Student cards" })).toBeVisible();
  // the demo students have no photograph yet: each waits for one
  await expect(page.getByRole("heading", { name: "Photograph needed" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Martha Shilongo" })).toBeVisible();
});

test("a student keeps their contact details up to date", async ({ page }) => {
  await signIn(page, "student1.osh");
  await page.goto("/profile");
  const panel = page.locator("section").filter({ has: page.getByRole("heading", { name: "Contact details" }) });
  await panel.getByRole("button", { name: "Update contact details" }).click();
  const field = panel.getByLabel("Alternative number");
  const before = await field.inputValue();
  const next = before === "+264 81 555 0199" ? "+264 81 555 0198" : "+264 81 555 0199";
  await field.fill(next);
  await panel.getByRole("button", { name: "Save" }).click();
  await expect(panel.getByText(next)).toBeVisible();
  await expect(panel.getByText(/make an enquiry to the Registry/)).toBeVisible();
});

test("the internal auditor sees who opened a student's record", async ({ page, browser }) => {
  const registry = await browser.newPage();
  await signIn(registry, "registry-officer.osh");
  await registry.goto("/students");
  await registry.getByRole("link", { name: "Martha Shilongo" }).first().click();
  await expect(registry.getByText("Student profile")).toBeVisible();
  await registry.close();

  await signIn(page, "internal-auditor");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Access audit" }).click();
  await page.getByRole("tab", { name: /Student records/ }).click();
  await expect(page.getByText(/Martha Shilongo \(EDU-STU-/).first()).toBeVisible();
});
