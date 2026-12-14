import { fireEvent, render, screen } from "@testing-library/react";

import Avatar from "@/components/profile/Avatar";

describe("Avatar", () => {
  it("shows the profile photo without a colored tile, shadow, or green ring", () => {
    const { container } = render(
      <Avatar
        avatar="data:image/png;base64,dGVzdA=="
        displayName="AverQel User"
        className="h-10 w-10 rounded-xl"
      />,
    );

    const avatarImage = container.querySelector("img");
    const avatarShell = container.querySelector("span");

    expect(avatarImage).toHaveAttribute("src", "data:image/png;base64,dGVzdA==");
    expect(avatarShell).toHaveClass("overflow-hidden", "text-foreground");
    expect(avatarShell).not.toHaveClass("bg-gradient-to-br", "shadow-sm", "ring-1");
  });

  it("keeps the initials fallback visible without adding a background", () => {
    render(<Avatar displayName="AverQel User" />);

    expect(screen.getByText("AU")).toHaveClass("text-[0.72em]");
    expect(screen.getByText("AU").parentElement).not.toHaveClass("bg-gradient-to-br");
  });

  it("falls back to initials if the profile photo fails to load", () => {
    const { container } = render(
      <Avatar avatar="https://example.test/avatar.png" displayName="AverQel User" />,
    );

    fireEvent.error(container.querySelector("img")!);

    expect(screen.getByText("AU")).toBeInTheDocument();
    expect(screen.getByText("AU").parentElement).not.toHaveClass("bg-gradient-to-br", "ring-1");
  });
});
