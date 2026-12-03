import Image from "next/image";
import { AudioLines, Cable, Cpu, Search } from "lucide-react";

export type ProviderLogoDefinition =
  | {
      kind: "asset";
      src: string;
      appearance: "brand" | "monochrome";
      fit?: "contain" | "cover";
      objectPosition?: string;
    }
  | { kind: "wordmark"; text: string }
  | { kind: "endpoint" };

/**
 * Provider marks are local assets so they also render in offline desktop builds.
 * Groq and Tavily use neutral CPU/search symbols because their published brand
 * terms restrict vendor-logo use in application interfaces without permission.
 */
export const providerLogoRegistry: Record<string, ProviderLogoDefinition> = {
  anthropic: { kind: "asset", src: "/providers/anthropic.svg", appearance: "monochrome" },
  cline: { kind: "asset", src: "/providers/cline.svg", appearance: "monochrome" },
  cohere: { kind: "asset", src: "/providers/cohere-color.svg", appearance: "brand" },
  deepseek: { kind: "asset", src: "/providers/deepseek-color.svg", appearance: "brand" },
  google: { kind: "asset", src: "/providers/gemini-color.svg", appearance: "brand" },
  gemini_live: { kind: "asset", src: "/providers/gemini-color.svg", appearance: "brand" },
  groq: { kind: "wordmark", text: "GROQ" },
  "groq-openai-compatible": { kind: "wordmark", text: "GROQ" },
  lmstudio: { kind: "asset", src: "/providers/lmstudio.svg", appearance: "monochrome" },
  manus: { kind: "asset", src: "/providers/manus.svg", appearance: "monochrome" },
  meta: { kind: "asset", src: "/providers/metaai-color.svg", appearance: "brand" },
  mistral: { kind: "asset", src: "/providers/mistral-color.svg", appearance: "brand" },
  moonshot: { kind: "asset", src: "/providers/kimi-color.svg", appearance: "brand" },
  "nvidia-nim": { kind: "asset", src: "/providers/nvidia-color.svg", appearance: "brand" },
  ollama: { kind: "asset", src: "/providers/ollama.svg", appearance: "monochrome" },
  openai: { kind: "asset", src: "/providers/openai.svg", appearance: "monochrome" },
  openai_live: { kind: "asset", src: "/providers/openai.svg", appearance: "monochrome" },
  cartesia: { kind: "wordmark", text: "CARTESIA" },
  elevenlabs: { kind: "wordmark", text: "ELEVENLABS" },
  deepgram: { kind: "wordmark", text: "DEEPGRAM" },
  "opencode-zen": { kind: "asset", src: "/providers/opencode.svg", appearance: "monochrome" },
  openrouter: { kind: "asset", src: "/providers/openrouter-color.svg", appearance: "brand" },
  larprouter: { kind: "asset", src: "/providers/larprouter.png", appearance: "monochrome" },
  "sentence-transformers": {
    kind: "asset",
    src: "/AverQel%20Logo/AverQel_Icon.svg",
    appearance: "brand",
    fit: "cover",
    objectPosition: "43% 50%",
  },
  searxng: { kind: "asset", src: "/providers/searxng-color.svg", appearance: "brand" },
  tavily: { kind: "wordmark", text: "TAVILY" },
  zai: { kind: "asset", src: "/providers/zai.svg", appearance: "monochrome" },
  custom: { kind: "endpoint" },
};

export function getProviderLogoDefinition(
  providerType: string | null | undefined,
): ProviderLogoDefinition {
  const normalizedType = providerType?.trim().toLowerCase() ?? "";
  return providerLogoRegistry[normalizedType] ?? { kind: "endpoint" };
}

interface ProviderLogoProps {
  providerType: string | null | undefined;
  size?: number;
  className?: string;
}

export default function ProviderLogo({
  providerType,
  size = 20,
  className = "",
}: ProviderLogoProps) {
  const definition = getProviderLogoDefinition(providerType);
  const logoSize = { width: size, height: size };

  if (definition.kind === "asset") {
    return (
      <Image
        src={definition.src}
        alt=""
        aria-hidden="true"
        width={size}
        height={size}
        unoptimized
        className={`block shrink-0 ${definition.fit === "cover" ? "object-cover" : "object-contain"} ${
          definition.appearance === "monochrome" ? "brightness-0 dark:invert" : ""
        } ${className}`}
        style={
          definition.objectPosition ? { objectPosition: definition.objectPosition } : undefined
        }
      />
    );
  }

  if (definition.kind === "wordmark") {
    const normalizedType = providerType?.trim().toLowerCase() ?? "";
    const isGroq = normalizedType.startsWith("groq");
    const isVoiceBrand =
      normalizedType === "cartesia" ||
      normalizedType === "elevenlabs" ||
      normalizedType === "deepgram";
    const Icon = isGroq ? Cpu : isVoiceBrand ? AudioLines : Search;
    return (
      <span
        aria-hidden="true"
        className={`inline-flex shrink-0 items-center justify-center ${
          isGroq ? "text-slate-800 dark:text-slate-100" : "text-emerald-700 dark:text-emerald-300"
        } ${className}`}
        style={logoSize}
      >
        <Icon size={Math.max(12, Math.round(size * 0.8))} strokeWidth={2.1} />
        <span className="sr-only">{definition.text}</span>
      </span>
    );
  }

  return (
    <span
      aria-hidden="true"
      className={`inline-flex shrink-0 items-center justify-center text-slate-700 dark:text-slate-200 ${className}`}
      style={logoSize}
    >
      <Cable size={Math.max(12, Math.round(size * 0.72))} strokeWidth={1.8} />
    </span>
  );
}
