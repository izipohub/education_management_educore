import { expect, test } from "@playwright/test";
import { signIn } from "./support";

/*
 * Paying online through DPO. The demo site has no DPO account, so DPO's side is stood in for at EduCore's own API:
 * the overview says paying online is on, starting a payment hands back an address, and the result says paid. What
 * EduCore does with DPO's replies is tested on the server (test_online_payments).
 */
test("ICT connects DPO: off until a company token is given", async ({ page }) => {
  await signIn(page, "ict-administrator");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Integrations" }).click();
  const panel = page.locator("section", { has: page.getByRole("heading", { name: "Paying online (DPO)" }) }).last();
  await expect(panel.getByText("Off", { exact: true })).toBeVisible();
  await expect(panel.getByRole("button", { name: "Test connection" })).toBeDisabled();
  await panel.getByLabel("Company token").fill("NOT-A-REAL-TOKEN");
  await expect(panel.getByRole("button", { name: "Test connection" })).toBeEnabled();
  await expect(panel.getByRole("button", { name: "Save", exact: true })).toBeVisible();
  // not saved: the demo site stays without DPO
});

test("a student pays online and comes back to the result", async ({ page }) => {
  await signIn(page, "student1.whk");
  await page.route("**/api/method/educore.api.v1.student.overview*", async (route) => {
    const response = await route.fetch();
    const body = await response.json();
    body.message.fees.how_to_pay.online = true;
    await route.fulfill({ response, json: body });
  });
  let asked = 0;
  await page.route("**/api/method/educore.api.v1.online_payments.pay_fees", (route) => {
    asked = Number(JSON.parse(route.request().postData() || "{}").amount);
    return route.fulfill({ json: { message: { name: "OP-2026-TEST", url: "/payment-return?ref=OP-2026-TEST" } } });
  });
  await page.route("**/api/method/educore.api.v1.online_payments.result", (route) =>
    route.fulfill({ json: { message: { name: "OP-2026-TEST", purpose: "Student fees", amount: 750, status: "Paid", back: "/my-studies/fees" } } }),
  );

  await page.goto("/my-studies/fees");
  const amount = page.getByLabel("Amount to pay");
  await amount.fill("750");
  await amount.blur();
  await page.getByRole("button", { name: "Pay online" }).click();
  await expect(page.getByRole("heading", { name: "Payment received" })).toBeVisible();
  expect(asked).toBe(750);
  await expect(page.getByText("OP-2026-TEST")).toBeVisible();
  await page.screenshot({ path: "e2e/results/payment-return.png", fullPage: true });
  await page.getByRole("link", { name: "Back to my fees" }).click();
  await expect(page).toHaveURL(/my-studies\/fees/);
  await page.unrouteAll({ behavior: "ignoreErrors" });
});

test("Finance sees what was paid online", async ({ page }) => {
  await signIn(page, "bursar");
  await page.goto("/student-payments");
  await page.getByRole("tab", { name: /Paid online/ }).click();
  await expect(page.getByText("Nothing paid online yet").or(page.getByRole("columnheader", { name: "Paid by" }))).toBeVisible();
});
