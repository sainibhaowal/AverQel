import { expect, test } from "./fixtures";

const categories = [
  { code: "support", label: "Support", channels: ["in_app", "email"] },
  { code: "feedback", label: "Feedback", channels: ["in_app", "email"] },
  { code: "query", label: "Query", channels: ["in_app", "email"] },
  { code: "provider", label: "Provider", channels: ["in_app", "email"] },
  { code: "storage", label: "Storage", channels: ["in_app", "email"] },
  { code: "plan", label: "Plan", channels: ["in_app", "email"] },
  { code: "system", label: "System", channels: ["in_app", "email"] },
  { code: "documents", label: "Documents", channels: ["in_app", "email"] },
  { code: "deepspace", label: "DeepSpace", channels: ["in_app", "email"] },
  { code: "collection_moderation", label: "Qel Connect moderation", channels: ["in_app", "email"] },
  { code: "collections", label: "Qel Connect", channels: ["in_app"] },
];

test.describe("quiet hours notification settings", () => {
  test.describe.configure({ timeout: 120_000 });

  test("renders quiet hours card, toggles urgent break-through, and saves preferences", async ({
    authenticatedPage,
  }) => {
    let savedPrefs = {
      email_enabled: false,
      email_delivery_available: false,
      digest_frequency: "none",
      timezone: "UTC",
      preferences_configured: true,
      quiet_hours_enabled: true,
      quiet_hours_start: 22,
      quiet_hours_end: 8,
      quiet_hours_urgent_breakthrough: true,
      quiet_hours_status: {
        active: false,
        timezone: "UTC",
        local_time: "14:00",
        ends_at: null,
        next_change_at: "2026-12-25T22:00:00Z",
        duration_hours: 10,
      },
      muted_domains: [] as string[],
      categories,
    };

    await authenticatedPage.route("**/api/v1/notifications/preferences", async (route) => {
      if (route.request().method() === "GET") {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify(savedPrefs),
        });
        return;
      }
      if (route.request().method() === "PUT") {
        const body = route.request().postDataJSON() as Record<string, unknown>;
        savedPrefs = { ...savedPrefs, ...body };
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify(savedPrefs),
        });
        return;
      }
      await route.continue();
    });

    await authenticatedPage.goto("/dashboard/settings/notifications", {
      waitUntil: "domcontentloaded",
    });

    await expect(authenticatedPage.getByRole("heading", { name: "Quiet hours" })).toBeVisible();
    await expect(authenticatedPage.getByText("22:00 – 08:00")).toBeVisible();
    await expect(authenticatedPage.getByText("10 hours")).toBeVisible();

    const urgentSwitch = authenticatedPage.getByRole("switch", {
      name: "Allow urgent alerts to break through",
    });
    await expect(urgentSwitch).toHaveAttribute("aria-checked", "true");
    await urgentSwitch.click();
    await expect(urgentSwitch).toHaveAttribute("aria-checked", "false");

    await authenticatedPage.getByLabel("Quiet hours time zone").fill("Europe/Berlin");

    const putPromise = authenticatedPage.waitForRequest(
      (req) =>
        new URL(req.url()).pathname === "/api/v1/notifications/preferences" &&
        req.method() === "PUT",
    );
    await authenticatedPage.getByRole("button", { name: "Save preferences" }).click();
    const putReq = await putPromise;
    expect(putReq.postDataJSON()).toMatchObject({
      timezone: "Europe/Berlin",
      quiet_hours_enabled: true,
      quiet_hours_start: 22,
      quiet_hours_end: 8,
      quiet_hours_urgent_breakthrough: false,
    });
    await expect(authenticatedPage.getByText("Saved", { exact: true })).toBeVisible();
  });
});
