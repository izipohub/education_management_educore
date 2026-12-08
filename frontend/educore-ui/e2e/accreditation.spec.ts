import { expect, test } from "@playwright/test";
import { openRow, record, signIn, tableRow } from "./support";

/** The demo: every programme accredited by the Namibia Qualifications Authority, the Diploma in Information Technology
 * until 30 April 2027 (within the six months' notice), the nursing degree also by the Nursing Council
 * (educore.setup.demo_catalogue). */

test("Quality Assurance sees an accreditation ending soon from their home", async ({ page }) => {
  await signIn(page, "quality-assurance-officer");
  const waiting = page.locator("section").filter({ has: page.getByRole("heading", { name: "Waiting for you" }) }).last();
  await waiting.getByRole("link", { name: /Accreditations ending soon/ }).click();
  await expect(page.getByRole("heading", { name: "Accreditation", exact: true })).toBeVisible();
  await expect(tableRow(page, "Diploma in Information Technology").getByText("Ending")).toBeVisible();
  await expect(tableRow(page, "Bachelor of Computer Science")).toHaveCount(0); // in force: under All
  await page.screenshot({ path: "e2e/results/accreditation.png", fullPage: true });
  // the rules are Quality Assurance's; cancelled here
  await page.getByRole("button", { name: "Rules" }).click();
  await expect(page.getByLabel("New intakes need the programme accredited")).toBeChecked();
  await page.getByRole("button", { name: "Cancel" }).click();
});

test("Quality Assurance keeps a programme's decisions and qualification", async ({ page }) => {
  await signIn(page, "quality-assurance-officer");
  await page.goto("/accreditation");
  await page.getByRole("tab", { name: /^All/ }).click();
  await openRow(page, "Bachelor of Nursing Science");
  await expect(record(page).getByRole("cell", { name: /^Namibia Qualifications Authority/ })).toBeVisible();
  await expect(record(page).getByRole("cell", { name: /^Nursing Council of Namibia/ })).toBeVisible();
  await expect(record(page).getByText("Taking new students")).toBeVisible();
  await expect(record(page).getByText("Anatomy and Physiology")).toBeVisible();
  await page.screenshot({ path: "e2e/results/accreditation-programme.png", fullPage: true });
  // a renewal starts from the body, with new dates; cancelled here, so the demo stays as it is
  await page.getByRole("button", { name: "Renew Nursing Council of Namibia" }).click();
  const dialog = page.getByRole("dialog", { name: "Record a decision" });
  await expect(dialog.getByLabel("Accrediting body")).toHaveValue("Nursing Council of Namibia");
  await dialog.getByRole("button", { name: "Cancel" }).click();
});

test("the Registrar reads a programme's accreditation only", async ({ page }) => {
  await signIn(page, "registrar");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Accreditation" }).click();
  await expect(page.getByRole("heading", { name: "Accreditation", exact: true })).toBeVisible();
  await page.getByRole("tab", { name: /^All/ }).click();
  await openRow(page, "Bachelor of Computer Science");
  await expect(record(page).getByRole("cell", { name: /^Namibia Qualifications Authority/ })).toBeVisible();
  await expect(page.getByRole("button", { name: "Record a decision" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: /^Change/ })).toHaveCount(0);
});

test("lecturers have no accreditation screen", async ({ page }) => {
  await signIn(page, "lecturer.comp.whk");
  await expect(page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Accreditation" })).toHaveCount(0);
});
