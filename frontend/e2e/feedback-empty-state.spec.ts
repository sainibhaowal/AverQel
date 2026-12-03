import { expect, test } from "./fixtures";

test("feedback campaign empty state has readable light-theme contrast", async ({
  authenticatedPage: page,
}) => {
  test.setTimeout(60_000);

  await page.addInitScript(() => {
    window.localStorage.setItem("averqel-theme", "light");
  });

  await page.route("**/api/v1/auth/profile", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        user_id: "e2e-local-user",
        tenant_id: "e2e-local-tenant",
        collection_code: "E2E",
        email: "e2e@example.org",
        display_name: "E2E User",
        avatar: null,
        roles: ["user"],
        status: "active",
        created_at: "2026-01-01T00:00:00Z",
        last_login_at: null,
        totp_enabled: true,
        mfa_verified: true,
        onboarding_completed: true,
      }),
    });
  });

  await page.route("**/api/v1/app-feedback/campaigns", async (route) => {
    await route.fulfill({ status: 200, contentType: "application/json", body: "[]" });
  });

  await page.route("**/api/v1/app-feedback/mine", async (route) => {
    await route.fulfill({ status: 200, contentType: "application/json", body: "[]" });
  });

  await page.goto("/dashboard/feedback", { waitUntil: "domcontentloaded" });

  const emptyState = page.locator(".feedback-campaigns-empty");
  await expect(emptyState).toContainText(
    "No campaigns are active right now. You can still submit feedback using the form.",
  );
  await expect(emptyState).toHaveCSS("border-top-color", "rgb(97, 148, 119)");
  await expect(emptyState).toHaveCSS("background-image", /linear-gradient/);
  await expect(emptyState.locator("p")).toHaveCSS("color", "rgb(49, 88, 68)");
  await expect(page.locator("html")).not.toHaveClass(/dark/);
});
