import { expect, test } from "@playwright/test";

// The public landing page lives in the standalone AverQel Web frontend. The
// main app root redirects into the workspace: signed-in contexts land on
// /dashboard, signed-out contexts are sent by AuthGuard to /auth/login.
test("root redirects into the app (dashboard when signed in, login when not)", async ({ page }) => {
  test.setTimeout(120_000);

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

  await expect(page).toHaveURL(/\/(dashboard|auth\/login)$/, { timeout: 30_000 });
  // Auth resolution is client-side and slow on cold CI starts: the URL can
  // briefly read /dashboard before the guard settles on /auth/login (or the
  // dashboard finishes rendering). Poll for whichever screen settles.
  await expect
    .poll(
      async () => {
        if (page.url().endsWith("/auth/login")) {
          return page
            .getByText("Welcome Back")
            .isVisible()
            .catch(() => false);
        }
        return page
          .getByRole("heading", { name: /Your work/ })
          .isVisible()
          .catch(() => false);
      },
      { timeout: 30000 },
    )
    .toBe(true);

  await expect.poll(() => hydrationErrors).toEqual([]);
});
