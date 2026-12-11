import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import {
  COLOR_PRESETS,
  GRID_CONFIGS,
  WaveSpinner,
  type GridPattern,
} from "@/components/ui/wave-spinner";

describe("WaveSpinner", () => {
  it("renders the expected dot count for every grid pattern", () => {
    (Object.keys(GRID_CONFIGS) as GridPattern[]).forEach((pattern) => {
      const { container, unmount } = render(
        <WaveSpinner pattern={pattern} aria-label={`Loading ${pattern}`} />,
      );
      const status = screen.getByRole("status", { name: `Loading ${pattern}` });
      expect(status).toHaveAttribute("data-wave-pattern", pattern);
      expect(container.querySelectorAll("[data-wave-dot='true']")).toHaveLength(
        GRID_CONFIGS[pattern].count,
      );
      unmount();
    });
  });

  it("supports preset colors, custom gradients, dot shapes, and animations", () => {
    const { container } = render(
      <WaveSpinner
        color="linear-gradient(45deg, #00bbff, #a855f7)"
        pattern="circle"
        animation="spiral"
        dotShape="circle"
        duration={1.2}
        size="lg"
      />,
    );

    const status = screen.getByRole("status", { name: "Loading" });
    expect(status).toHaveAttribute("data-wave-animation", "spiral");
    const dots = container.querySelectorAll("[data-wave-dot='true']");
    expect(dots).toHaveLength(8);
    expect(dots[0]).toHaveStyle({ borderRadius: "50%" });
    expect(COLOR_PRESETS.primary).toBe("#00bbff");
  });
});
