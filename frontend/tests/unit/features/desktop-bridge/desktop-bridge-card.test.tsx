import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { DesktopBridgeCard, type BridgeStatusSnapshot } from "@/components/settings/desktop-bridge";

const baseSnapshot: BridgeStatusSnapshot = {
  connected: false,
  connectionId: null,
  lastError: null,
  config: {
    enabled: false,
    serverUrl: "http://127.0.0.1:1000",
    sharedFolders: ["/home/user/docs"],
    allowFileWrite: false,
    clipboardEnabled: false,
    screenshotEnabled: false,
    allowedApps: [],
  },
};

afterEach(() => {
  delete (window as unknown as { electron?: unknown }).electron;
});

describe("DesktopBridgeCard", () => {
  it("renders a web-browser notice when window.electron.bridge is unavailable", () => {
    render(<DesktopBridgeCard />);
    expect(screen.getByText("Available in AverQel Desktop")).toBeInTheDocument();
  });

  it("renders controls inside Electron, toggles clipboard, adds folder, and connects", async () => {
    let current: BridgeStatusSnapshot = structuredClone(baseSnapshot);
    const updateConfig = vi.fn(async (patch: Partial<BridgeStatusSnapshot["config"]>) => {
      current = { ...current, config: { ...current.config, ...patch } };
      return current;
    });
    const addSharedFolder = vi.fn(async () => {
      current = {
        ...current,
        config: {
          ...current.config,
          sharedFolders: [...current.config.sharedFolders, "/home/user/notes"],
        },
      };
      return current;
    });
    const connect = vi.fn(async () => {
      current = { ...current, connected: true, connectionId: "conn-1" };
      return current;
    });
    const disconnect = vi.fn(async () => {
      current = { ...current, connected: false, connectionId: null };
      return current;
    });

    (window as unknown as { electron?: unknown }).electron = {
      bridge: {
        getStatus: vi.fn(async () => current),
        updateConfig,
        addSharedFolder,
        connect,
        disconnect,
        onStatusChange: vi.fn(() => () => undefined),
      },
    };

    render(<DesktopBridgeCard />);

    expect(await screen.findByText("Status: Disconnected")).toBeInTheDocument();
    expect(screen.getByText("/home/user/docs")).toBeInTheDocument();

    fireEvent.click(screen.getByLabelText(/Allow clipboard access/i));
    await waitFor(() => {
      expect(updateConfig).toHaveBeenCalledWith({ clipboardEnabled: true });
    });

    fireEvent.click(screen.getByRole("button", { name: /Add folder/i }));
    await waitFor(() => {
      expect(addSharedFolder).toHaveBeenCalledTimes(1);
    });
    expect(await screen.findByText("/home/user/notes")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Connect Bridge" }));
    await waitFor(() => {
      expect(connect).toHaveBeenCalledTimes(1);
    });
    expect(await screen.findByText("Status: Connected")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Disconnect" }));
    await waitFor(() => {
      expect(disconnect).toHaveBeenCalledTimes(1);
    });
    expect(await screen.findByText("Status: Disconnected")).toBeInTheDocument();
  });
});
