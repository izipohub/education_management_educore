import { expect, test } from "@playwright/test";
import { record, signIn, tableRow } from "./support";

test("a lecturer enters a class's marks and sees the results worked out", async ({ page }) => {
  await signIn(page, "lecturer.comp.whk");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "My modules" }).click();
  await tableRow(page, "CMP2521").getByRole("link", { name: "Marks" }).click();
  await expect(page.getByRole("heading", { level: 1, name: /^CMP2521/ })).toBeVisible();
  await expect(page.getByRole("tab", { name: /^Marks/ })).toHaveAttribute("aria-selected", "true");
  const ca = page.getByRole("spinbutton", { name: /^CA, / }).first();
  await ca.fill("70");
  await page.getByRole("spinbutton", { name: /^Examination, / }).first().fill("60");
  await page.getByRole("spinbutton", { name: /^Examination, / }).first().blur();
  // CA 50%, examination 50%: 65, a B and a pass
  await expect(page.locator("td.final").first()).toHaveText("65");
  await expect(record(page).getByText("Pass", { exact: true }).first()).toBeVisible();
  await page.screenshot({ path: "e2e/results/marks-entry.png", fullPage: true });
  // not saved: the demo marks stay as they are
});

test("the dean moderates the marks of a class the head of department teaches", async ({ page }) => {
  await signIn(page, "dean.fst");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Examinations" }).click();
  await page.getByRole("tab", { name: /^To moderate/ }).click();
  const row = tableRow(page, "Computer Systems");
  await expect(row).toBeVisible();
  await row.getByRole("link", { name: /Computer Systems/ }).click();
  await expect(page.getByRole("button", { name: "Moderated" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Return to lecturer" })).toBeVisible();
  await page.screenshot({ path: "e2e/results/marks-moderation.png", fullPage: true });
});

test("nobody moderates their own work", async ({ page }) => {
  await signIn(page, "hod-lecturer.comp");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Examinations" }).click();
  await page.getByRole("tab", { name: /^To moderate/ }).click();
  await tableRow(page, "Computer Systems").getByRole("link", { name: /Computer Systems/ }).click();
  await expect(page.getByText("You teach this class, so another moderator")).toBeVisible();
  await expect(page.getByRole("button", { name: "Moderated" })).toHaveCount(0);
});

test("the registrar reads the results and sets the rules", async ({ page }) => {
  await signIn(page, "registrar");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Examinations" }).click();
  await page.getByRole("tab", { name: /^Published/ }).click();
  await expect(tableRow(page, "Programming Fundamentals").first()).toBeVisible();
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Examination rules", exact: true }).click();
  await expect(page.getByLabel("Pass mark")).toBeEnabled();
  await page.screenshot({ path: "e2e/results/exam-rules.png", fullPage: true });
});

test("a student sees their published results", async ({ page }) => {
  await signIn(page, "student1.osh");
  await expect(page.getByRole("heading", { name: "Results 2026" })).toBeVisible();
});

test("a lecturer enters a supplementary mark; the examinations office sees it waiting", async ({ page }) => {
  await signIn(page, "lecturer.comp.osh");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "My modules" }).click();
  await tableRow(page, "CMP1521").getByRole("link", { name: "Marks" }).click();
  await expect(page.getByRole("heading", { name: "Supplementary and special examinations" })).toBeVisible();
  await page.getByRole("spinbutton", { name: /^Supplementary, / }).fill("70");
  await page.getByRole("spinbutton", { name: /^Supplementary, / }).blur();
  // CA 50, supplementary 70: 60, recorded at the cap of 50
  await expect(page.locator("td.final").last()).toHaveText("50");
  await page.screenshot({ path: "e2e/results/supplementary-entry.png", fullPage: true });
  // not saved: the demo supplementary stays open

  await page.context().clearCookies();
  await signIn(page, "examinations-officer.osh");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Examinations" }).click();
  await page.getByRole("tab", { name: /^Supplementary/ }).click();
  await expect(tableRow(page, "Computer Systems")).toContainText("Supplementary with lecturer");
});

test("the examinations office grants a special examination for an absence", async ({ page }) => {
  await signIn(page, "examinations-officer.osh");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Examinations" }).click();
  await page.getByRole("tab", { name: /^Published/ }).click();
  await tableRow(page, "EDU1521").click();
  await page.getByRole("button", { name: "Grant special" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByRole("button", { name: "Grant" })).toBeDisabled();
  await dialog.getByLabel("Reason").fill("Hospitalised, medical certificate seen");
  await expect(dialog.getByRole("button", { name: "Grant" })).toBeEnabled();
  await page.screenshot({ path: "e2e/results/special-grant.png", fullPage: true });
  // not granted: the demo absence stays open for the next run
  await dialog.getByRole("button", { name: "Cancel" }).click();
  await expect(page.getByRole("button", { name: "Grant special" })).toBeVisible();
});
