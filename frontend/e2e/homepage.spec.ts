import { expect, test } from "@playwright/test";

// The public landing page lives in the standalone AverQel Web frontend. The
// main app root redirects into the workspace: signed-in contexts land on
// /dashboard, signed-out contexts are sent by AuthGuard to /auth/login.
test("root redirects into the app (dashboard when signed in, login when not)", async ({ page }) => {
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

  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto("/");

  await expect(page).toHaveURL(/\/(dashboard|auth\/login)$/);
  if (page.url().endsWith("/dashboard")) {
    // Dashboard home heading (sidebar is hidden below the lg breakpoint,
    // and cold CI starts can be slow — allow generous time to render).
    await expect(page.getByRole("heading", { name: /Your work, in one place\./ })).toBeVisible({
      timeout: 15000,
    });
  } else {
    await expect(page.getByText("Welcome Back")).toBeVisible({ timeout: 15000 });
  }

  await expect.poll(() => hydrationErrors).toEqual([]);
});
