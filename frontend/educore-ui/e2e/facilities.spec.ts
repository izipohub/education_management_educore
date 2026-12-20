import { expect, test } from "@playwright/test";
import { signIn } from "./support";

test("a member of staff books a room that is free, confirmed at once", async ({ page }) => {
  await signIn(page, "registry-officer.whk");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Facility bookings", exact: true }).click();
  await expect(page.getByRole("row").filter({ hasText: "Registry staff meeting" })).toContainText("Confirmed");

  await page.getByRole("button", { name: "Book", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Book" });
  const day = new Date();
  day.setDate(day.getDate() + 21);
  const dd = (n: number) => String(n).padStart(2, "0");
  await dialog.getByRole("combobox", { name: "Date", exact: true }).fill(`${dd(day.getDate())}-${dd(day.getMonth() + 1)}-${day.getFullYear()}`);
  await dialog.getByRole("combobox", { name: "Date", exact: true }).press("Escape");
  await dialog.getByRole("combobox", { name: "From", exact: true }).click();
  await page.getByRole("option", { name: "18:00", exact: true }).click();
  await dialog.getByRole("combobox", { name: "To", exact: true }).click();
  await page.getByRole("option", { name: "19:00", exact: true }).last().click();
  await dialog.getByRole("button", { name: "Find what is free" }).click();
  await dialog.getByText("Lecture Room 1").click();
  await dialog.getByLabel("What it is for").fill("Debating society practice");
  await expect(dialog).toContainText("Confirmed at once.");
  await page.screenshot({ path: "e2e/results/book-room.png", fullPage: true });
  await dialog.getByRole("button", { name: "Book", exact: true }).click();
  // earlier runs' cancelled bookings stay listed: the confirmed one is this run's
  const booked = page.getByRole("row").filter({ hasText: "Debating society practice" }).filter({ hasText: "Confirmed" });
  await expect(booked).toHaveCount(1);

  // taken back, so reruns start the same
  await booked.getByRole("button", { name: "Cancel" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Cancel the booking" }).click();
  await expect(booked).toHaveCount(0);
});

test("the Facilities Manager approves the hall and sees the campus's bookings", async ({ page }) => {
  await signIn(page, "facilities-manager.whk");
  await page.getByRole("link", { name: "Facility bookings pending approval" }).click();
  await expect(page.getByRole("row").filter({ hasText: "Graduation rehearsal" })).toContainText("Main Hall");
  await expect(page.getByRole("row").filter({ hasText: "School visits for student recruitment" })).toContainText("Rehoboth and Mariental");
  await page.getByRole("tab", { name: "On campus" }).click();
  await expect(page.getByRole("row").filter({ hasText: "End-of-year concert" })).toContainText("Windhoek Community Choir");
  await page.screenshot({ path: "e2e/results/campus-bookings.png", fullPage: true });
  await page.getByRole("tab", { name: "Vehicles and equipment" }).click();
  await expect(page.getByRole("row").filter({ hasText: "Toyota Hilux N 4417 W" })).toBeVisible();
});

test("the Facilities Manager keeps the rooms: facilities, safety rules, hire", async ({ page }) => {
  await signIn(page, "facilities-manager.whk");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Rooms", exact: true }).click();
  await expect(page.getByRole("row").filter({ hasText: "Main Hall" })).toContainText("Hired out at N$ 450.00");
  await expect(page.getByRole("row").filter({ hasText: "Science Laboratory" })).toContainText("safety rules");
  await expect(page.getByRole("row").filter({ hasText: "Computer Laboratory 1" })).toContainText("40 computers");
  await page.screenshot({ path: "e2e/results/rooms.png", fullPage: true });
});

test("a student reports a fault, with or without a photo", async ({ page }) => {
  await signIn(page, "student1.whk");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Maintenance requests" }).click();
  await expect(page.getByRole("row").filter({ hasText: "Broken window" })).toContainText("Reported");
  await page.getByRole("button", { name: "New maintenance request" }).click();
  const dialog = page.getByRole("dialog", { name: "New maintenance request" });
  await expect(dialog.getByLabel("Equipment")).toHaveCount(0); // students say where, not which asset
  await dialog.getByLabel("What is wrong").fill("Light flickering");
  await dialog.getByLabel("Details").fill("The front row lights flicker all the time.");
  await dialog.getByRole("button", { name: "Report" }).click();
  const mine = page.getByRole("row").filter({ hasText: "Light flickering" }).first();
  await expect(mine).toContainText("Reported");
  await mine.getByRole("button", { name: "Open" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Withdraw" }).click();
  await expect(mine).toContainText("Withdrawn");
});

test("the Facilities Manager assigns faults by priority", async ({ page }) => {
  await signIn(page, "facilities-manager.whk");
  await page.getByRole("link", { name: "Maintenance requests pending assignment" }).click();
  const fault = page.getByRole("row").filter({ hasText: "Broken window" });
  await expect(fault).toContainText("student");
  await expect(page.getByRole("row").filter({ hasText: "Air conditioning not cooling" })).toContainText("Coastal Air Conditioning");
  await fault.getByRole("button", { name: "Assign" }).click();
  const assign = page.getByRole("dialog");
  await expect(assign).toContainText("To be fixed within 3 days");
  await expect(assign.getByRole("button", { name: "Assign" })).toBeDisabled();
  await page.screenshot({ path: "e2e/results/maintenance.png", fullPage: true });
  await assign.getByRole("button", { name: "Cancel" }).click();
});
