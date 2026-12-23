import { expect, test } from "./fixtures";

test.describe("daily briefing schedule controls", () => {
  // The isolated Next dev server compiles the briefing route on first use.
  test.describe.configure({ timeout: 120_000 });

  test("supports Enable, Pause, Resume, and Remove lifecycle", async ({
    authenticatedPage,
  }) => {
    let schedule: {
      id: string;
      name: string;
      kind: string;
      interval_minutes: number;
      status: "active" | "paused";
      next_run_at: string;
      last_run_at: string | null;
      created_at: string;
      updated_at: string;
    } | null = null;

    await authenticatedPage.route("**/api/v1/workspace/briefing", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          greeting: "Good morning",
          summary: "1 open task ready for review.",
          stats: {
            open_todos: 1,
            overdue_todos: 0,
            due_today_todos: 1,
            unread_notifications: 0,
            active_schedules: schedule?.status === "active" ? 1 : 0,
            pinned_items: 0,
          },
          overdue_todos: [],
          due_today_todos: [],
          active_schedules: schedule ? [schedule] : [],
          recent_pins: [],
          active_persona: null,
          connected_sources: ["gmail"],
        }),
      });
    });

    await authenticatedPage.route("**/api/v1/workspace/briefing/schedule", async (route) => {
      const method = route.request().method();
      const nowIso = new Date().toISOString();
      if (method === "GET") {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify(schedule),
        });
        return;
      }
      if (method === "POST") {
        schedule = {
          id: "sched-1",
          name: "Daily Briefing",
          kind: "daily_briefing",
          interval_minutes: 1440,
          status: "active",
          next_run_at: new Date(Date.now() + 86_400_000).toISOString(),
          last_run_at: null,
          created_at: nowIso,
          updated_at: nowIso,
        };
        await route.fulfill({
          status: 201,
          contentType: "application/json",
          body: JSON.stringify(schedule),
        });
        return;
      }
      if (method === "PATCH") {
        const body = route.request().postDataJSON() as { status?: "active" | "paused" };
        if (!schedule) {
          await route.fulfill({ status: 404, body: "{}" });
          return;
        }
        schedule = {
          ...schedule,
          status: body.status ?? schedule.status,
          updated_at: nowIso,
        };
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify(schedule),
        });
        return;
      }
      if (method === "DELETE") {
        schedule = null;
        await route.fulfill({ status: 204, body: "" });
        return;
      }
      await route.continue();
    });

    const initialScheduleRead = authenticatedPage.waitForResponse((response) => {
      const request = response.request();
      return (
        new URL(response.url()).pathname === "/api/v1/workspace/briefing/schedule" &&
        request.method() === "GET"
      );
    });
    await authenticatedPage.goto("/dashboard/briefing", { waitUntil: "domcontentloaded" });
    // The schedule request comes from the hydrated client effect. Wait for it
    // before clicking so the test cannot dispatch against server-rendered HTML.
    await initialScheduleRead;
    await expect(authenticatedPage.getByRole("heading", { name: "Proactive Daily Briefing" })).toBeVisible();

    // Enable schedule
    const createScheduleRequest = authenticatedPage.waitForRequest((request) => {
      return (
        new URL(request.url()).pathname === "/api/v1/workspace/briefing/schedule" &&
        request.method() === "POST"
      );
    });
    await authenticatedPage.getByRole("button", { name: "Enable Schedule" }).click();
    await createScheduleRequest;
    await expect(authenticatedPage.getByRole("button", { name: "Pause" })).toBeVisible();
    await expect(authenticatedPage.getByText("Active", { exact: true })).toBeVisible();

    // Pause schedule (verifies the inverted-toggle fix)
    await authenticatedPage.getByRole("button", { name: "Pause" }).click();
    await expect(authenticatedPage.getByRole("button", { name: "Resume" })).toBeVisible();
    await expect(authenticatedPage.getByText("Paused", { exact: true })).toBeVisible();

    // Resume schedule
    await authenticatedPage.getByRole("button", { name: "Resume" }).click();
    await expect(authenticatedPage.getByRole("button", { name: "Pause" })).toBeVisible();
    await expect(authenticatedPage.getByText("Active", { exact: true })).toBeVisible();

    // Remove schedule
    await authenticatedPage.getByRole("button", { name: "Remove" }).click();
    await expect(authenticatedPage.getByRole("button", { name: "Enable Schedule" })).toBeVisible();
  });
});
