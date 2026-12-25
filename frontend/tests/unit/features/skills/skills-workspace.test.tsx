import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { vi } from "vitest";

import { SkillsWorkspace } from "@/components/skills";

const listMock = vi.fn();
const updateMock = vi.fn();
const getMock = vi.fn();
const removeMock = vi.fn();

vi.mock("@/lib/api/skills-api", () => ({
  skillsApi: {
    list: (...args: unknown[]) => listMock(...args),
    update: (...args: unknown[]) => updateMock(...args),
    get: (...args: unknown[]) => getMock(...args),
    remove: (...args: unknown[]) => removeMock(...args),
    create: vi.fn(),
    installFromGitHub: vi.fn(),
  },
}));

const sampleSkills = [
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
  },
  {
    slug: "weekly-exec",
    name: "Weekly Exec Summary",
    description: "Friday leadership note.",
    category: "productivity",
    tags: ["exec"],
    version: "1.0.0",
    source: "custom",
    source_url: null,
    enabled: false,
    is_builtin: false,
    updated_at: null,
  },
];

describe("SkillsWorkspace", () => {
  beforeEach(() => {
    listMock.mockReset();
    updateMock.mockReset();
    getMock.mockReset();
    removeMock.mockReset();
  });

  it("renders skills, filters by search, and toggles enabled state", async () => {
    listMock.mockResolvedValue({ items: sampleSkills, total: 2, enabled_count: 1 });
    updateMock.mockResolvedValue({ ...sampleSkills[0], enabled: false });

    render(<SkillsWorkspace />);
    expect(await screen.findByText("Create PDF Report")).toBeInTheDocument();
    expect(screen.getByText("Weekly Exec Summary")).toBeInTheDocument();
    expect(screen.getByText("1 / 2 enabled")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("switch", { name: "Enable Create PDF Report" }));
    await waitFor(() =>
      expect(updateMock).toHaveBeenCalledWith("create-pdf", { enabled: false }),
    );
    expect(await screen.findByText("0 / 2 enabled")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Search skills"), {
      target: { value: "exec" },
    });
    expect(screen.queryByText("Create PDF Report")).not.toBeInTheDocument();
    expect(screen.getByText("Weekly Exec Summary")).toBeInTheDocument();
  });

  it("opens SKILL.md detail drawer when clicking View SKILL.md", async () => {
    listMock.mockResolvedValue({ items: [sampleSkills[0]], total: 1, enabled_count: 1 });
    getMock.mockResolvedValue({
      ...sampleSkills[0],
      body: "# Create PDF Report",
      content_md: "---\nname: Create PDF Report\n---\n\n# Create PDF Report\n",
    });

    render(<SkillsWorkspace />);
    await screen.findByText("Create PDF Report");
    fireEvent.click(screen.getByRole("button", { name: "View SKILL.md" }));
    expect(await screen.findByRole("dialog", { name: "Create PDF Report details" })).toBeInTheDocument();
    expect(screen.getByText(/# Create PDF Report/)).toBeInTheDocument();
  });
});
