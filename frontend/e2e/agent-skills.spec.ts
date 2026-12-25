import { expect, test } from "./fixtures";

type MockSkill = {
  slug: string;
  name: string;
  description: string;
  category: string;
  tags: string[];
  version: string;
  source: "builtin" | "custom" | "github";
  source_url: string | null;
  enabled: boolean;
  is_builtin: boolean;
  updated_at: string | null;
  body: string;
  content_md: string;
};

test.describe("agent skills workspace", () => {
  test.describe.configure({ timeout: 120_000 });

  test("browses, toggles, inspects SKILL.md, creates, and deletes a custom skill", async ({
    authenticatedPage,
  }) => {
    const skills: MockSkill[] = [
      {
        slug: "create-pdf",
        name: "Create PDF Report",
        description: "Build clean print-ready PDFs.",
        category: "documents",
        tags: ["pdf", "report"],
        version: "1.0.0",
        source: "builtin",
        source_url: null,
        enabled: true,
        is_builtin: true,
        updated_at: null,
        body: "# Create PDF Report\n\nStructure cleanly.",
        content_md: "---\nname: Create PDF Report\n---\n\n# Create PDF Report\n\nStructure cleanly.\n",
      },
    ];

    await authenticatedPage.route("**/api/v1/skills", async (route) => {
      const method = route.request().method();
      if (method === "GET") {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            items: skills,
            total: skills.length,
            enabled_count: skills.filter((s) => s.enabled).length,
          }),
        });
        return;
      }
      if (method === "POST") {
        const body = route.request().postDataJSON() as {
          name: string;
          description?: string;
          category?: string;
          body: string;
        };
        const created: MockSkill = {
          slug: "weekly-summary",
          name: body.name,
          description: body.description || body.name,
          category: body.category || "productivity",
          tags: [],
          version: "1.0.0",
          source: "custom",
          source_url: null,
          enabled: true,
          is_builtin: false,
          updated_at: new Date().toISOString(),
          body: body.body,
          content_md: `---\nname: ${body.name}\n---\n\n${body.body}\n`,
        };
        skills.push(created);
        await route.fulfill({
          status: 201,
          contentType: "application/json",
          body: JSON.stringify(created),
        });
        return;
      }
      await route.continue();
    });

    await authenticatedPage.route("**/api/v1/skills/*", async (route) => {
      const slug = new URL(route.request().url()).pathname.split("/").pop() || "";
      const method = route.request().method();
      const idx = skills.findIndex((s) => s.slug === slug);
      if (method === "GET" && idx !== -1) {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify(skills[idx]),
        });
        return;
      }
      if (method === "PATCH" && idx !== -1) {
        const body = route.request().postDataJSON() as { enabled?: boolean };
        if (typeof body.enabled === "boolean") skills[idx].enabled = body.enabled;
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify(skills[idx]),
        });
        return;
      }
      if (method === "DELETE" && idx !== -1) {
        skills.splice(idx, 1);
        await route.fulfill({ status: 204, body: "" });
        return;
      }
      await route.continue();
    });

    await authenticatedPage.goto("/dashboard/skills", { waitUntil: "domcontentloaded" });
    await expect(authenticatedPage.getByRole("heading", { name: "Agent Skills" })).toBeVisible();
    await expect(authenticatedPage.getByText("Create PDF Report")).toBeVisible();
    await expect(authenticatedPage.getByText("1 / 1 enabled")).toBeVisible();

    // Toggle built-in skill off
    await authenticatedPage.getByRole("switch", { name: "Enable Create PDF Report" }).click();
    await expect(authenticatedPage.getByText("0 / 1 enabled")).toBeVisible();

    // Inspect SKILL.md drawer
    await authenticatedPage.getByRole("button", { name: "View SKILL.md" }).click();
    await expect(
      authenticatedPage.getByRole("dialog", { name: "Create PDF Report details" }),
    ).toBeVisible();
    await authenticatedPage.getByRole("button", { name: "Close skill details" }).click();

    // Create a custom skill
    await authenticatedPage.getByRole("button", { name: "Add Skill" }).click();
    await authenticatedPage.getByPlaceholder("Skill name (e.g. Weekly Exec Summary)").fill("Weekly Summary");
    await authenticatedPage.getByPlaceholder("Short description").fill("Concise Friday note.");
    await authenticatedPage
      .getByPlaceholder("Markdown instructions executed when this skill matches a task…")
      .fill("# Weekly Summary\n\n- Wins\n- Risks");
    await authenticatedPage.getByRole("button", { name: "Create skill" }).click();

    await expect(authenticatedPage.getByText("Weekly Summary")).toBeVisible();
    await expect(authenticatedPage.getByText("1 / 2 enabled")).toBeVisible();

    // Delete the custom skill
    await authenticatedPage.getByRole("button", { name: "Delete Weekly Summary" }).click();
    await expect(authenticatedPage.getByText("Weekly Summary")).toBeHidden();
  });
});
