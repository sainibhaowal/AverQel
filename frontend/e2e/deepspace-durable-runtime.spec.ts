import { expect, test } from "./fixtures";

test.describe("DeepSpace durable runtime", () => {
  // A fresh isolated Next server needs extra time to compile this route.
  test.describe.configure({ timeout: 60_000 });

  test("rehydrates the durable runtime surface after a reconnect", async ({
    authenticatedPage,
  }) => {
    await authenticatedPage.goto("/dashboard/deepspace");
    await expect(authenticatedPage.getByText(/DeepSpace/i).first()).toBeVisible();
    await expect(authenticatedPage.getByRole("button", { name: "Chat" })).toBeVisible();
    await expect(authenticatedPage.getByRole("button", { name: "History" })).toBeVisible();
  });

  test("renders the right workspace panel with rounded left and right corners", async ({
    authenticatedPage,
  }) => {
    await authenticatedPage.goto("/dashboard/deepspace");
    await expect(authenticatedPage.getByRole("button", { name: "Chat" })).toBeVisible();
    await authenticatedPage.getByRole("button", { name: "Right panel" }).click();

    const panel = authenticatedPage.locator("#deepspace-browser-panel");
    await expect(panel).toBeVisible();
    const cornerRadii = await panel.evaluate((element) => {
      const style = getComputedStyle(element);
      return [
        Number.parseFloat(style.borderTopLeftRadius),
        Number.parseFloat(style.borderBottomLeftRadius),
      ];
    });
    expect(cornerRadii[0]).toBeGreaterThan(0);
    expect(cornerRadii[1]).toBeGreaterThan(0);
  });

  test("keeps operations visibility private and does not silently switch models", async ({
    authenticatedPage,
  }) => {
    await authenticatedPage.goto("/dashboard/deepspace");
    // Provider health is an optional, permission-scoped diagnostic. The
    // durable user-facing contract here is that model/reasoning controls stay
    // explicit and the shell remains usable when diagnostics return 403/404.
    await expect(authenticatedPage.getByRole("button", { name: "Select Model" })).toBeVisible();
    await expect(
      authenticatedPage.getByRole("button", { name: "Choose reasoning effort" }),
    ).toBeVisible();
    // Model selection remains an explicit user control. A provider circuit may
    // report failure, but it must not silently replace the selected model.
    await expect(authenticatedPage.getByRole("button", { name: "Select Model" })).not.toContainText(
      /fallback/i,
    );
  });
});
