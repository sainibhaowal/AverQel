import { expect, test } from "@playwright/test";

test.describe.configure({ timeout: 120_000 });

test("desktop documentation sidebar scrolls to the final guides", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/documentation");

  const navigation = page.getByRole("navigation", { name: "Documentation sections" });
  await expect(navigation).toBeVisible();
  const initialMetrics = await navigation.evaluate((element) => ({
    clientHeight: element.clientHeight,
    scrollHeight: element.scrollHeight,
  }));
  expect(initialMetrics.clientHeight).toBeGreaterThan(0);
  expect(initialMetrics.scrollHeight).toBeGreaterThan(initialMetrics.clientHeight);

  const navigationBoxBeforeScroll = await navigation.boundingBox();
  expect(navigationBoxBeforeScroll).not.toBeNull();
  await page.mouse.move(
    navigationBoxBeforeScroll!.x + navigationBoxBeforeScroll!.width / 2,
    navigationBoxBeforeScroll!.y + navigationBoxBeforeScroll!.height / 2,
  );
  await page.mouse.wheel(0, 10_000);
  await expect.poll(() => navigation.evaluate((element) => element.scrollTop)).toBeGreaterThan(0);

  const feedbackLink = navigation.getByRole("link", { name: "Share feedback", exact: true });
  await expect(feedbackLink).toBeVisible();
  const [navigationBox, feedbackBox] = await Promise.all([
    navigation.boundingBox(),
    feedbackLink.boundingBox(),
  ]);
  expect(navigationBox).not.toBeNull();
  expect(feedbackBox).not.toBeNull();
  expect(feedbackBox!.y).toBeGreaterThanOrEqual(navigationBox!.y);
  expect(feedbackBox!.y + feedbackBox!.height).toBeLessThanOrEqual(
    navigationBox!.y + navigationBox!.height,
  );

  await feedbackLink.click();
  await expect(page).toHaveURL(/\/documentation\/feedback$/, { timeout: 60_000 });
  await expect(page.getByRole("heading", { name: "Share feedback", level: 1 })).toBeVisible({
    timeout: 60_000,
  });
  await expect.poll(() => navigation.evaluate((element) => element.scrollTop)).toBeGreaterThan(0);
  await expect(feedbackLink).toBeInViewport();
});

test("mobile documentation menu scrolls and exposes workspace guides", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 700 });
  await page.goto("/documentation");
  await page.getByRole("button", { name: "Open documentation menu" }).click();

  const navigation = page.getByRole("navigation", { name: "Mobile documentation sections" });
  await expect(navigation).toBeVisible();
  const initialMetrics = await navigation.evaluate((element) => ({
    clientHeight: element.clientHeight,
    scrollHeight: element.scrollHeight,
  }));
  expect(initialMetrics.clientHeight).toBeGreaterThan(0);
  expect(initialMetrics.scrollHeight).toBeGreaterThan(initialMetrics.clientHeight);

  await navigation.hover();
  await page.mouse.wheel(0, 10_000);
  await expect.poll(() => navigation.evaluate((element) => element.scrollTop)).toBeGreaterThan(0);
  await expect(
    navigation.getByRole("link", { name: "Quick Spotlight", exact: true }),
  ).toBeVisible();

  await navigation.getByRole("link", { name: "Quick Spotlight", exact: true }).click();
  await expect(page).toHaveURL(/\/documentation\/workspace-productivity#quick-spotlight$/, {
    timeout: 60_000,
  });
  await expect(
    page.getByRole("heading", { name: "Workspace Productivity, Briefing & Desktop", level: 1 }),
  ).toBeVisible({ timeout: 60_000 });
  await page.getByRole("button", { name: "Open documentation menu" }).click();
  await expect(navigation).toBeVisible();
  await expect.poll(() => navigation.evaluate((element) => element.scrollTop)).toBeGreaterThan(0);
  await expect(
    navigation.getByRole("link", { name: "Quick Spotlight", exact: true }),
  ).toBeVisible();
});

test("documentation uses dark surfaces and justified text without changing the app theme", async ({
  page,
}) => {
  await page.addInitScript(() => {
    window.localStorage.setItem("averqel-theme", "light");
  });
  await page.goto("/documentation");

  const globalThemeIsLight = await page
    .locator("html")
    .evaluate((element) => element.classList.contains("dark"));
  expect(globalThemeIsLight).toBe(false);

  const documentation = page.locator("main.docs-shell");
  await expect(documentation).toBeVisible();
  expect(await documentation.evaluate((element) => getComputedStyle(element).colorScheme)).toBe(
    "dark",
  );
  await expect
    .poll(() => documentation.evaluate((element) => getComputedStyle(element).backgroundColor))
    .toBe("rgb(11, 15, 12)");
  await expect
    .poll(() =>
      documentation
        .locator(".theme-panel")
        .first()
        .evaluate((element) => getComputedStyle(element).backgroundColor),
    )
    .toContain("17, 23, 18");

  const paragraph = page.locator(".docs-content p").first();
  await expect
    .poll(() => paragraph.evaluate((element) => getComputedStyle(element).textAlign))
    .toBe("justify");
});
