import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import WidgetPreview from "@/components/markdown/WidgetPreview";

describe("widget preview mode switch", () => {
  it("slides the active segment between preview and code without changing button behavior", () => {
    render(<WidgetPreview source="<button>Interactive</button>" testId="widget" />);

    const switcher = screen.getByTestId("widget-mode-switch");
    const indicator = screen.getByTestId("widget-mode-indicator");
    const previewButton = screen.getByRole("button", { name: "Preview" });
    const codeButton = screen.getByRole("button", { name: "Code" });

    expect(switcher).toHaveAttribute("data-mode", "preview");
    expect(indicator).toHaveClass("translate-x-0", "motion-reduce:transition-none");
    expect(previewButton).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByTitle("Interactive Widget")).toHaveAttribute("sandbox", "allow-scripts");

    fireEvent.click(codeButton);

    expect(switcher).toHaveAttribute("data-mode", "code");
    expect(indicator).toHaveClass("translate-x-full");
    expect(codeButton).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByText("Interactive")).toBeInTheDocument();

    fireEvent.click(previewButton);

    expect(switcher).toHaveAttribute("data-mode", "preview");
    expect(indicator).toHaveClass("translate-x-0");
    expect(previewButton).toHaveAttribute("aria-pressed", "true");
  });
});
