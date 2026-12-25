import { expect, test } from "./fixtures";

test.describe("desktop bridge settings", () => {
  test.describe.configure({ timeout: 120_000 });

  test("navigates from settings to Desktop Bridge and renders web notice", async ({
    authenticatedPage,
  }) => {
    await authenticatedPage.goto("/dashboard/settings");
    const bridgeLink = authenticatedPage.getByRole("link", { name: /Desktop Bridge/i });
    await expect(bridgeLink).toBeVisible();
    await bridgeLink.click();

    await expect(authenticatedPage).toHaveURL(/\/dashboard\/settings\/desktop-bridge$/);
    await expect(authenticatedPage.getByText("Available in AverQel Desktop")).toBeVisible();
  });

  test("renders interactive controls when running with Electron bridge API", async ({
    authenticatedPage,
  }) => {
    await authenticatedPage.addInitScript(() => {
      let state = {
        connected: false,
        connectionId: null as string | null,
        lastError: null as string | null,
        config: {
          enabled: false,
          serverUrl: "http://127.0.0.1:1000",
          sharedFolders: ["/tmp/averqel-demo"],
          allowFileWrite: false,
          clipboardEnabled: false,
          screenshotEnabled: false,
          allowedApps: [] as string[],
        },
      };
      (window as unknown as { electron: unknown }).electron = {
        bridge: {
          getStatus: async () => state,
          updateConfig: async (patch: Record<string, unknown>) => {
            state = { ...state, config: { ...state.config, ...patch } };
            return state;
          },
          addSharedFolder: async () => state,
          connect: async () => {
            state = { ...state, connected: true, connectionId: "e2e-conn" };
            return state;
          },
          disconnect: async () => {
            state = { ...state, connected: false, connectionId: null };
            return state;
          },
          onStatusChange: () => () => undefined,
        },
      };
    });

    await authenticatedPage.goto("/dashboard/settings/desktop-bridge");
    await expect(authenticatedPage.getByText("Status: Disconnected")).toBeVisible();
    await expect(authenticatedPage.getByText("/tmp/averqel-demo")).toBeVisible();

    await authenticatedPage.getByRole("button", { name: "Connect Bridge" }).click();
    await expect(authenticatedPage.getByText("Status: Connected")).toBeVisible();
  });
});
