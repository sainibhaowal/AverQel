import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { VoiceAssistantProvider } from "@/providers/VoiceAssistantContext";
import AevoraPage from "@/app/dashboard/aevora/page";

const listProvidersMock = vi.fn();
const listProviderModelsMock = vi.fn();
const listSessionsMock = vi.fn();

vi.mock("@/lib/api/providers-api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api/providers-api")>();
  return {
    ...actual,
    listProviders: (...args: unknown[]) => listProvidersMock(...args),
    listProviderModels: (...args: unknown[]) => listProviderModelsMock(...args),
  };
});

vi.mock("@/app/dashboard/aevora/_lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/app/dashboard/aevora/_lib/api")>();
  return {
    ...actual,
    listAevoraSessions: (...args: unknown[]) => listSessionsMock(...args),
  };
});

vi.mock("@/app/dashboard/aevora/_components/OrbView", () => ({
  default: () => <div data-testid="voice-orb" />,
}));

vi.mock("@/app/dashboard/aevora/_components/Workspace", () => ({
  default: () => null,
}));

vi.mock("@/app/dashboard/aevora/_components/Sessions", () => ({
  default: () => null,
}));

function makeProvider(id: string, displayName: string, providerType: string) {
  return {
    id,
    tenant_id: "tenant-1",
    workspace_id: null,
    provider_type: providerType,
    display_name: displayName,
    api_base_url: null,
    auth_mode: "api_key",
    enabled: true,
    is_local: false,
    supports_chat: false,
    supports_embeddings: false,
    supports_voice: true,
    supports_model_listing: true,
    supports_model_install: false,
    default_chat_model: null,
    default_embedding_model: null,
    timeout_seconds: 30,
    priority: 100,
    metadata_json: { supports_voice: true },
    created_at: "2026-12-01T00:00:00Z",
    updated_at: "2026-12-01T00:00:00Z",
    secrets: [],
    latest_health: null,
  };
}

function makeModel(providerId: string, modelName: string) {
  return {
    id: `${providerId}-${modelName}`,
    provider_config_id: providerId,
    model_name: modelName,
    model_kind: "voice",
    display_name: modelName,
    context_window: null,
    capabilities_json: {},
    is_available: true,
    last_seen_at: "2026-12-01T00:00:00Z",
  };
}

describe("Aevora voice model picker", () => {
  it("lists providers as collapsible groups inside the model picker", async () => {
    window.localStorage.clear();
    listProvidersMock.mockResolvedValue([
      makeProvider("gemini-1", "Google Gemini Live", "gemini_live"),
      makeProvider("cartesia-1", "Cartesia Voice", "cartesia"),
    ]);
    listProviderModelsMock.mockImplementation(async (providerId: string) =>
      providerId === "gemini-1"
        ? [makeModel(providerId, "gemini-live")]
        : [makeModel(providerId, "sonic-3"), makeModel(providerId, "sonic-3-pro")],
    );
    listSessionsMock.mockResolvedValue([
      {
        session_id: "session-1",
        title: "Aevora Voice Session",
        pinned: false,
        provider_id: "gemini-1",
        model: "gemini-live",
        created_at: "2026-12-01T00:00:00Z",
        updated_at: "2026-12-01T00:00:00Z",
        messages: [],
      },
    ]);

    render(
      <VoiceAssistantProvider>
        <AevoraPage />
      </VoiceAssistantProvider>,
    );

    expect(document.querySelector(".scrollbar-hide.overflow-y-auto")).toBeInTheDocument();
    const pickerButton = await screen.findByRole("button", { name: "Select voice model" });
    fireEvent.click(pickerButton);

    await waitFor(() =>
      expect(screen.getByRole("button", { name: /^Google Gemini Live/ })).toBeVisible(),
    );
    const cartesiaProvider = await screen.findByRole("button", { name: /Cartesia Voice/ });
    await waitFor(() => expect(cartesiaProvider).toBeVisible());
    expect(screen.queryByRole("combobox", { name: "Select voice provider" })).toBeNull();
    expect(screen.getByRole("dialog", { name: "Select voice model" })).toContainElement(
      cartesiaProvider,
    );

    fireEvent.click(cartesiaProvider);
    const cartesiaModel = await screen.findByRole("button", { name: "sonic-3-pro" });
    await waitFor(() => expect(cartesiaModel).toBeVisible());
    fireEvent.click(cartesiaModel);

    await waitFor(() => {
      expect(screen.queryByRole("dialog", { name: "Select voice model" })).toBeNull();
      expect(screen.getByRole("button", { name: "Select voice model" })).toHaveTextContent(
        "sonic-3-pro",
      );
    });
    expect(
      screen.getByRole("button", { name: "Selected voice model is speech output only" }),
    ).toBeDisabled();

    // Collapse composer to the ^ pill and expand it back with ArrowUp
    fireEvent.click(screen.getByRole("button", { name: "Hide composer" }));
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Show composer" })).toBeInTheDocument();
    });
    fireEvent.keyDown(window, { key: "ArrowUp" });
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Hide composer" })).toBeInTheDocument();
    });
  });
});
