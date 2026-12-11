import { expect, test } from "./fixtures";

test.describe.configure({ timeout: 120_000 });

const SESSION_ID = "00000000-0000-0000-0000-000000000901";

function buildSession() {
  const messages = Array.from({ length: 24 }, (_, index) => ({
    id: `aevora-scroll-${index}`,
    role: index % 2 === 0 ? "user" : "assistant",
    text:
      index % 2 === 0
        ? `Question ${index}`
        : `Answer ${index}. ${"This response is intentionally long so the conversation has enough height to scroll. ".repeat(4)}`,
    timestamp: "12:00 PM",
  }));

  return {
    session_id: SESSION_ID,
    title: "Aevora scroll regression",
    pinned: false,
    provider_id: null,
    model: null,
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
    messages,
  };
}

test("Aevora pins the conversation without scrolling the page wrapper", async ({
  authenticatedPage,
}) => {
  const page = authenticatedPage;
  const session = buildSession();

  await page.route("**/api/v1/voice/aevora/sessions", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ items: [session] }),
    });
  });
  await page.route("**/api/v1/voice/aevora/sessions/*", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(session),
    });
  });
  await page.route("**/api/v1/voice/aevora/files", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ items: [] }),
    });
  });

  const readScroll = () =>
    page.evaluate(() => {
      const inner = document.querySelector<HTMLElement>(
        '[data-testid="aevora-conversation-scroll"]',
      );
      const outer = inner?.parentElement;
      return {
        innerTop: inner?.scrollTop ?? -1,
        innerMax: (inner?.scrollHeight ?? 0) - (inner?.clientHeight ?? 0),
        outerTop: outer?.scrollTop ?? -1,
      };
    });

  await page.goto("/dashboard/aevora");
  await expect(page.locator("[data-message-id]")).toHaveCount(14);
  await page.getByRole("button", { name: "Show older messages" }).click();
  await expect(page.locator("[data-message-id]")).toHaveCount(session.messages.length);
  await page.locator('[data-testid="aevora-conversation-scroll"]').evaluate((element) => {
    element.scrollTop = element.scrollHeight;
  });
  await expect
    .poll(async () => {
      const scroll = await readScroll();
      return scroll.innerMax > 0 && Math.abs(scroll.innerTop - scroll.innerMax) <= 2;
    })
    .toBe(true);
  await expect(page.locator("[data-message-id]").last()).toBeInViewport();

  const initialScroll = await readScroll();
  expect(initialScroll.outerTop).toBe(0);

  await page.locator("[data-tracker-message-id]").first().click();
  await expect
    .poll(() =>
      page.evaluate(() => {
        const inner = document.querySelector<HTMLElement>(
          '[data-testid="aevora-conversation-scroll"]',
        );
        return inner?.parentElement?.scrollTop ?? -1;
      }),
    )
    .toBe(0);
  await expect(page.locator("[data-message-id]").first()).toBeInViewport();
});
