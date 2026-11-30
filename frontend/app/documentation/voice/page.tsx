import { DocsCards, DocsSection, DocsShell } from "../_components/DocsShell";

export default function VoiceDocsPage() {
  return (
    <DocsShell
      title="DeepSpace dictation"
      intro="DeepSpace uses an offline streaming Zipformer transducer (sherpa-onnx) over an authenticated WebSocket to transcribe speech word-by-word directly into the composer."
    >
      <DocsCards
        items={[
          {
            title: "Dictate to composer",
            body: "Click the microphone button in the composer to stream live speech directly into your message draft. Pause, resume, or finish at any time—dictation never sends a message automatically.",
          },
          {
            title: "Offline word-by-word streaming",
            body: "Your browser captures 16 kHz mono PCM via AudioWorklet and streams it to the AverQel backend's local sherpa-onnx Zipformer model with no external cloud speech calls.",
          },
          {
            title: "Browser permissions",
            body: "Microphone access requires a secure browser context (HTTPS or localhost) and explicit browser permission.",
          },
        ]}
      />
      <DocsSection title="How composer dictation works">
        <p>
          When you click the microphone button, DeepSpace opens a ticket-authenticated WebSocket
          to the backend STT stream, captures microphone audio through an AudioWorklet, and updates
          the composer draft with interim and finalized words as you speak.
        </p>
      </DocsSection>
    </DocsShell>
  );
}
