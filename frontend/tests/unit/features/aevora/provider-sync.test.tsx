import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { VoiceAssistantProvider, useVoiceAssistant } from "@/providers/VoiceAssistantContext";
import { PROVIDERS_CHANGED_EVENT } from "@/lib/api/providers-api";

const listProvidersMock = vi.fn();
const listProviderModelsMock = vi.fn();

vi.mock("@/lib/api/providers-api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api/providers-api")>();
  return {
    ...actual,
    listProviders: (...args: unknown[]) => listProvidersMock(...args),
    listProviderModels: (...args: unknown[]) => listProviderModelsMock(...args),
  };
});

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

function ProviderState() {
  const voice = useVoiceAssistant();
  return (
    <>
      <div data-testid="active-provider">{voice?.activeProvider?.display_name ?? "none"}</div>
      <select
        aria-label="Select voice provider"
        value={voice?.selectedProviderId ?? ""}
        onChange={(event) => voice?.setSelectedProviderId(event.target.value)}
      >
        {voice?.voiceProviders.map((provider) => (
          <option key={provider.id} value={provider.id}>
            {provider.display_name}
          </option>
        ))}
      </select>
      <div data-testid="model-loading">{String(voice?.loadingModels)}</div>
      <div data-testid="available-models">
        {voice?.availableModels.map((model) => model.model_name).join(",")}
      </div>
    </>
  );
}

describe("Aevora voice provider synchronization", () => {
  afterEach(() => {
    vi.clearAllMocks();
  });

  it("refreshes providers after a save event and loads models for the selected provider", async () => {
    const gemini = makeProvider("gemini-1", "Google Gemini Live", "gemini_live");
    const cartesia = makeProvider("cartesia-1", "Cartesia Voice", "cartesia");
    listProvidersMock.mockResolvedValueOnce([gemini]).mockResolvedValueOnce([gemini, cartesia]);
    listProviderModelsMock.mockImplementation(async (providerId: string) =>
      providerId === "gemini-1"
        ? [makeModel(providerId, "gemini-live")]
        : [makeModel(providerId, "sonic-3")],
    );

    render(
      <VoiceAssistantProvider>
        <ProviderState />
      </VoiceAssistantProvider>,
    );

    await screen.findByRole("option", { name: "Google Gemini Live" });
    await waitFor(() =>
      expect(screen.getByTestId("available-models")).toHaveTextContent("gemini-live"),
    );

    await act(async () => {
      window.dispatchEvent(
        new CustomEvent(PROVIDERS_CHANGED_EVENT, { detail: { providerId: "cartesia-1" } }),
      );
    });

    const providerSelect = screen.getByRole("combobox", { name: "Select voice provider" });
    await screen.findByRole("option", { name: "Cartesia Voice" });
    fireEvent.change(providerSelect, { target: { value: "cartesia-1" } });

    await waitFor(() => {
      expect(screen.getByTestId("active-provider")).toHaveTextContent("Cartesia Voice");
      expect(screen.getByTestId("available-models")).toHaveTextContent("sonic-3");
      expect(screen.getByTestId("available-models")).not.toHaveTextContent("gemini-live");
      expect(listProviderModelsMock).toHaveBeenCalledWith("cartesia-1");
    });
  });

  it("keeps the previous provider list when a refresh request fails", async () => {
    listProvidersMock
      .mockResolvedValueOnce([makeProvider("gemini-1", "Google Gemini Live", "gemini_live")])
      .mockRejectedValueOnce(new Error("temporary network issue"));
    listProviderModelsMock.mockResolvedValue([makeModel("gemini-1", "gemini-live")]);

    render(
      <VoiceAssistantProvider>
        <ProviderState />
      </VoiceAssistantProvider>,
    );
    await screen.findByRole("option", { name: "Google Gemini Live" });

    await act(async () => {
      window.dispatchEvent(new CustomEvent(PROVIDERS_CHANGED_EVENT));
    });

    await waitFor(() =>
      expect(screen.getByRole("option", { name: "Google Gemini Live" })).toBeInTheDocument(),
    );
  });

  it("ignores a slow model response from the provider that is no longer selected", async () => {
    const gemini = makeProvider("gemini-1", "Google Gemini Live", "gemini_live");
    const cartesia = makeProvider("cartesia-1", "Cartesia Voice", "cartesia");
    let resolveGeminiModels!: (models: ReturnType<typeof makeModel>[]) => void;
    listProvidersMock.mockResolvedValueOnce([gemini, cartesia]);
    listProviderModelsMock.mockImplementation((providerId: string) => {
      if (providerId === "gemini-1") {
        return new Promise((resolve) => {
          resolveGeminiModels = resolve;
        });
      }
      return Promise.resolve([makeModel(providerId, "sonic-3")]);
    });

    render(
      <VoiceAssistantProvider>
        <ProviderState />
      </VoiceAssistantProvider>,
    );
    const providerSelect = await screen.findByRole("combobox", { name: "Select voice provider" });
    await waitFor(() => expect(listProviderModelsMock).toHaveBeenCalledWith("gemini-1"));

    fireEvent.change(providerSelect, { target: { value: "cartesia-1" } });
    await waitFor(() =>
      expect(screen.getByTestId("available-models")).toHaveTextContent("sonic-3"),
    );

    await act(async () => {
      resolveGeminiModels([makeModel("gemini-1", "gemini-live")]);
    });

    expect(screen.getByTestId("active-provider")).toHaveTextContent("Cartesia Voice");
    expect(screen.getByTestId("available-models")).toHaveTextContent("sonic-3");
    expect(screen.getByTestId("available-models")).not.toHaveTextContent("gemini-live");
  });
});
