import { expect, test } from "./fixtures";

// This is a reachability matrix, not a substitute for the workflow suites.
// It catches route-level regressions (missing chunks, server errors, auth
// redirects, and shell crashes) for each major authenticated surface.
const authenticatedRoutes = [
  "/dashboard",
  "/dashboard/deepspace",
  "/dashboard/documents",
  "/dashboard/query",
  "/dashboard/collections",
  "/dashboard/mcp",
  "/dashboard/skills",
  "/dashboard/settings/notifications",
  "/dashboard/settings/profile",
  "/dashboard/settings/providers",
] as const;

test.describe("authenticated dashboard route matrix", () => {
  test.describe.configure({ timeout: 60_000 });

  test("does not preload dashboard stylesheets that are never used", async ({
    authenticatedPage,
  }) => {
    const unusedStylesheetWarnings: string[] = [];
    authenticatedPage.on("console", (message) => {
      if (
        message.type() === "warning" &&
        message.text().includes("was preloaded using link preload but not used") &&
        /\/_next\/static\/chunks\/[^\s"']+\.css/.test(message.text())
      ) {
        unusedStylesheetWarnings.push(message.text());
      }
    });

    await authenticatedPage.goto("/dashboard", { waitUntil: "domcontentloaded" });
    await expect(
      authenticatedPage.locator('nav a[href="/dashboard"]').first(),
    ).toBeVisible();
    await authenticatedPage.waitForTimeout(3_500);

    expect(unusedStylesheetWarnings).toEqual([]);
  });

  test("loads and animates the Aevora dashboard mark", async ({ authenticatedPage }) => {
    await authenticatedPage.goto("/dashboard", { waitUntil: "domcontentloaded" });

    const aevoraMark = authenticatedPage.locator("img.aevora-nav-orb").first();
    await expect(aevoraMark).toBeVisible();
    await expect
      .poll(() => aevoraMark.evaluate((image: HTMLImageElement) => image.naturalWidth))
      .toBeGreaterThan(0);
    await expect(aevoraMark).toHaveCSS("animation-name", "aevora-nav-orb-breathe");

    const brokenVisibleImages = await authenticatedPage.locator("img").evaluateAll((images) =>
      (images as HTMLImageElement[])
        .filter((image) => {
          const bounds = image.getBoundingClientRect();
          const inViewport =
            bounds.width > 0 &&
            bounds.height > 0 &&
            bounds.bottom > 0 &&
            bounds.top < window.innerHeight;
          return inViewport && (!image.complete || image.naturalWidth === 0);
        })
        .map((image) => image.currentSrc || image.src),
    );
    expect(brokenVisibleImages).toEqual([]);
  });

  test("renders the requested DeepSpace logo in the aligned nav slot", async ({
    authenticatedPage,
  }) => {
    await authenticatedPage.goto("/dashboard", { waitUntil: "domcontentloaded" });

    const deepSpaceLink = authenticatedPage.getByRole("link", { name: "DeepSpace", exact: true });
    await expect(deepSpaceLink).toBeVisible();
    await expect(deepSpaceLink).toContainText("DeepSpace");
    const deepSpaceMark = deepSpaceLink.locator("img");
    await expect(deepSpaceMark).toHaveAttribute(
      "src",
      /DeepSpace(?:%20| )Logo\/DeepSpace_Logo_Only_NoBlack_Exact\.svg/,
    );
    await expect(deepSpaceMark).toHaveAttribute("width", "18");
    await expect(deepSpaceMark).toHaveAttribute("height", "18");
    await expect(deepSpaceMark).toHaveCSS("display", "block");
    await expect(deepSpaceMark).toHaveCSS("object-fit", "contain");
  });

  test("renders the dashboard workspace surfaces with summary-only briefing data", async ({
    authenticatedPage,
  }) => {
    const requestedPaths: string[] = [];
    authenticatedPage.on("request", (request) => {
      requestedPaths.push(new URL(request.url()).pathname);
    });

    await authenticatedPage.goto("/dashboard", { waitUntil: "domcontentloaded" });

    const today = authenticatedPage.getByTestId("today-summary");
    await expect(today).toBeVisible();
    await expect(today).toContainText("Daily Workspace Briefing");
    await expect(authenticatedPage.getByTestId("notifications-summary")).toBeVisible();
    await expect(authenticatedPage.getByTestId("destination-document-organization")).toHaveAttribute(
      "href",
      "/dashboard/documents/organization",
    );
    await expect(authenticatedPage.getByTestId("workspace-card-quick-spotlight")).toBeVisible();
    await expect(authenticatedPage.getByTestId("workspace-card-aevora")).toBeVisible();
    await expect(authenticatedPage.getByTestId("plan-usage")).toContainText("E2E");
    await expect(authenticatedPage.getByTestId("destination-deepspace")).toContainText(
      "No chat usage recorded yet",
    );
    await expect(authenticatedPage.locator('a[href="/dashboard/collections/col-e2e-1"]')).toBeVisible();
    await expect(authenticatedPage.getByText("Showing 1 of 4 collections.")).toBeVisible();
    await expect(
      authenticatedPage
        .getByTestId("settings-shortcuts")
        .locator('a[href="/dashboard/settings/providers"]'),
    ).toBeVisible();
    await expect(authenticatedPage.getByText("Connected", { exact: true })).toHaveCount(0);
    await expect(authenticatedPage.locator("body")).not.toContainText("LiveKit");

    expect(requestedPaths.some((path) => path.endsWith("/workspace/briefing/summary"))).toBe(true);
    expect(requestedPaths.some((path) => path.endsWith("/workspace/briefing"))).toBe(false);
  });

  test("keeps Document Organization and collections available without provider settings", async ({
    limitedPage,
  }) => {
    await limitedPage.goto("/dashboard", { waitUntil: "domcontentloaded" });

    await expect(limitedPage.getByTestId("destination-document-organization")).toHaveAttribute(
      "href",
      "/dashboard/documents/organization",
    );
    await expect(limitedPage.locator('a[href="/dashboard/collections/col-e2e-1"]')).toBeVisible();
    await expect(limitedPage.getByTestId("workspace-card-quick-spotlight")).toBeVisible();
    await expect(
      limitedPage
        .getByTestId("settings-shortcuts")
        .locator('a[href="/dashboard/settings/providers"]'),
    ).toHaveCount(0);
  });

  test("renders one rotating wormhole asset beside the DeepSpace response avatar", async ({
    authenticatedPage,
  }) => {
    await authenticatedPage.goto("/dashboard/deepspace", { waitUntil: "domcontentloaded" });

    const wormhole = authenticatedPage.locator(".deepspace-wormhole").first();
    await expect(wormhole).toBeVisible({ timeout: 30_000 });
    const asset = wormhole.locator("img");
    await expect(asset).toHaveCount(1);
    await expect(asset).toHaveAttribute(
      "src",
      /AverQel(?:%20| )Logo\/deepspace-wormhole-aperture\.svg/,
    );
    await expect(asset).toHaveClass(/deepspace-wormhole__asset/);
    await expect(asset).toHaveCSS("animation-name", "deepspace-wormhole-rotate");
  });

  for (const route of authenticatedRoutes) {
    test(`${route} renders without a server error`, async ({ authenticatedPage }) => {
      const pageErrors: string[] = [];
      authenticatedPage.on("pageerror", (error) => pageErrors.push(error.message));
      const response = await authenticatedPage.goto(route, { waitUntil: "domcontentloaded" });
      expect(
        response?.status(),
        `${route} should return a successful document response`,
      ).toBeLessThan(400);
      await expect(authenticatedPage.locator("body")).not.toContainText("Internal Server Error");
      await expect(authenticatedPage.locator("body")).not.toContainText("Application error");
      await authenticatedPage.waitForTimeout(250);
      expect(pageErrors, `${route} should not throw in the browser`).toEqual([]);
    });
  }
});
