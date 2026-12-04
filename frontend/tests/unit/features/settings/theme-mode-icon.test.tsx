import { cleanup, render } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import ThemeModeIcon from "@/components/layout/ThemeModeIcon";

afterEach(cleanup);

describe("ThemeModeIcon", () => {
  it("keeps the outgoing icon mounted while the incoming theme icon appears", () => {
    const { container, rerender } = render(<ThemeModeIcon theme="dark" />);

    expect(container.querySelectorAll("svg")).toHaveLength(1);

    rerender(<ThemeModeIcon theme="light" />);

    expect(container.querySelectorAll("svg")).toHaveLength(2);
  });
});
