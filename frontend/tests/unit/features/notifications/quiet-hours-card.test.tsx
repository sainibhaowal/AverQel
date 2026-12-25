import { fireEvent, render, screen } from "@testing-library/react";
import { vi } from "vitest";

import { QuietHoursCard } from "@/components/settings/quiet-hours";

describe("QuietHoursCard", () => {
  it("renders default 22:00 - 08:00 window and toggles quiet hours off", () => {
    const onChange = vi.fn();
    render(
      <QuietHoursCard
        value={{
          enabled: true,
          start_hour: 22,
          end_hour: 8,
          urgent_breakthrough: true,
          timezone: "UTC",
        }}
        onChange={onChange}
      />,
    );

    expect(screen.getByText("Quiet hours")).toBeInTheDocument();
    expect(screen.getByText("22:00 – 08:00")).toBeInTheDocument();
    expect(screen.getByText("10 hours")).toBeInTheDocument();
    expect(screen.getByLabelText("Quiet hours time zone")).toHaveValue("UTC");

    const masterSwitch = screen.getByRole("switch", { name: "Enable quiet hours" });
    expect(masterSwitch).toHaveAttribute("aria-checked", "true");
    fireEvent.click(masterSwitch);
    expect(onChange).toHaveBeenCalledWith({ enabled: false });
  });

  it("toggles urgent break-through and updates timezone", () => {
    const onChange = vi.fn();
    render(
      <QuietHoursCard
        value={{
          enabled: true,
          start_hour: 22,
          end_hour: 8,
          urgent_breakthrough: true,
          timezone: "UTC",
        }}
        onChange={onChange}
      />,
    );

    fireEvent.click(
      screen.getByRole("switch", { name: "Allow urgent alerts to break through" }),
    );
    expect(onChange).toHaveBeenCalledWith({ urgent_breakthrough: false });

    fireEvent.change(screen.getByLabelText("Quiet hours time zone"), {
      target: { value: "Europe/Berlin" },
    });
    expect(onChange).toHaveBeenCalledWith({ timezone: "Europe/Berlin" });
  });

  it("shows Off status and disables urgent break-through switch when disabled", () => {
    render(
      <QuietHoursCard
        value={{
          enabled: false,
          start_hour: 22,
          end_hour: 8,
          urgent_breakthrough: true,
          timezone: "UTC",
        }}
        onChange={vi.fn()}
      />,
    );

    expect(screen.getByText("Off")).toBeInTheDocument();
    expect(screen.getByText("Disabled")).toBeInTheDocument();
    expect(
      screen.getByRole("switch", { name: "Allow urgent alerts to break through" }),
    ).toBeDisabled();
  });
});
