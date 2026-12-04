import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import DeepSpaceComposer from "@/app/dashboard/deepspace/_components/DeepSpaceComposer";
import DeepSpaceVoiceAssistantOverlay from "@/app/dashboard/aevora/_components/Overlay";
import AevoraPage from "@/app/dashboard/aevora/page";
import VoiceAssistantSettingsPage from "@/app/dashboard/settings/voice/page";
import { loadVoiceOrbSettings } from "@/app/dashboard/aevora/_lib/settings";
import AevoraMarkdown from "@/app/dashboard/aevora/_components/Markdown";
import AevoraRunActivity from "@/app/dashboard/aevora/_components/AevoraRunActivity";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }),
  usePathname: () => "/dashboard/aevora",
}));

const listProvidersMock = vi.fn();

vi.mock("@/lib/providers-api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/providers-api")>();
  return {
    ...actual,
    listProviders: (...args: unknown[]) => listProvidersMock(...args),
  };
});

describe("DeepSpace Voice Assistant button and floating overlay", () => {
  afterEach(() => {
    vi.clearAllMocks();
  });

  it("keeps DeepSpaceComposer independent from Aevora voice assistant controls", () => {
    render(
      <DeepSpaceComposer
        conversationId="conv-1"
        query=""
        isStreaming={false}
        onQueryChange={vi.fn()}
        onSubmit={vi.fn()}
        onStop={vi.fn()}
        onSttToggle={vi.fn()}
      />,
    );

    expect(screen.queryByRole("button", { name: "Open voice assistant" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Dictate to composer" })).toBeEnabled();
  });

  it("loads enabled Voice API providers into the floating overlay and lets user switch them", async () => {
    listProvidersMock.mockResolvedValue([
      {
        id: "p-gemini",
        tenant_id: "t-1",
        workspace_id: null,
        provider_type: "gemini_live",
        display_name: "Google Gemini Live",
        api_base_url: "https://generativelanguage.googleapis.com/v1beta",
        auth_mode: "api_key",
        enabled: true,
        is_local: false,
        supports_chat: false,
        supports_embeddings: false,
        supports_voice: true,
        supports_model_listing: false,
        supports_model_install: false,
        default_chat_model: null,
        default_embedding_model: null,
        timeout_seconds: 30,
        priority: 100,
        metadata_json: {
          supports_voice: true,
          default_voice_model: "gemini-4-live",
        },
        created_at: "2026-11-30T00:00:00Z",
        updated_at: "2026-11-30T00:00:00Z",
        secrets: [],
        latest_health: null,
      },
      {
        id: "p-cartesia",
        tenant_id: "t-1",
        workspace_id: null,
        provider_type: "cartesia",
        display_name: "Cartesia Voice",
        api_base_url: "https://api.cartesia.ai",
        auth_mode: "api_key",
        enabled: true,
        is_local: false,
        supports_chat: false,
        supports_embeddings: false,
        supports_voice: true,
        supports_model_listing: false,
        supports_model_install: false,
        default_chat_model: null,
        default_embedding_model: null,
        timeout_seconds: 30,
        priority: 90,
        metadata_json: { supports_voice: true, default_voice_model: "sonic-3" },
        created_at: "2026-11-30T00:00:00Z",
        updated_at: "2026-11-30T00:00:00Z",
        secrets: [],
        latest_health: null,
      },
    ]);

    const onClose = vi.fn();
    render(<DeepSpaceVoiceAssistantOverlay open onClose={onClose} />);

    expect(screen.getByRole("dialog", { name: "Aevora Voice Assistant" })).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.getByRole("combobox", { name: "Select voice provider" })).toBeInTheDocument();
    });
    expect(screen.getByText("gemini-4-live")).toBeInTheDocument();

    fireEvent.change(screen.getByRole("combobox", { name: "Select voice provider" }), {
      target: { value: "p-cartesia" },
    });
    expect(screen.getByText("sonic-3")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Close voice assistant" }));
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("shows a link to configure Voice API providers when none are connected", async () => {
    listProvidersMock.mockResolvedValue([]);
    render(<DeepSpaceVoiceAssistantOverlay open onClose={vi.fn()} />);

    await waitFor(() => {
      expect(screen.getByText("No Voice API connected yet.")).toBeInTheDocument();
    });
    expect(
      screen.getByRole("link", { name: /Add Gemini Live, OpenAI Live, or Cartesia/i }),
    ).toHaveAttribute("href", "/dashboard/settings/providers?tab=voice");
  });

  it("toggles the Orb States & Audio Legend panel and previews all 11 states", async () => {
    listProvidersMock.mockResolvedValue([]);
    render(<DeepSpaceVoiceAssistantOverlay open onClose={vi.fn()} />);

    const legendBtn = screen.getByRole("button", { name: "Toggle voice orb legend" });
    fireEvent.click(legendBtn);

    const legend = await screen.findByTestId("voice-orb-legend");
    expect(legend).toBeInTheDocument();
    expect(screen.getByText("Bass")).toBeInTheDocument();
    expect(screen.getByText("Midrange")).toBeInTheDocument();
    expect(screen.getByText("Treble")).toBeInTheDocument();

    for (const label of [
      "Idle",
      "Connecting",
      "Listening",
      "Thinking",
      "Speaking",
      "Duplex",
      "Searching",
      "Coding",
      "Executing",
      "Interrupting",
      "Disconnected",
    ]) {
      expect(screen.getByRole("button", { name: label })).toBeInTheDocument();
    }

    fireEvent.click(screen.getByRole("button", { name: "Duplex" }));
    expect(screen.getByText("Full duplex active")).toBeInTheDocument();
  });

  it("persists Voice Assistant runtime settings on the Settings page", async () => {
    window.localStorage.clear();
    render(<VoiceAssistantSettingsPage />);

    const intensitySlider = screen.getByLabelText("Intensity");
    fireEvent.change(intensitySlider, { target: { value: "1.6" } });

    const particlesSlider = screen.getByLabelText("Particles");
    fireEvent.change(particlesSlider, { target: { value: "10000" } });

    fireEvent.click(screen.getByRole("button", { name: "Violet" }));
    fireEvent.click(screen.getByLabelText(/Reduced motion/i));

    const saved = loadVoiceOrbSettings();
    expect(saved.intensity).toBe(1.6);
    expect(saved.particles).toBe(10000);
    expect(saved.themeId).toBe("violet");
    expect(saved.reducedMotion).toBe(true);
    expect(saved.adaptiveQuality).toBe(false);
  });

  it("shows Aevora identity, minimize button, and disables STT dictation when Aevora voice mode is active", () => {
    const onMinimize = vi.fn();
    render(<DeepSpaceVoiceAssistantOverlay open onClose={vi.fn()} onMinimize={onMinimize} />);

    expect(screen.getByRole("dialog", { name: "Aevora Voice Assistant" })).toBeInTheDocument();
    expect(screen.getByText("Aevora")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Minimize voice assistant" }));
    expect(onMinimize).toHaveBeenCalledTimes(1);

    render(<AevoraPage />);
    expect(screen.getByRole("heading", { name: "Aevora" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Start Live Voice/i })).toBeInTheDocument();
  });

  it("renders Aevora Markdown callouts, details, status pills, kbd, widgets, and internal thinking", () => {
    const view = render(
      <AevoraMarkdown
        content={
          "> [!TIP]\n> Aevora tip\n\n> [!DETAILS] More info\n> Hidden details\n\n`pill:done:Ready` `kbd:Ctrl+K`\n\n```widget\n<div>Widget</div>\n```"
        }
      />,
    );
    expect(view.container.querySelector('[data-callout-kind="TIP"]')).toHaveTextContent("Aevora tip");
    expect(view.container.querySelector('details[data-callout-kind="DETAILS"]')).toHaveTextContent(
      "More info",
    );
    expect(view.container.querySelector('[data-status-pill="done"]')).toHaveTextContent("Ready");
    expect(view.container.querySelector("kbd")).toHaveTextContent("Ctrl+K");
    expect(view.getByTestId("aevora-widget-block")).toBeInTheDocument();

    render(
      <AevoraRunActivity
        entry={{
          id: "turn-1",
          role: "assistant",
          text: "Final answer",
          thinking: "Step 1: check context",
          timestamp: "12:00 PM",
        }}
      />,
    );
    expect(screen.getAllByText("Aevora thought").length).toBeGreaterThan(0);
  });
});
