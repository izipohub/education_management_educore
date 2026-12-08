import { expect, test } from "@playwright/test";
import { openRow, record, signIn, tableRow } from "./support";

/** The demo (educore.setup.demo_institution): Namibia's holidays and the university's own dates for 2026 and 2027;
 * Council, Senate, the appeals committee, the FST faculty board (its secretary the FST faculty officer at Windhoek)
 * and the examination board; six policies, the Admission Policy overdue for review. */

test("the registrar keeps the calendar of the academic year", async ({ page }) => {
  await signIn(page, "registrar");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Calendar" }).click();
  await expect(page.getByRole("heading", { name: /^Calendar \d{4}$/ })).toBeVisible();
  await page.getByRole("combobox", { name: "Academic year" }).click();
  await page.getByRole("option", { name: "2027", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Calendar 2027" })).toBeVisible();
  await expect(record(page).getByText("Semester 1", { exact: true }).first()).toBeVisible();
  await expect(record(page).getByText("Heroes' Day").first()).toBeVisible();
  await expect(record(page).getByText("Senate meeting").first()).toBeVisible();
  // dates kept elsewhere say where
  await expect(record(page).getByText("Registration setup").first()).toBeVisible();
  await page.getByRole("button", { name: "Add a date" }).click();
  const dialog = page.getByRole("dialog", { name: "Add a date" });
  await expect(dialog.getByRole("button", { name: "Save" })).toBeDisabled();
  await dialog.getByRole("button", { name: "Cancel" }).click();
  await page.getByRole("button", { name: "Academic year" }).click();
  await expect(page.getByRole("dialog", { name: "Academic year 2027" }).getByRole("textbox", { name: "Semester" }).first()).toHaveValue("Semester 1");
  await page.screenshot({ path: "e2e/results/calendar.png", fullPage: true });
});

test("a student reads the calendar without staff dates", async ({ page }) => {
  await signIn(page, "student1.whk");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Calendar" }).click();
  await page.getByRole("combobox", { name: "Academic year" }).click();
  await page.getByRole("option", { name: "2027", exact: true }).click();
  await expect(record(page).getByText("Orientation week for first-year students")).toBeVisible();
  await expect(record(page).getByText("Staff development day")).toHaveCount(0);
  await expect(record(page).getByText("Senate meeting")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Add a date" })).toHaveCount(0);
});

test("a committee's secretary records its resolutions", async ({ page }) => {
  await signIn(page, "faculty-officer.fst.whk");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Committees" }).click();
  await expect(page.getByRole("tab", { name: /Secretary of/ })).toBeVisible();
  await openRow(page, "Faculty Board of Science and Technology");
  await expect(record(page).getByText("Elizabeth Kandjeke").first()).toBeVisible();
  await expect(page.getByRole("button", { name: "Record a resolution" })).toBeVisible();
  // members are the Registrar's office's
  await expect(page.getByRole("button", { name: "Add a member" })).toHaveCount(0);
  await page.getByRole("button", { name: "Record a resolution" }).click();
  await expect(page.getByRole("dialog", { name: "Record a resolution" }).getByRole("button", { name: "Save" })).toBeDisabled();
});

test("the Senate's register shows the curriculum and policy resolutions", async ({ page }) => {
  await signIn(page, "registrar");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Committees" }).click();
  await page.getByRole("link", { name: "Senate", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Senate", exact: true })).toBeVisible();
  await expect(tableRow(page, "SEN/").filter({ hasText: "Assessment Policy version 3.0 approved" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Add a member" })).toBeVisible();
  await page.screenshot({ path: "e2e/results/committee.png", fullPage: true });
});

test("the registrar sees policies due for review and opens one", async ({ page }) => {
  await signIn(page, "registrar");
  const waiting = page.locator("section").filter({ has: page.getByRole("heading", { name: "Waiting for you" }) }).last();
  await waiting.getByRole("link", { name: /Policies overdue for review/ }).click();
  await expect(tableRow(page, "Admission Policy").getByText("Review overdue")).toBeVisible();
  await page.getByRole("tab", { name: /In force/ }).click();
  await page.getByRole("link", { name: /^Assessment Policy ACA-001/ }).click();
  await expect(page.getByRole("heading", { name: "Assessment Policy" })).toBeVisible();
  await expect(record(page).getByText("Coming into force")).toBeVisible();
  await expect(record(page).getByText("SEN/2026/11")).toBeVisible();
  await expect(page.getByRole("button", { name: "Add an approved version" })).toBeVisible();
  await page.screenshot({ path: "e2e/results/policy.png", fullPage: true });
});

test("a student sees the policies for students only", async ({ page }) => {
  await signIn(page, "student1.whk");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Policies" }).click();
  await expect(tableRow(page, "Assessment Policy")).toBeVisible();
  await expect(tableRow(page, "Staff Leave Policy")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Add a policy" })).toHaveCount(0);
});

test("students have no committees", async ({ page }) => {
  await signIn(page, "student1.whk");
  await expect(page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Committees" })).toHaveCount(0);
});

test("the calendar shows a month as a grid", async ({ page }) => {
  await signIn(page, "registrar");
  await page.goto("/calendar");
  await page.getByRole("combobox", { name: "Academic year" }).click();
  await page.getByRole("option", { name: "2027", exact: true }).click();
  await page.getByRole("button", { name: "Month" }).click();
  // the year starts in February: step to August, Heroes' Day on the 26th
  await expect(page.getByRole("heading", { name: "February 2027" })).toBeVisible();
  for (let i = 0; i < 6; i++) await page.getByRole("button", { name: "Next month" }).click();
  await expect(page.getByRole("heading", { name: "August 2027" })).toBeVisible();
  await expect(page.getByRole("gridcell", { name: "2027-08-26" }).getByRole("button", { name: "Heroes' Day" })).toBeVisible();
  await page.getByRole("button", { name: "List" }).click();
});
