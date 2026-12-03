"use client";

import { useEffect, useRef, useState } from "react";
import { VoiceOrb, type Bands, type State } from "./voice-orb/engine";

export type { Bands as VoiceOrbBands, State as VoiceOrbState };

interface VoiceOrbViewProps {
  state?: State;
  input?: Bands;
  output?: Bands;
  theme?: Bands;
  intensity?: number;
  particles?: number;
  adaptiveQuality?: boolean;
  reducedMotion?: boolean;
  height?: number;
  waveTrigger?: { id: number; dir: 1 | -1 } | null;
  onClick?: () => void;
  title?: string;
}

export default function VoiceOrbView({
  state = "idle",
  input = [0, 0, 0],
  output = [0, 0, 0],
  theme,
  intensity,
  particles,
  adaptiveQuality,
  reducedMotion,
  height = 280,
  waveTrigger = null,
  onClick,
  title,
}: VoiceOrbViewProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const orbRef = useRef<VoiceOrb | null>(null);
  const [webglUnavailable, setWebglUnavailable] = useState(false);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    try {
      const instance = new VoiceOrb(canvas);
      orbRef.current = instance;
      return () => {
        instance.destroy();
        orbRef.current = null;
      };
    } catch {
      queueMicrotask(() => setWebglUnavailable(true));
      return undefined;
    }
  }, []);

  useEffect(() => {
    const orb = orbRef.current;
    if (!orb) return;
    orb.setState(state);
    orb.setAudio(input, output);
    if (theme) orb.theme = theme;
    if (typeof intensity === "number") orb.intensity = intensity;
    if (typeof particles === "number") orb.count = particles;
    if (typeof adaptiveQuality === "boolean") orb.adaptive = adaptiveQuality;
    if (typeof reducedMotion === "boolean") orb.reduced = reducedMotion;
  }, [state, input, output, theme, intensity, particles, adaptiveQuality, reducedMotion]);

  useEffect(() => {
    if (!waveTrigger || !orbRef.current) return;
    orbRef.current.triggerWave(waveTrigger.dir);
  }, [waveTrigger]);

  if (webglUnavailable) {
    return (
      <div
        role={onClick ? "button" : "img"}
        tabIndex={onClick ? 0 : undefined}
        onClick={onClick}
        onKeyDown={
          onClick
            ? (e) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.preventDefault();
                  onClick();
                }
              }
            : undefined
        }
        title={title}
        aria-label={`Voice orb: ${state}`}
        style={{ height }}
        className={`relative flex w-full items-center justify-center ${onClick ? "cursor-pointer" : ""}`}
      >
        <div
          className={`h-36 w-36 rounded-full border border-cyan-300/35 bg-gradient-to-br from-cyan-400/25 via-sky-500/20 to-emerald-400/25 shadow-[0_0_55px_rgba(34,211,238,0.3)] transition-transform duration-300 ${
            state === "listening"
              ? "scale-110"
              : state === "thinking"
                ? "animate-pulse scale-100"
                : "scale-95"
          }`}
        />
      </div>
    );
  }

  return (
    <canvas
      ref={canvasRef}
      role={onClick ? "button" : "img"}
      tabIndex={onClick ? 0 : undefined}
      onClick={onClick}
      onKeyDown={
        onClick
          ? (e) => {
              if (e.key === "Enter" || e.key === " ") {
                e.preventDefault();
                onClick();
              }
            }
          : undefined
      }
      title={title}
      aria-label={`Voice orb: ${state}`}
      style={{ width: "100%", height }}
      className={`block ${onClick ? "cursor-pointer outline-none" : ""}`}
    />
  );
}
