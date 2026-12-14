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

  await page.setViewportSize({ width: 900, height: 800 });
  await page.goto("/");

  await expect(page).toHaveURL(/\/(dashboard|auth\/login)$/);
  if (page.url().endsWith("/dashboard")) {
    await expect(page.getByRole("link", { name: "DeepSpace" }).first()).toBeVisible();
  } else {
    await expect(page.getByText("Welcome Back")).toBeVisible();
  }

  await expect.poll(() => hydrationErrors).toEqual([]);
});
