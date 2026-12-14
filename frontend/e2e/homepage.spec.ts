import { expect, test } from "@playwright/test";

// The public landing page lives in the standalone `web/` frontend. The main
// app root redirects into the workspace; logged-out users are sent by the
// dashboard AuthGuard to the login page.
test("root redirects into the app and logged-out users land on login", async ({ page }) => {
  const hydrationErrors: string[] = [];
  page.on("pageerror", (error) => {
    if (/hydration|Minified React error #418/i.test(error.message)) {
      hydrationErrors.push(error.message);
    }
  });
  page.on("console", (message) => {
    if (message.type() === "error" && /hydration|Minified React error #418/i.test(message.text())) {
      hydrationErrors.push(message.text());
    }
  });

  await page.setViewportSize({ width: 900, height: 800 });
  await page.goto("/");

  await expect(page).toHaveURL(/\/auth\/login$/);
  await expect(page.getByText("Welcome Back")).toBeVisible();

  await expect.poll(() => hydrationErrors).toEqual([]);
});
