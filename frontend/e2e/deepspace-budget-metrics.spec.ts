import { expect, test } from "./fixtures";

test.describe("DeepSpace context diagnostics", () => {
  test.describe.configure({ timeout: 60_000 });

  test("shows an unavailable state before provider usage is reported", async ({
    authenticatedPage,
  }) => {
    await authenticatedPage.goto("/dashboard/deepspace");

    const showDetails = authenticatedPage.getByRole("button", {
      name: "Show context usage details",
    });
    await expect(showDetails).toBeVisible();
    await showDetails.click();

    const diagnostics = authenticatedPage.getByRole("dialog", {
      name: "Context usage details",
    });
    await expect(diagnostics).toBeVisible();
    await expect(diagnostics).toContainText("Context Limit");
    await expect(diagnostics).toContainText("Status: unavailable");
  });
});
