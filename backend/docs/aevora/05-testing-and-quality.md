# Aevora Testing and Quality

This guide separates deterministic regressions from real audio/provider checks. Pipecat and LiveKit use the same useful pattern: fast fake-service unit tests on every change, scripted conversation/turn scenarios, and optional tests against real inference services. Aevora should keep its own runtime and apply those testing tiers to its browser WebSocket and STT → LLM → TTS implementation.

No finite suite can prove that a voice system is “100% perfect.” These checks give repeatable evidence for specified behaviors. Real microphone hardware, acoustic echo, provider availability, and network quality remain environment-dependent.

## 1. Offline regression suite

From the repository root, run:

```bash
./backend/scripts/test-aevora-quality.sh
```

The script selects `unit_no_db` tests only and covers:

- Simulated Pipeline WebSocket turns, stage errors, credentials, tool calls, audio, telemetry, VAD, hosted/local streaming STT, TTS, and barge-in.
- Tool-batch ordering/concurrency, session context and isolation, saved workspace artifacts, and voice-provider contracts/catalogs.
- Captured pytest logs and JUnit XML results for CI or local review.

By default, reports go to a unique directory under `backend/.cache/aevora-quality/`. Choose another location with `--output-dir PATH`. The simulation uses fakes/mocks; it does not call Gmail, other MCP services, hosted AI providers, PostgreSQL, Redis, or a microphone.

To look for timing-sensitive regressions, repeat the streaming-interruption and silence-turn-commit scenarios:

```bash
./backend/scripts/test-aevora-quality.sh --repeat 20
```

Each repetition has its own log and JUnit report. Repeat runs can catch nondeterministic races; a pass does not prove that all possible schedules are race-free.

The repository CI backend `pytest` gate already selects the full `unit_no_db` set, which includes these Aevora modules. This focused script adds a convenient Aevora-only command and retained reports; it does not replace the full CI gates or isolated database-backed suite.

## 2. Frontend and browser checks

Run the relevant component tests and type/lint checks from the repository root:

```bash
pnpm --dir frontend exec tsc --noEmit
pnpm --dir frontend exec eslint \
  tests/aevora-pipeline-picker.test.tsx \
  tests/aevora-voice-picker.test.tsx \
  tests/aevora-workspace-tabs.test.tsx \
  tests/aevora-provider-sync.test.tsx \
  tests/aevora-tool-activity.test.tsx
pnpm --dir frontend exec vitest run \
  tests/aevora-pipeline-picker.test.tsx \
  tests/aevora-voice-picker.test.tsx \
  tests/aevora-workspace-tabs.test.tsx \
  tests/aevora-provider-sync.test.tsx \
  tests/aevora-tool-activity.test.tsx
```

The Playwright harness starts a fresh loopback-only app and refuses to reuse an already-running server. It is safe to run locally with:

```bash
pnpm --dir frontend exec playwright test e2e/deepspace-voice-controls.spec.ts --workers=1
```

Current Aevora coverage includes picker/provider UI and conversation scrolling, but there is not yet a browser test that exercises real `getUserMedia` capture through a complete live Aevora Pipeline WebSocket session. Treat component/browser checks as UI regression coverage, not proof of microphone-to-speaker behavior. Do not point browser tests at a running development or production instance; external E2E requires the explicit disposable-target opt-in described in [isolated-test-runs.md](../security/isolated-test-runs.md).

## 3. Controlled runtime and provider validation

Run this tier only on a developer machine with local models or on a disposable staging environment. Use a dedicated test account and test credentials; never use production users, credentials, databases, Redis, or workspace data.

| Scenario | Evidence to capture | Expected behavior |
| --- | --- | --- |
| Pipeline readiness | Aevora Logs/diagnostics and browser console | Selected STT, LLM and TTS stages become ready; failures identify the stage without exposing credentials. |
| One short utterance | User transcript, assistant transcript, stage timing | One input turn produces one response; STT → LLM → TTS events appear in order. |
| Continuous speech | Transcript and turn timing | Words are accumulated while the speaker talks; a turn is committed after the configured endpoint/pause, not once per audio frame. |
| Barge-in | Playback state, `interrupted` event, next transcript | Speaking during assistant playback stops/cancels the current response and forwards the new speech to STT. Repeat with barge-in disabled to verify the configured mute behavior. |
| Echo/noise | AEC enabled/disabled, headset vs speakers, event log | Assistant playback is not transcribed as a new user turn; document any device-specific leakage. |
| Tool call | Tool event and resulting assistant response | A tool-capable model emits a structured tool call, Aevora executes only an authorized tool, and the assistant continues from the result. |
| Provider/stage failure | Redacted server log and browser error event | A failed stage reports a useful error/close reason; secrets and raw authorization values never appear in UI/log output. |
| Long response / interruption race | Turn timeline, audio playback, repeated scenario | Cancellation leaves no stale audio, duplicate response, stuck “speaking” state, or unhandled WebSocket closure. |

For every run record the app commit, browser/OS/audio device, selected provider/model for each stage, VAD/barge-in settings, test utterance, outcome, and report/log location. Measure TTFA, STT/LLM/TTS duration, interruption latency, and turn count across repeated runs; set release thresholds from measured supported hardware and provider baselines rather than inventing universal latency targets.

The offline suite mocks providers and cannot certify credential configuration, vendor uptime, live streaming semantics, actual audio quality, or end-to-end latency. The controlled runtime tier is therefore required before a voice release, but it is a manual validation checklist today—not an automated provider-evaluation harness comparable to Pipecat's simulated-user evals. A future automated eval tier should use an explicit `external` marker, a disposable provider/account, fixed audio fixtures, bounded concurrency, repeated scenarios, and retained transcript/audio/timing results. Keep that out of default CI so normal builds never incur charges or depend on external services.

## 4. Failure triage

1. Start with the Aevora Logs/diagnostics timeline and note the first missing or failed stage.
2. Reproduce in the offline WebSocket simulation if the behavior is represented there; keep the JUnit XML and pytest log with the issue.
3. If it only occurs with a real provider or audio device, repeat in the controlled runtime tier and capture redacted logs plus the device/provider matrix above.
4. Fix the smallest failing stage and add a deterministic regression before considering the issue resolved.
5. Run this focused suite, relevant frontend checks, and the repository's required quality gates. Use `./backend/scripts/test-isolated.sh` for any database-backed tests; do not run those tests against active services.
