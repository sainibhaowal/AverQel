import { expect, test } from "./fixtures";

test.describe.configure({ timeout: 120_000 });

test("Aevora renders aligned 3-pane layout in both light and dark themes without overflow", async ({
  authenticatedPage,
}) => {
  const page = authenticatedPage;
  const session = {
    session_id: "00000000-0000-0000-0000-000000000902",
    title: "Aevora layout test",
    pinned: false,
    provider_id: null,
    model: null,
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
    messages: [],
  };

  await page.route("**/api/v1/voice/aevora/sessions", async (route) => {
    if (route.request().method() === "POST") {
      await route.fulfill({
        status: 201,
        contentType: "application/json",
        body: JSON.stringify(session),
      });
      return;
    }
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ items: [] }),
    });
  });
  await page.route("**/api/v1/voice/aevora/files", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ items: [] }),
    });
  });

  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/dashboard/aevora");
  await expect(page.getByRole("heading", { name: "Aevora", exact: true })).toBeVisible();

  for (const theme of ["light", "dark"] as const) {
    await page.evaluate((targetTheme) => {
      localStorage.setItem("averqel-theme", targetTheme);
      window.dispatchEvent(new Event("averqel-theme-change"));
    }, theme);

    if (theme === "light") {
      await expect(page.locator("html")).not.toHaveClass(/\bdark\b/);
    } else {
      await expect(page.locator("html")).toHaveClass(/\bdark\b/);
    }

    const geometry = await page.evaluate(() => {
      const rootOverflow = document.documentElement.scrollWidth > window.innerWidth;
      const main = document.querySelector("main");
      const mainBox = main?.getBoundingClientRect();
      const leftToggle = document.querySelector<HTMLElement>(
        'button[aria-label*="sessions sidebar"]',
      );
      const rightToggle = document.querySelector<HTMLElement>(
        'button[aria-label*="right workspace pane"]',
      );
      return {
        rootOverflow,
        mainWidth: mainBox?.width ?? 0,
        hasLeftToggle: Boolean(leftToggle),
        hasRightToggle: Boolean(rightToggle),
      };
    });

    expect(geometry.rootOverflow).toBe(false);
    expect(geometry.mainWidth).toBeGreaterThan(360);
    expect(geometry.hasLeftToggle).toBe(true);
    expect(geometry.hasRightToggle).toBe(true);
  }
});
