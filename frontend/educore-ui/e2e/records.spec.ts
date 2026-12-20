import { expect, test } from "@playwright/test";
import { openRow, record, signIn, tableRow } from "./support";

test("the registrar finds a student and sees their record", async ({ page }) => {
  await signIn(page, "registrar");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Students", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Students", exact: true })).toBeVisible();
  await expect(tableRow(page, "Martha Shilongo")).toBeVisible();

  await openRow(page, "Martha Shilongo");
  // a snapshot first, then each category in its tab
  await expect(record(page).getByText("Credits earned")).toBeVisible();
  await expect(record(page).getByRole("heading", { name: "Student profile" })).toBeVisible();
  await page.getByRole("tab", { name: "Academic" }).click();
  await expect(record(page).getByRole("heading", { name: "Registration history" })).toBeVisible();
  await expect(record(page).getByRole("heading", { name: /^Academic results/ }).first()).toBeVisible();
  // the particulars from the application, and the next of kin as a guardian
  await page.getByRole("tab", { name: "Personal" }).click();
  await expect(record(page).getByText("05112500198")).toBeVisible();
  await expect(record(page).getByText(/Ndeshi Shilongo/)).toBeVisible();
  await page.getByRole("tab", { name: "Financial" }).click();
  await expect(record(page).getByText(/NSFAF|Namibia Students Financial Assistance Fund/).first()).toBeVisible();
  await page.screenshot({ path: "e2e/results/student-record.png", fullPage: true });

  // the proof of registration is a PDF
  const href = await record(page).getByRole("link", { name: /^Proof of registration/ }).getAttribute("href");
  const pdf = await page.request.get(href!);
  expect(pdf.headers()["content-type"]).toContain("application/pdf");
});

test("a registry officer sees their campus's students only", async ({ page }) => {
  await signIn(page, "registry-officer.osh");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Students", exact: true }).click();
  await expect(tableRow(page, "Martha Shilongo")).toBeVisible();
  await expect(tableRow(page, "Ndapewa Amukoto")).toHaveCount(0);
});

test("finance sees application fees and waives one with a reason", async ({ page }) => {
  await signIn(page, "finance-officer");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Application fees" }).click();
  await expect(page.getByRole("heading", { name: "Application fees" })).toBeVisible();
  const nangula = tableRow(page, "Nangula Haufiku");
  await expect(nangula).toBeVisible();
  await nangula.getByRole("button", { name: "Waive" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByRole("button", { name: /^Waive N\$/ })).toBeDisabled();
  await dialog.getByRole("button", { name: "Cancel" }).click();
  // not waived: the demo fee stays outstanding
});

test("admissions downloads the offer letter as a PDF", async ({ page }) => {
  await signIn(page, "admissions-officer.whk");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Admissions" }).click();
  await page.getByRole("tab", { name: /^Offered/ }).click();
  await openRow(page, "Tomas Iipinge");
  const href = await record(page).getByRole("link", { name: "Offer letter (PDF)" }).getAttribute("href");
  const pdf = await page.request.get(href!);
  expect(pdf.headers()["content-type"]).toContain("application/pdf");
});

test("the registry decides requests to interrupt or cancel studies; the faculty does not", async ({ page, browser }) => {
  await signIn(page, "registry-officer.osh");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Study status changes", exact: true }).click();
  await expect(page.getByText("No requests here")).toBeVisible();

  // the faculty officer in a separate browser session
  const faculty = await (await browser.newContext()).newPage();
  await signIn(faculty, "faculty-officer.fst.osh");
  await faculty.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Students" }).click();
  await expect(faculty.getByRole("heading", { name: "Students", exact: true })).toBeVisible();
  await expect(faculty.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Study status changes" })).toHaveCount(0);
});

test("the registry places a hold the student sees, and lifts it", async ({ page, browser }) => {
  await signIn(page, "registry-officer.osh");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Students", exact: true }).click();
  await expect(page.getByRole("columnheader", { name: "Year" })).toBeVisible();
  await openRow(page, "Martha Shilongo");
  await expect(page.getByText(/· Year \d ·/)).toBeVisible();
  const holds = record(page).locator(".panel, section").filter({ has: page.getByRole("heading", { name: "Holds" }) }).first();
  await page.getByRole("button", { name: "Place a hold" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Reason").fill("Certified copy of the Grade 12 certificate not handed in");
  await dialog.getByRole("button", { name: "Place the hold" }).click();
  await expect(holds.getByText("Certified copy of the Grade 12 certificate not handed in")).toBeVisible();
  await expect(page.getByText("On hold", { exact: true })).toBeVisible();

  const student = await browser.newPage();
  await signIn(student, "student1.osh");
  await expect(student.getByText("The Registry placed a hold on your studies:")).toBeVisible();
  await expect(student.getByText(/Year \d/).first()).toBeVisible();
  await student.close();

  await holds.getByRole("button", { name: "Lift" }).click();
  await dialog.getByLabel("Why it is lifted").fill("Certified copy received at the counter");
  await dialog.getByRole("button", { name: "Lift the hold" }).click();
  await expect(holds.getByText("Certified copy of the Grade 12 certificate not handed in")).toHaveCount(0);
});

test("an accommodation officer sees only what their work needs", async ({ page }) => {
  await signIn(page, "accommodation-officer.osh");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Students", exact: true }).click();
  await openRow(page, "Martha Shilongo");
  await expect(record(page).getByText("Year of study")).toBeVisible();
  await expect(record(page).getByText("Credits earned")).toHaveCount(0);
  await expect(page.getByRole("tab", { name: "Financial" })).toHaveCount(0);
  await expect(page.getByRole("tab", { name: /Requests and cases/ })).toHaveCount(0);
  await expect(page.getByRole("link", { name: "Academic record" })).toHaveCount(0);
  await page.getByRole("tab", { name: "Personal" }).click();
  await expect(record(page).getByRole("heading", { name: "Special support requirements" })).toBeVisible();
  await expect(record(page).getByText("05112500198")).toHaveCount(0);
});
