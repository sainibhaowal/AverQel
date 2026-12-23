import { DocsCards, DocsSection, DocsShell } from "../_components/DocsShell";

export default function VoiceDocsPage() {
  return (
    <DocsShell
      title="DeepSpace Voice & Aevora"
      intro="AverQel combines offline real-time composer dictation via sherpa-onnx streaming Zipformer with Aevora, DeepSpace's persistent Voice Assistant. Gemini Live and OpenAI Realtime provide live conversation; Cartesia provides speech synthesis."
    >
      <DocsCards
        items={[
          {
            title: "Offline Composer Dictation (STT)",
            body: "Click the microphone button in DeepSpace to stream 16 kHz mono PCM from an AudioWorklet over an authenticated WebSocket to sherpa-onnx. Words appear in real time with a 10:00 timer and never auto-send.",
          },
          {
            title: "Aevora Voice Assistant",
            body: "Click the Voice Assistant icon beside the mic to open Aevora's floating Voice Orb V3.2 overlay. Live voice waits for you to speak instead of playing a canned introduction. Aevora's assistant instructions stay consistent across providers; the selected voice persona controls the speaker sound. Use the left and right workspace buttons in the dashboard top bar to show or hide Aevora's session list and Files pane. Drag the divider beside the Files pane to resize it, or focus the divider and use the arrow keys. In the voice model picker, expand a configured provider group to see and select its models; the menu and provider model lists open and close smoothly, respecting reduced-motion preferences. Each enabled Voice API provider appears in the list. Provider changes made in Settings appear in Aevora after saving; models reload when you select a provider or refresh its model inventory. Minimize her to the composer or browse MCP, Settings, and Query while she stays live across the app.",
          },
          {
            title: "Aevora Workspace Files",
            body: "The Files pane is Aevora's workspace explorer. Open files from the list to create browser-style tabs; switching tabs keeps each open file's draft and preview or edit mode until you save or close it. Use the x on a workspace tab to close that tab. Closing the Browser tab or the whole right pane also closes its isolated browser session. Rich Markdown widgets can be saved here as standalone HTML files. Pane, tab, folder, file, preview, and conversation changes animate smoothly and follow the operating system's reduced-motion preference.",
          },
          {
            title: "Aevora Web Search & Fetch",
            body: "Aevora searches through your configured web-search provider, including the deployment's SearXNG service. She can then read a result with read_url or web_fetch; public HTTPS and URL allowlist protections apply, with browser rendering available when enabled.",
          },
          {
            title: "Aevora Tool Activity",
            body: "Aevora groups each run in one collapsible activity panel and shows each tool call once, with its own expandable card and tool icon. Search results appear as clickable rows inside the search card. At the end of a response, one numbered Sources row contains all unique web results and pages read during that turn; select a number or View all to open them in the Sources tab of the right workspace. Each search can return up to eight results, and the combined source list has no overall five-source cap. Independent read-only searches and fetches can run concurrently, up to four at once; writes and connected-app calls retain ordered execution. Failed calls and workspace file changes remain in the activity panel. The dotted conversation rail tracks your position in long chats: hover or focus a dot to read that message and its tool statuses, and select it to jump back. Recent messages use larger markers; the rail keeps older messages individually reachable and follows the active conversation position. Gemini Live Extended Thinking can speak a short progress line before calling a tool; that line no longer ends the interaction or clears its pending activity. Connected-app tool inputs and results stay out of these activity cards.",
          },
          {
            title: "Voice API Providers",
            body: "Configure Google Gemini Live, OpenAI Live, or Cartesia under Settings → Providers → Voice. Keys are encrypted per user and tested server-side. Aevora loads models for the selected provider and loads its matching voice personas; Cartesia voices come from the configured Cartesia account, while Gemini and OpenAI use their supported built-in voice catalogs. Your choice is saved per provider and model. Cartesia models such as Sonic 3.6 provide speech synthesis, not the conversation model or tool calls; choose Gemini Live or OpenAI Live for interactive voice conversation. Changing provider, model, or voice ends the current live session so a new session starts with the selected settings.",
          },
          {
            title: "Composer Sync & Mutual Exclusion",
            body: "While Aevora voice mode is active, composer STT dictation is automatically disabled to avoid mic contention, and replies from DeepSpace chat are spoken aloud by Aevora.",
          },
          {
            title: "On-Device Wake Word & Workspace Control",
            body: "Wake Word is off by default. Toggle Wake Word in Aevora to request microphone access and listen locally for \"Hey Aevora\", \"Hi Aevora\", or \"Aevora\" for hands-free activation; loading the dashboard never starts microphone capture automatically. Aevora also natively controls your Workspace Todos, Daily Briefing, User Memory, Mail & Calendar triage, Custom Personas & Playbooks, and Pinned Bookmarks by voice.",
          },
        ]}
      />

      <DocsSection title="Deployment requirements">
        <ul>
          <li>
            Production voice sessions require secure HTTPS/WSS connectivity to the AverQel
            backend, with the selected voice provider configured and available.
          </li>
          <li>
            Microphone access requires a secure browser context (HTTPS in production, or
            localhost during local development) and the user&apos;s permission.
          </li>
          <li>
            Local UI code or a simulated test does not establish that a deployed backend,
            provider credential, network route, or browser microphone works end to end.
          </li>
        </ul>
      </DocsSection>

      <DocsSection title="1. Offline Streaming STT Pipeline">
        <p>
          Composer dictation runs completely inside your AverQel backend with zero external cloud
          speech calls:
        </p>
        <ul>
          <li>
            <strong>AudioWorklet capture:</strong>{" "}
            <code>frontend/public/worklets/stt-pcm-processor.js</code> requests a{" "}
            <code>16,000 Hz</code> <code>AudioContext</code> (with an anti-aliased boxcar
            downsampler fallback), buffers 1024-sample (~64 ms) Int16 PCM chunks, and computes live
            RMS amplitude for the 11-bar composer equalizer.
          </li>
          <li>
            <strong>Single-use ticket handshake:</strong>{" "}
            <code>POST /api/v1/deepspace/stt/ticket</code> issues a 60-second atomic Redis ticket
            consumed via Lua <code>GET + DEL</code> on <code>WS /api/v1/deepspace/stt/stream</code>.
          </li>
          <li>
            <strong>Frame-by-frame transducer decoding:</strong>{" "}
            <code>sherpa_onnx.OnlineRecognizer.from_transducer</code> decodes with{" "}
            <code>modified_beam_search</code> (<code>max_active_paths=4</code>) and emits{" "}
            <code>interim</code> word updates plus endpointed <code>final</code> commits up to the
            600-second (<code>10:00</code>) session cap.
          </li>
        </ul>
      </DocsSection>

      <DocsSection title="2. Aevora Architecture, API Contracts & App-Wide Sync">
        <p>
          Aevora is mounted at the dashboard root via <code>VoiceAssistantContext</code> (
          <code>frontend/app/context/VoiceAssistantContext.tsx</code>) inside{" "}
          <code>frontend/app/dashboard/layout.tsx</code>, so her session survives route transitions
          across DeepSpace, MCP, Query, Documents, and Settings.
        </p>
        <ul>
          <li>
            <code>GET /api/v1/voice/aevora/identity</code>: returns{" "}
            <code>{'{ name: "Aevora", system_instruction }'}</code> so Aevora always identifies
            herself as Aevora when asked, without a forced session-opening greeting.
          </li>
          <li>
            <code>POST /api/v1/voice/aevora/synthesize</code> &amp;{" "}
            <code>WS /api/v1/voice/aevora/live</code>: decrypts the user&apos;s selected enabled
            Voice API credential (<code>cartesia</code>, <code>openai_live</code>, or{" "}
            <code>gemini_live</code>) and returns synthesized audio (<code>audio/wav</code> or{" "}
            <code>audio/mpeg</code>) for playback through a Web Audio <code>AnalyserNode</code>.
          </li>
          <li>
            <strong>Minimize, Background Continuity &amp; Floating Dock:</strong> Minimizing
            Aevora docks her onto the DeepSpace composer or displays a compact bottom-right
            floating pill across all dashboard routes with live state, live transcript, input-only
            mute/unmute, expand, and stop controls. Sessions stay alive and auto-save cleanly in
            the background.
          </li>
          <li>
            <strong>Real-Time Mode Hot-Switch, Mute &amp; Collapsible Composer:</strong> Toggle
            between <code>Native Live</code> and <code>Pipeline</code> mid-session. Aevora
            reconnects seamlessly while preserving your mute state. Use <strong>Mute</strong> to
            drop outgoing microphone frames without interrupting Aevora&apos;s speech, and use{" "}
            <code>^ Show composer</code> (or <code>ArrowUp</code> / <code>Esc</code>) to slide
            the text composer in or out.
          </li>
          <li>
            <strong>Composer Sync &amp; Wake Word:</strong> When Aevora voice mode is active,
            sending a message in the DeepSpace composer transitions Aevora to <code>thinking</code>{" "}
            while streaming and <code>speaking</code> when the assistant message completes, while
            automatically disabling composer STT dictation. With Wake Word enabled, both browser
            speech recognition and backend wake-word gating recognize <code>Hey Aevora</code>,{" "}
            <code>Hi Aevora</code>, <code>Aevora</code>, phonetic variants, and custom assistant
            names. Wake Word is session-only (not restored after reload) and microphone permission
            is requested only from the explicit Wake Word or live-voice start action; denial keeps
            the microphone off and shows an error.
          </li>
        </ul>
      </DocsSection>

      <DocsSection title="Aevora Pipeline Voice">
        <p>
          Pipeline mode connects the selected Speech-to-Text (STT), chat model (LLM), and
          Text-to-Speech (TTS) providers independently. Local Zipformer, Deepgram, and Cartesia can
          stream transcription updates; the selected local Zipformer model is loaded by its model
          ID. Other supported STT providers transcribe after voice
          activity detection ends the utterance. The selected LLM streams its reply into sentences
          for speech synthesis. Local TTS and supported hosted TTS providers send audio chunks as
          they become available; Gemini Live TTS returns audio after synthesizing each sentence.
          Pipeline also sends Aevora&apos;s function tools to the selected chat provider and displays
          tool activity in the conversation. The selected model must support function calling; if
          a model does not support tools, choose a tool-capable chat model or Native Gemini Live.
          Microphone upload pauses while Pipeline TTS is playing by default, preventing speaker
          echo from being treated as a new user turn. Talk-over interruption is opt-in and only
          streams mic frames during playback when the browser reports echo cancellation active.
          Confirmed interruptions stop playback, resume mic upload immediately, and pass a short
          buffered onset into STT. Headphones are recommended for reliable interruption. The Logs
          tab records the microphone capture settings and whether barge-in was enabled. If a selected provider is
          missing or disabled, or a required API key is missing, Aevora shows the specific setup
          error before starting. Provider failures during a turn appear in the voice error and
          diagnostics log. Gemini Live and OpenAI Realtime also remain available as native live
          voice modes.
        </p>
        <h3 className="mt-4 font-semibold">
          Dynamic Multi-Step Interleaved Timeline &amp; Dual-Output Narration
        </h3>
        <p>
          In Pipeline mode, Aevora adapts dynamically to each request. Simple questions receive
          direct spoken answers, while complex research or workspace requests run an interleaved
          multi-step timeline (up to 8 tool rounds): Aevora can speak a live progress cue before
          calling tools, stream lossless rich Markdown (GFM tables, callouts, Mermaid diagrams,
          charts, code blocks) onto your screen, narrate concise spoken overviews in grayed
          voice-narration blocks without parroting tables verbatim, and proactively save large
          reports to your Aevora Workspace.
        </p>
        <h3 className="mt-4 font-semibold">
          Native Frame Isolation, Acoustic-Semantic Turn Scoring &amp; WebRTC Transport
        </h3>
        <p>
          Internally, Aevora isolates audio and text stages into{" "}
          <code>VadProcessor → SttProcessor → LlmToolProcessor → TtsProcessor</code> with strict{" "}
          <code>SystemFrame</code> cancellation (<code>StartInterruptionFrame</code>,{" "}
          <code>CancelFrame</code>), server-side 85 Hz high-pass noise suppression and adaptive
          noise-floor soft-gating, acoustic-plus-semantic turn completion scoring, 2.0s tool-wait
          spoken fillers, word-level heard-offset truncation on barge-in, Whisper hallucination
          filtering, and native WebRTC signaling (<code>/api/v1/voice/aevora/webrtc/offer</code>{" "}
          with unordered <code>RTCDataChannel</code>) and automatic WebSocket PCM fallback.
        </p>
        <h3 className="mt-4 font-semibold">Diagnosing a Pipeline turn</h3>
        <p>
          Open Aevora&apos;s <strong>Logs</strong> tab before a test turn. The timeline shows when
          microphone audio reaches the backend, whether STT is streaming or falling back to VAD
          plus utterance transcription, and whether LLM text and TTS audio were produced. Use the
          first missing or failed checkpoint to locate the stage: no <code>stt:audio_received</code>
          means the microphone frames did not reach the voice route; no STT interim/final or
          <code> stt:utterance_ready</code> points to audio capture, speech detection, or STT; an
          LLM failure identifies the selected chat provider/model; and TTS failure or
          <code> tts:empty_audio</code> identifies speech synthesis. Provider error details are
          shortened and credential-like values are redacted. These diagnostics are per live
          session and do not run a separate provider health check.
        </p>
      </DocsSection>

      <DocsSection title="Native Gemini Live model selection">
        <p>
          Native mode lists only models returned by the provider&apos;s voice catalog; ordinary
          text-only chat models cannot accept live microphone audio. The list comes from the
          provider model cache. Use the Native model menu&apos;s refresh button to discover recently
          added or newly enabled models. Refresh requires the provider-testing permission. Pipeline
          mode has separate STT, LLM, and TTS lists, filters each to providers and models that fit
          that job, and provides a catalog refresh button in each role menu. A model can be absent
          because its catalog is stale or because it is not suitable for that role. Native Gemini
          uses the selected model from
          the provider&apos;s current Live API list, or <code>gemini-4-live</code> if none is
          selected. Connection Logs show the accepted model and upstream setup errors.
        </p>
      </DocsSection>

      <DocsSection title="Aevora rich Markdown">
        <p>
          Aevora renders callouts, collapsible details, status pills, keyboard keycaps, tables,
          highlighted code, diff and ASCII previews, charts, and diagrams inside its own transcript
          surface. Use <code>widget</code>, <code>ui</code>, <code>generative-ui</code>,{" "}
          <code>svg</code>, or SVG-rooted <code>xml</code> fences for interactive or vector content.
          Widgets run in a script-only sandbox; use the controls to preview code, copy or download
          it, expand it, or save an HTML copy into Aevora&apos;s Files workspace. A failed save is
          reported inline and can be retried.
        </p>
      </DocsSection>

      <DocsSection title="3. Voice Orb V3.2 Mathematics & 11-State Machine">
        <p>
          The WebGL2 renderer (
          <code>frontend/app/dashboard/aevora/_components/voice-orb/engine.ts</code>) renders{" "}
          <code>2,000–20,000</code> adaptive point-sprite particles on a Fibonacci sphere:
        </p>
        <ul>
          <li>
            <strong>Fibonacci Sphere Geometry:</strong> Each particle <code>i</code> uses polar
            height <code>y_i = 1 - 2(i + 0.5) / N</code>, radius{" "}
            <code>r_i = sqrt(max(0, 1 - y_i^2))</code>, and golden-angle azimuth{" "}
            <code>a_i = i * 2.39996323</code> radians.
          </li>
          <li>
            <strong>Damped Spring State Blending:</strong> All 11 states share a weight vector{" "}
            <code>w ∈ [0,1]^11</code> integrated per frame via{" "}
            <code>v_i += 60 * (target_i - w_i) * dt</code>, <code>v_i *= exp(-15 * dt)</code>,{" "}
            <code>w_i += v_i * dt</code> for smooth, non-snapping morphs.
          </li>
          <li>
            <strong>Audio FFT Bands:</strong> Real-time 256-bin FFT splits microphone and assistant
            output audio into <strong>Bass</strong> (bins 0–7), <strong>Midrange</strong> (bins
            8–27), and <strong>Treble</strong> (bins 28–63), smoothed with{" "}
            <code>1 - exp(-10 * dt)</code>. When <em>Interrupt playback on voice</em> is enabled and
            mic Bass/Midrange exceeds <code>0.36</code> during playback, Aevora triggers a 450 ms{" "}
            <code>interrupting</code> collapse and returns to <code>listening</code>.
          </li>
          <li>
            <strong>11 Supported States:</strong> <code>idle</code>, <code>connecting</code>,{" "}
            <code>listening</code>, <code>thinking</code>, <code>speaking</code>,{" "}
            <code>duplex</code>, <code>searching</code>, <code>coding</code>, <code>executing</code>
            , <code>interrupting</code>, and <code>disconnected</code>. Customize themes (
            <code>Emerald</code>, <code>Ice blue</code>, <code>Monochrome</code>,{" "}
            <code>Violet</code>, or custom hex), intensity, particle density, adaptive quality, and
            reduced motion in <strong>Settings → Voice Assistant</strong>.
          </li>
        </ul>
      </DocsSection>
    </DocsShell>
  );
}
