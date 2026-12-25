import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import MCPConnectionPolicyPanel from "@/features/mcp/components/MCPConnectionPolicyPanel";
import { policy } from "@/tests/unit/fixtures/mcp-test-fixtures";

const { updateMCPPolicy } = vi.hoisted(() => ({ updateMCPPolicy: vi.fn() }));
vi.mock("@/lib/api/mcp-api", async () => ({
  ...(await vi.importActual("@/lib/api/mcp-api")),
  updateMCPPolicy,
}));

describe("MCPConnectionPolicyPanel", () => {
  beforeEach(() => {
    updateMCPPolicy.mockReset().mockResolvedValue(policy);
  });

  it("preserves conservative read-only and approval settings when saved", async () => {
    render(<MCPConnectionPolicyPanel serverId="server-1" policy={policy} />);
    fireEvent.click(screen.getByRole("button", { name: "Save policy" }));
    await waitFor(() =>
      expect(updateMCPPolicy).toHaveBeenCalledWith(
        "server-1",
        expect.objectContaining({
          read_only: true,
          risk_ceiling: "read",
          default_enabled: false,
        }),
      ),
    );
    expect(screen.getByText(/blocked or disabled tool is removed/i)).toBeInTheDocument();
  });

  it("applies the master permission to all tools by clearing individual overrides", async () => {
    render(<MCPConnectionPolicyPanel serverId="server-1" policy={policy} />);
    fireEvent.click(screen.getByRole("combobox", { name: "Master tool permission" }));
    fireEvent.click(screen.getByRole("option", { name: "always allow" }));
    fireEvent.click(screen.getByRole("button", { name: "Save policy" }));
    await waitFor(() =>
      expect(updateMCPPolicy).toHaveBeenCalledWith(
        "server-1",
        expect.objectContaining({ default_tool_mode: "always_allow", tool_modes: {} }),
      ),
    );
  });
});
