import { expect, test } from "@playwright/test";
import { signIn } from "./support";

/*
 * Texts (Twilio) and the AI assistant (Ollama). The demo site has neither, so the assistant's answers are stood in
 * for at EduCore's own API; what EduCore sends the model, and to whom, is tested on the server (test_assistant).
 */
test("ICT sees texts and the assistant, both off", async ({ page }) => {
  await signIn(page, "ict-administrator");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Integrations" }).click();
  for (const title of ["Texts (Twilio)", "AI assistant (Ollama)"]) {
    const panel = page.locator("section", { has: page.getByRole("heading", { name: title }) }).last();
    await expect(panel.getByText("Off", { exact: true })).toBeVisible();
  }
  const ai = page.locator("section", { has: page.getByRole("heading", { name: "AI assistant (Ollama)" }) }).last();
  await expect(ai.getByLabel("API key")).toHaveCount(0);
  await ai.getByLabel("Ollama address").fill("https://ollama.com");
  await expect(ai.getByLabel("API key")).toBeVisible(); // Ollama Cloud needs a key
  await page.screenshot({ path: "e2e/results/integrations-all.png", fullPage: true });
  // not saved
});

test("a student asks the assistant", async ({ page }) => {
  await page.route("**/api/method/educore.api.v1.session.me*", async (route) => {
    const response = await route.fetch();
    const body = await response.json();
    if (body.message) body.message.assistant = "ask"; // none before signing in
    await route.fulfill({ response, json: body });
  });
  let asked: { role: string; content: string }[] = [];
  await page.route("**/api/method/educore.api.v1.assistant.ask", (route) => {
    asked = JSON.parse(JSON.parse(route.request().postData() || "{}").conversation);
    return route.fulfill({ json: { message: { answer: "You owe N$ 750, due on 31 January." } } });
  });
  await signIn(page, "student1.whk");
  await page.getByRole("button", { name: "Ask EduCore" }).click();
  const chat = page.getByRole("dialog", { name: "Ask EduCore" });
  await expect(chat.getByText("may be wrong")).toBeVisible();
  await chat.getByLabel("Your question").fill("What do I owe?");
  await chat.getByRole("button", { name: "Send" }).click();
  await expect(chat.getByText("You owe N$ 750, due on 31 January.")).toBeVisible();
  expect(asked).toEqual([{ role: "user", content: "What do I owe?" }]);
  await page.screenshot({ path: "e2e/results/assistant.png" });
  await chat.getByRole("button", { name: "Close" }).click();
  await expect(page.getByRole("button", { name: "Ask EduCore" })).toBeVisible();
  await page.unrouteAll({ behavior: "ignoreErrors" });
});

test("without the assistant switched on, nobody sees it", async ({ page }) => {
  await signIn(page, "student1.whk");
  await expect(page.getByRole("heading").first()).toBeVisible();
  await expect(page.getByRole("button", { name: "Ask EduCore" })).toHaveCount(0);
});
