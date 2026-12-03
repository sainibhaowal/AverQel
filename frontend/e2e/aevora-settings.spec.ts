import { expect, test } from "./fixtures";

test.describe("Aevora voice settings", () => {
  test("shows the live Orb preview and all voice engine states", async ({ authenticatedPage: page }) => {
    await page.goto("/dashboard/settings/voice");

    await expect(page.getByRole("heading", { name: "Voice Assistant" })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Live Aevora Orb" })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Orb Runtime Settings" })).toBeVisible();

    for (const state of [
      "Idle",
      "Connecting",
      "Listening",
      "Thinking",
      "Speaking",
      "Duplex",
      "Searching",
      "Coding",
      "Executing",
      "Interrupting",
      "Disconnected",
    ]) {
      await expect(page.getByRole("button", { name: state, exact: true })).toBeVisible();
    }
  });

  test("persists Orb preferences and exposes the settings route", async ({ authenticatedPage: page }) => {
    await page.goto("/dashboard/settings");
    await page.getByRole("link", { name: /Voice Assistant/ }).click();
    await expect(page).toHaveURL(/\/dashboard\/settings\/voice$/);

    await page.getByRole("button", { name: "Violet" }).click();
    await page.getByLabel("Intensity").fill("1.6");
    await page.getByText("Reduced motion", { exact: true }).click();

    await expect
      .poll(() =>
        page.evaluate(() => {
          const value = window.localStorage.getItem("averqel_voice_orb_settings_v1");
          return value ? JSON.parse(value) : null;
        }),
      )
      .toMatchObject({ themeId: "violet", intensity: 1.6, reducedMotion: true });

    await page.reload();
    await expect(page.getByText("1.6×")).toBeVisible();
    await expect(page.getByLabel("Reduced motion")).toBeChecked();
  });
});
