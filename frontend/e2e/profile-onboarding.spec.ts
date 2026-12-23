import { expect, test } from "./fixtures";

test.describe.configure({ timeout: 120_000 });

test("first-run welcome saves identity and appearance before entering the workspace", async ({
  authenticatedPage,
}) => {
  let profile = {
    user_id: "e2e-local-user",
    tenant_id: "e2e-local-tenant",
    collection_code: "E2E",
    email: "e2e@example.org",
    display_name: null as string | null,
    avatar: null as string | null,
    roles: ["user"],
    status: "active",
    created_at: new Date().toISOString(),
    last_login_at: null,
    totp_enabled: false,
    onboarding_completed: false,
  };

  await authenticatedPage.route("**/api/v1/auth/profile", async (route) => {
    if (route.request().method() === "PUT") {
      const update = route.request().postDataJSON() as Partial<typeof profile>;
      profile = { ...profile, ...update };
    }
    await route.fulfill({ json: profile });
  });

  await authenticatedPage.goto("/dashboard/settings/profile");
  const welcomeDialog = authenticatedPage.locator('[aria-labelledby="welcome-flow-title"]');
  await expect(welcomeDialog).toBeVisible();
  await expect(welcomeDialog.getByRole("heading", { name: /Welcome to AverQel/ })).toBeVisible();

  await welcomeDialog.getByRole("button", { name: "Continue" }).click();
  await expect(welcomeDialog.getByRole("heading", { name: /Your work/ })).toBeVisible();
  await welcomeDialog.getByRole("button", { name: "Continue" }).click();
  await expect(
    welcomeDialog.getByRole("heading", { name: "Make it feel like yours" }),
  ).toBeVisible();

  await welcomeDialog.getByLabel("Display name").fill("Ravi Singh");
  await welcomeDialog.getByRole("button", { name: "Orbit avatar" }).click();
  await welcomeDialog.getByRole("button", { name: "Light" }).click();
  await expect
    .poll(() => authenticatedPage.evaluate(() => localStorage.getItem("averqel-theme")))
    .toBe("light");
  await expect(welcomeDialog).toHaveCSS("background-color", "rgb(244, 239, 228)");
  await welcomeDialog.getByRole("button", { name: "Save and continue" }).click();

  await expect(
    welcomeDialog.getByRole("heading", { name: "Connect the AI you want to use" }),
  ).toBeVisible();
  await welcomeDialog.getByRole("button", { name: "Skip setup" }).click();
  await expect(welcomeDialog).toHaveCount(0);

  expect(profile.display_name).toBe("Ravi Singh");
  expect(profile.avatar).toMatch(/^data:image\/svg\+xml/);
  expect(profile.onboarding_completed).toBe(true);

  const accountMenuButton = authenticatedPage.getByRole("button", {
    name: "Account menu for Ravi Singh",
  });
  const dashboardHeader = authenticatedPage.locator("header").filter({ has: accountMenuButton });
  const headerBeforeOpen = await dashboardHeader.boundingBox();
  expect(headerBeforeOpen).not.toBeNull();

  await accountMenuButton.click();
  const accountDialog = authenticatedPage.getByRole("dialog", { name: "Account information" });
  await expect(accountDialog).toContainText("e2e@example.org");
  await expect(accountDialog).toContainText("User");
  await expect(accountDialog).toContainText("Not enabled");
  await expect(accountDialog.getByRole("link", { name: /Profile/ })).toBeVisible();
  const headerAfterOpen = await dashboardHeader.boundingBox();
  expect(headerAfterOpen?.height).toBe(headerBeforeOpen?.height);
});

