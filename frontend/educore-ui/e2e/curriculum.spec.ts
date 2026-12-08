import { expect, test } from "@playwright/test";
import { openRow, record, signIn, tableRow } from "./support";

/** The demo: each programme's curriculum is its version 1; the Bachelor of Computer Science has a version 2, from the
 * 2027 intake, prepared by the faculty officer at Windhoek and waiting for the Dean. The Dean recommends a version; it takes
 * effect once the Registrar records the Senate's resolution (educore.setup.demo_registration). */

test("the registrar reads a programme's curriculum by year and semester", async ({ page }) => {
  await signIn(page, "registrar");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Curriculum" }).click();
  await expect(page.getByRole("heading", { name: "Curriculum", exact: true })).toBeVisible();
  await openRow(page, "Bachelor of Computer Science");
  await expect(page.getByRole("heading", { name: "Version 1, earlier intakes" })).toBeVisible();
  await expect(record(page).getByText("Programming Fundamentals").first()).toBeVisible();
  await expect(record(page).getByText("Semester 1", { exact: true }).first()).toBeVisible();
  // prerequisites, as the faculty set them
  await expect(record(page).getByText("Needs Programming Fundamentals passed").first()).toBeVisible();
  // read only: the faculty prepares a version, the Dean approves it
  await expect(page.getByRole("button", { name: /prerequisite/ })).toHaveCount(0);
  await expect(page.getByRole("combobox", { name: "When Calculus I runs" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "New version" })).toHaveCount(0);
});

test("the faculty officer sees the version waiting for the Dean", async ({ page }) => {
  await signIn(page, "faculty-officer.fst.osh");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Curriculum" }).click();
  await expect(tableRow(page, "Bachelor of Computer Science").getByText("To approve")).toBeVisible();
  await openRow(page, "Bachelor of Computer Science");
  await expect(page.getByRole("heading", { name: "Version 1, earlier intakes" })).toBeVisible();
  // one version is prepared at a time
  await expect(page.getByRole("button", { name: "New version" })).toHaveCount(0);
  await page.getByRole("combobox", { name: "Version" }).click();
  await page.getByRole("option", { name: /Version 2, from the 2027 intake/ }).click();
  await expect(page.getByRole("heading", { name: "Version 2, from the 2027 intake" })).toBeVisible();
  await expect(record(page).getByText("Introduction to Statistics").first()).toBeVisible();
  await expect(record(page).getByText(/Linear Algebra added in year 2/)).toBeVisible();
  // submitted: no longer changed, and not theirs to approve
  await expect(page.getByRole("combobox", { name: "When Calculus I runs" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: /Recommend|Approve/ })).toHaveCount(0);
  await page.screenshot({ path: "e2e/results/curriculum.png", fullPage: true });
});

test("the Dean recommends or returns a new version from their home", async ({ page }) => {
  await signIn(page, "dean.fst");
  const waiting = page.locator("section").filter({ has: page.getByRole("heading", { name: "Waiting for you" }) }).last();
  await waiting.getByRole("link", { name: /Curriculum versions to approve/ }).click();
  await expect(tableRow(page, "Bachelor of Computer Science").getByText("To approve")).toBeVisible();
  await page.goto("/curriculum/Bachelor%20of%20Computer%20Science?version=BCS-V2");
  await expect(page.getByRole("heading", { name: "Version 2, from the 2027 intake" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Recommend to the Senate" })).toBeVisible();
  await expect(page.getByRole("button", { name: /Record the Senate/ })).toHaveCount(0);
  // returning asks for what should change; cancelled here, so the demo version stays waiting
  await page.getByRole("button", { name: "Return" }).click();
  const dialog = page.getByRole("dialog", { name: "Return to the faculty" });
  await expect(dialog.getByRole("button", { name: "Return" })).toBeDisabled();
  await page.screenshot({ path: "e2e/results/curriculum-dean.png", fullPage: true });
  await dialog.getByRole("button", { name: "Cancel" }).click();
});

test("a student's record shows the curriculum version they follow", async ({ page }) => {
  await signIn(page, "registrar");
  await page.goto("/students/EDU-STU-2026-00001?tab=academic");
  const panel = page.locator("section").filter({ has: page.getByRole("heading", { name: "Curriculum version", exact: true }) });
  await expect(panel.getByRole("link", { name: "Version 1, earlier intakes" })).toBeVisible();
  await expect(panel.getByText("2026", { exact: true })).toBeVisible();
});

test("the registrar keeps how a new version is approved", async ({ page }) => {
  await signIn(page, "registrar");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Curriculum" }).click();
  await page.getByRole("button", { name: "Rules" }).click();
  const dialog = page.getByRole("dialog", { name: "Curriculum rules" });
  await expect(dialog.getByRole("checkbox", { name: /approving body's resolution/ })).toBeChecked();
  // one of the university's committees
  await expect(dialog.getByRole("combobox", { name: "Senate" })).toBeVisible();
  await dialog.getByRole("button", { name: "Cancel" }).click();
});

test("the faculty keeps no curriculum rules", async ({ page }) => {
  await signIn(page, "faculty-officer.fst.osh");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Curriculum" }).click();
  await expect(page.getByRole("heading", { name: "Curriculum", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Rules" })).toHaveCount(0);
});

test("lecturers have no curriculum screen", async ({ page }) => {
  await signIn(page, "lecturer.comp.whk");
  await expect(page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Curriculum" })).toHaveCount(0);
});
