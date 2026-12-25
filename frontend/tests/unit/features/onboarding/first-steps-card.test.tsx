import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { FirstStepsCard } from "@/components/onboarding/FirstStepsCard";

const sampleChecklist = {
  completed_count: 2,
  total_count: 5,
  progress_percent: 40,
  all_completed: false,
  steps: [
    {
      key: "quiet_hours",
      title: "Review Quiet Hours",
      description: "Customize your local quiet window.",
      href: "/dashboard/settings/notifications",
      completed: true,
    },
    {
      key: "connect_mcp",
      title: "Connect a Mail or Calendar app",
      description: "Unlocks zero-config workflows.",
      href: "/dashboard/mcp",
      completed: false,
    },
  ],
};

beforeEach(() => {
  window.localStorage.clear();
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe("FirstStepsCard", () => {
  it("renders checklist progress and persists dismissal", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => ({
        ok: true,
        json: async () => sampleChecklist,
      })),
    );

    render(<FirstStepsCard />);

    expect(await screen.findByText("First steps (2/5)")).toBeInTheDocument();
    expect(screen.getByText("Review Quiet Hours")).toBeInTheDocument();
    expect(screen.getByText("Connect a Mail or Calendar app")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Dismiss first steps checklist" }));
    await waitFor(() => {
      expect(screen.queryByText("First steps (2/5)")).not.toBeInTheDocument();
    });
    expect(window.localStorage.getItem("averqel_first_steps_dismissed")).toBe("1");
  });

  it("hides itself when all steps are completed", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => ({
        ok: true,
        json: async () => ({
          ...sampleChecklist,
          completed_count: 5,
          progress_percent: 100,
          all_completed: true,
        }),
      })),
    );

    const { container } = render(<FirstStepsCard />);
    await waitFor(() => {
      expect(fetch).toHaveBeenCalledTimes(1);
    });
    expect(container).toBeEmptyDOMElement();
  });
});