test("light-theme welcome card keeps WCAG contrast without cyan bleed and preserves dark mode", async ({
  authenticatedPage,
}) => {
  await authenticatedPage.addInitScript(() => {
    window.localStorage.setItem("averqel-theme", "light");
  });

  await authenticatedPage.route("**/api/v1/auth/profile", async (route) => {
    await route.fulfill({
      json: {
        user_id: "e2e-local-user",
        tenant_id: "e2e-local-tenant",
        collection_code: "E2E",
        email: "e2e@example.org",
        display_name: "Ravin",
        avatar: null,
        roles: ["user"],
        status: "active",
        created_at: new Date().toISOString(),
        last_login_at: null,
        totp_enabled: false,
        onboarding_completed: false,
      },
    });
  });

  await authenticatedPage.route("**/api/v1/providers/catalog/supported-types", async (route) => {
    await route.fulfill({
      json: {
        items: [
          {
            provider_type: "openai",
            display_name: "OpenAI API",
            auth_modes: ["api_key", "codex_desktop"],
            supports_chat: true,
            supports_embeddings: true,
            supports_reranking: false,
            supports_web_search: false,
            supports_model_listing: true,
            supports_model_install: false,
            supports_account_linking: false,
            is_local: false,
          },
          {
            provider_type: "ollama",
            display_name: "Ollama",
            auth_modes: ["local_no_key"],
            supports_chat: true,
            supports_embeddings: true,
            supports_reranking: false,
            supports_web_search: false,
            supports_model_listing: true,
            supports_model_install: true,
            supports_account_linking: false,
            is_local: true,
          },
        ],
      },
    });
  });

  const measureContrast = async (selector: string) =>
    authenticatedPage.evaluate((sel) => {
      const el = document.querySelector(sel) as HTMLElement | null;
      if (!el) throw new Error(`Missing element: ${sel}`);

      const parseRgba = (raw: string): [number, number, number, number] => {
        const srgb = raw.match(
          /color\(srgb\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)(?:\s*\/\s*([\d.]+))?\)/,
        );
        if (srgb) {
          return [
            Number(srgb[1]) * 255,
            Number(srgb[2]) * 255,
            Number(srgb[3]) * 255,
            srgb[4] !== undefined ? Number(srgb[4]) : 1,
          ];
        }
        const match = raw.match(/rgba?\(([^)]+)\)/);
        if (!match) throw new Error(`Unexpected CSS color: ${raw}`);
        const parts = match[1]
          .split(/[\s,/]+/)
          .filter(Boolean)
          .map(Number);
        return [parts[0], parts[1], parts[2], parts[3] ?? 1];
      };

      const composite = (
        fg: [number, number, number, number],
        bg: [number, number, number],
      ): [number, number, number] => [
        fg[0] * fg[3] + bg[0] * (1 - fg[3]),
        fg[1] * fg[3] + bg[1] * (1 - fg[3]),
        fg[2] * fg[3] + bg[2] * (1 - fg[3]),
      ];

      const ancestors: HTMLElement[] = [];
      let cur: HTMLElement | null = el;
      while (cur) {
        ancestors.unshift(cur);
        cur = cur.parentElement;
      }
      let effectiveBg: [number, number, number] = [255, 255, 255];
      for (const node of ancestors) {
        effectiveBg = composite(parseRgba(getComputedStyle(node).backgroundColor), effectiveBg);
      }
      const fgRgba = parseRgba(getComputedStyle(el).color);
      const effectiveFg = composite(fgRgba, effectiveBg);

      const lum = ([r, g, b]: [number, number, number]) => {
        const [lr, lg, lb] = [r, g, b].map((c) => {
          const s = c / 255;
          return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
        });
        return 0.2126 * lr + 0.7152 * lg + 0.0722 * lb;
      };
      const [l1, l2] = [lum(effectiveFg), lum(effectiveBg)].sort((a, b) => b - a);
      return {
        ratio: (l1 + 0.05) / (l2 + 0.05),
        color: getComputedStyle(el).color,
        backgroundColor: getComputedStyle(el).backgroundColor,
      };
    }, selector);

  await authenticatedPage.goto("/dashboard/settings/profile");
  await expect(authenticatedPage.locator("html")).not.toHaveClass(/\bdark\b/);

  const welcomeDialog = authenticatedPage.locator('[aria-labelledby="welcome-flow-title"]');
  await expect(welcomeDialog).toBeVisible();

  const primaryRgb = await authenticatedPage.evaluate(() => {
    const probe = document.createElement("span");
    probe.style.color = "hsl(var(--primary))";
    document.body.append(probe);
    const color = getComputedStyle(probe).color;
    probe.remove();
    return color;
  });

  const badge = await measureContrast(".welcome-flow-badge");
  expect(badge.ratio).toBeGreaterThanOrEqual(4.5);

  const activeBarBg = await authenticatedPage
    .locator(".welcome-step-active")
    .first()
    .evaluate((el) => getComputedStyle(el).backgroundColor);
  expect(activeBarBg).toBe(primaryRgb);
  expect(activeBarBg).not.toBe("rgb(94, 234, 212)");

  const continueBtn = await measureContrast("footer .welcome-primary-btn");
  expect(continueBtn.ratio).toBeGreaterThanOrEqual(4.5);
  expect(continueBtn.backgroundColor).toBe(primaryRgb);
  expect(continueBtn.color).toBe("rgb(255, 255, 255)");

  await welcomeDialog.getByRole("button", { name: "Continue" }).click();
  await expect(welcomeDialog.getByRole("heading", { name: /Your work/ })).toBeVisible();
  const betaBanner = await measureContrast(".welcome-warning-banner");
  expect(betaBanner.ratio).toBeGreaterThanOrEqual(4.5);

  await welcomeDialog.getByRole("button", { name: "Continue" }).click();
  await expect(
    welcomeDialog.getByRole("heading", { name: "Make it feel like yours" }),
  ).toBeVisible();
  const selectedLightBtn = await measureContrast(
    'aside button[aria-pressed="true"].welcome-choice-selected',
  );
  expect(selectedLightBtn.ratio).toBeGreaterThanOrEqual(4.5);
  expect(selectedLightBtn.color).toBe("rgb(21, 88, 61)");

  await authenticatedPage.route("**/api/v1/auth/profile", async (route) => {
    await route.fulfill({ json: { display_name: "Ravin", avatar: null } });
  });
  await welcomeDialog.getByRole("button", { name: "Save and continue" }).click();
  await expect(
    welcomeDialog.getByRole("heading", { name: "Connect the AI you want to use" }),
  ).toBeVisible();

  const methodTab = await measureContrast(
    '[aria-label="AI connection method"] button[aria-pressed="true"]',
  );
  expect(methodTab.ratio).toBeGreaterThanOrEqual(4.5);
  expect(methodTab.color).toBe("rgb(21, 88, 61)");

  await welcomeDialog.getByRole("button", { name: /^Provider/i }).click();
  const selectedProvider = await measureContrast(
    '.welcome-provider-menu [role="option"][aria-selected="true"]',
  );
  expect(selectedProvider.ratio).toBeGreaterThanOrEqual(4.5);
  expect(selectedProvider.color).toBe("rgb(21, 88, 61)");

  const disabledSaveConnection = await measureContrast(
    ".welcome-flow-dialog .welcome-primary-btn[disabled]",
  );
  expect(disabledSaveConnection.ratio).toBeGreaterThanOrEqual(4.5);
  expect(disabledSaveConnection.backgroundColor).not.toBe("rgb(94, 234, 212)");

  const startBtn = await measureContrast("footer .welcome-primary-btn");
  expect(startBtn.ratio).toBeGreaterThanOrEqual(4.5);
  expect(startBtn.backgroundColor).toBe(primaryRgb);
  expect(startBtn.color).toBe("rgb(255, 255, 255)");

  await authenticatedPage.evaluate(() => {
    document.documentElement.classList.add("dark");
  });
  await expect(authenticatedPage.locator(".welcome-step-active").first()).toHaveCSS(
    "background-color",
    "rgb(94, 234, 212)",
  );
  await expect(authenticatedPage.locator("footer .welcome-primary-btn")).toHaveCSS(
    "background-color",
    "rgb(94, 234, 212)",
  );
  await expect(authenticatedPage.locator("footer .welcome-primary-btn")).toHaveCSS(
    "color",
    "rgb(2, 6, 23)",
  );
  await expect(
    authenticatedPage.locator('.welcome-provider-menu [role="option"][aria-selected="true"]'),
  ).toHaveCSS("color", "rgb(204, 251, 241)");
});
