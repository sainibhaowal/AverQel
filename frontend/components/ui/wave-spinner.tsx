"use client";

import "./wave-spinner.css";

import type { FC } from "react";

import { cn } from "@/lib/utils";

const DELAY_PATTERNS = {
  diagonalTL: [0, 0.12, 0.24, 0.12, 0.24, 0.36, 0.24, 0.36, 0.48],
  diagonalTR: [0.24, 0.12, 0, 0.36, 0.24, 0.12, 0.48, 0.36, 0.24],
  diagonalBL: [0.24, 0.36, 0.48, 0.12, 0.24, 0.36, 0, 0.12, 0.24],
  diagonalBR: [0.48, 0.36, 0.24, 0.36, 0.24, 0.12, 0.24, 0.12, 0],
  ripple: [0.36, 0.24, 0.36, 0.24, 0, 0.24, 0.36, 0.24, 0.36],
  horizontal: [0, 0.12, 0.24, 0, 0.12, 0.24, 0, 0.12, 0.24],
  vertical: [0, 0, 0, 0.12, 0.12, 0.12, 0.24, 0.24, 0.24],
  random: [0.1, 0.3, 0.2, 0.4, 0, 0.35, 0.15, 0.25, 0.45],
  spiral: [0.4, 0.32, 0.24, 0.48, 0, 0.16, 0.56, 0.64, 0.08],
} as const;

const GRID_CONFIGS = {
  square3x3: { cols: 3, count: 9 },
  square2x2: { cols: 2, count: 4 },
  square4x4: { cols: 4, count: 16 },
  line: { cols: 3, count: 3 },
  diamond: { cols: 3, count: 5, specialLayout: "diamond" as const },
  cross: { cols: 3, count: 5, specialLayout: "cross" as const },
  circle: { cols: 1, count: 8, specialLayout: "circle" as const },
} as const;

type DelayPattern = keyof typeof DELAY_PATTERNS;
type GridPattern = keyof typeof GRID_CONFIGS;

const COLOR_PRESETS = {
  primary: "#00bbff",
  success: "#22c55e",
  warning: "#f59e0b",
  danger: "#ef4444",
  muted: "#71717a",
  purple: "#a855f7",
  cyan: "#06b6d4",
  rose: "#f43f5e",
  indigo: "#6366f1",
  emerald: "#10b981",
} as const;

type ColorPreset = keyof typeof COLOR_PRESETS;
type WaveSpinnerSize = "xs" | "sm" | "md" | "lg" | "xl";

const SIZE_CLASSES: Record<WaveSpinnerSize, string> = {
  xs: "[--dot-size:3px] [--gap-size:1px]",
  sm: "[--dot-size:4px] [--gap-size:1.5px]",
  md: "[--dot-size:6px] [--gap-size:2px]",
  lg: "[--dot-size:8px] [--gap-size:3px]",
  xl: "[--dot-size:10px] [--gap-size:4px]",
};

export interface WaveSpinnerProps {
  color?: ColorPreset | (string & {});
  pattern?: GridPattern;
  animation?: DelayPattern;
  duration?: number;
  dotShape?: "square" | "rounded" | "circle";
  size?: WaveSpinnerSize;
  className?: string;
  "aria-label"?: string;
}

function getDelayForIndex(
  index: number,
  animation: DelayPattern,
  gridConfig: (typeof GRID_CONFIGS)[GridPattern],
): number {
  const pattern = DELAY_PATTERNS[animation];

  if ("specialLayout" in gridConfig) {
    const count = gridConfig.count;
    const normalizedIndex = count > 1 ? index / (count - 1) : 0;
    const patternIndex = Math.floor(normalizedIndex * (pattern.length - 1));
    return pattern[patternIndex] ?? 0;
  }

  if (gridConfig.count > 9) {
    const gridSize = Math.sqrt(gridConfig.count);
    const row = Math.floor(index / gridSize);
    const col = index % gridSize;
    const mappedRow = Math.floor((row / gridSize) * 3);
    const mappedCol = Math.floor((col / gridSize) * 3);
    const mappedIndex = mappedRow * 3 + mappedCol;
    return pattern[Math.min(mappedIndex, pattern.length - 1)] ?? 0;
  }

  if (gridConfig.count === 4) {
    const mapping = [0, 2, 6, 8];
    return pattern[mapping[index] ?? 0] ?? 0;
  }

  if (gridConfig.count === 3) {
    return pattern[index] ?? 0;
  }

  return pattern[index % pattern.length] ?? 0;
}

const SpecialLayoutDots: FC<{
  config: (typeof GRID_CONFIGS)[GridPattern];
  color: string;
  dotShape: string;
  animation: DelayPattern;
  duration: number;
}> = ({ config, color, dotShape, animation, duration }) => {
  if (!("specialLayout" in config)) return null;

  const borderRadius =
    dotShape === "circle" ? "50%" : dotShape === "rounded" ? "30%" : "0";
  const isGradient = color.includes("gradient(");

  if (config.specialLayout === "diamond" || config.specialLayout === "cross") {
    const positions = [
      { top: "0%", left: "50%", transform: "translateX(-50%)" },
      { top: "50%", left: "0%", transform: "translateY(-50%)" },
      { top: "50%", left: "50%", transform: "translate(-50%, -50%)" },
      { top: "50%", left: "100%", transform: "translate(-100%, -50%)" },
      { top: "100%", left: "50%", transform: "translate(-50%, -100%)" },
    ];

    return (
      <div
        className="relative"
        style={{
          width: "calc(var(--dot-size) * 3 + var(--gap-size) * 2)",
          height: "calc(var(--dot-size) * 3 + var(--gap-size) * 2)",
        }}
      >
        {positions.map((pos, idx) => (
          <div
            key={idx}
            data-wave-dot="true"
            className="absolute transition-all"
            style={{
              width: "var(--dot-size)",
              height: "var(--dot-size)",
              ...(isGradient ? { background: color } : { backgroundColor: color }),
              borderRadius,
              animation: `waveSpinnerPulse ${duration}s ease-out infinite`,
              animationDelay: `${getDelayForIndex(idx, animation, config)}s`,
              ...pos,
            }}
          />
        ))}
      </div>
    );
  }

  if (config.specialLayout === "circle") {
    const angleStep = (2 * Math.PI) / config.count;
    const radius = "calc(var(--dot-size) * 1.5)";

    return (
      <div
        className="relative"
        style={{
          width: "calc(var(--dot-size) * 4)",
          height: "calc(var(--dot-size) * 4)",
        }}
      >
        {Array.from({ length: config.count }).map((_, idx) => {
          const angle = idx * angleStep - Math.PI / 2;
          const x = Math.cos(angle);
          const y = Math.sin(angle);
          return (
            <div
              key={idx}
              data-wave-dot="true"
              className="absolute transition-all"
              style={{
                width: "var(--dot-size)",
                height: "var(--dot-size)",
                ...(isGradient ? { background: color } : { backgroundColor: color }),
                borderRadius: "50%",
                animation: `waveSpinnerPulse ${duration}s ease-out infinite`,
                animationDelay: `${(idx / config.count) * duration}s`,
                top: "50%",
                left: "50%",
                transform: `translate(calc(-50% + ${x} * ${radius}), calc(-50% + ${y} * ${radius}))`,
              }}
            />
          );
        })}
      </div>
    );
  }

  return null;
};

export const WaveSpinner: FC<WaveSpinnerProps> = ({
  color = "primary",
  pattern = "square3x3",
  animation = "diagonalTL",
  duration = 0.7,
  dotShape = "square",
  size = "md",
  className,
  "aria-label": ariaLabel = "Loading",
}) => {
  const resolvedColor =
    color in COLOR_PRESETS ? COLOR_PRESETS[color as ColorPreset] : color;

  const gridConfig = GRID_CONFIGS[pattern];
  const borderRadius =
    dotShape === "circle" ? "50%" : dotShape === "rounded" ? "30%" : "0";
  const isSpecialLayout = "specialLayout" in gridConfig;
  const isGradient = resolvedColor.includes("gradient(");

  return (
    <div
      className={cn("flex w-fit items-center justify-center", SIZE_CLASSES[size], className)}
      role="status"
      aria-label={ariaLabel}
      data-wave-pattern={pattern}
      data-wave-animation={animation}
    >
      <div className="relative flex items-center justify-center">
        {isSpecialLayout ? (
          <SpecialLayoutDots
            config={gridConfig}
            color={resolvedColor}
            dotShape={dotShape}
            animation={animation}
            duration={duration}
          />
        ) : (
          <div
            className="relative grid"
            style={{
              gridTemplateColumns: `repeat(${gridConfig.cols}, var(--dot-size))`,
              gap: "var(--gap-size)",
            }}
          >
            {Array.from({ length: gridConfig.count }).map((_, idx) => (
              <div
                key={idx}
                data-wave-dot="true"
                className="transition-all"
                style={{
                  width: "var(--dot-size)",
                  height: "var(--dot-size)",
                  ...(isGradient
                    ? { background: resolvedColor }
                    : { backgroundColor: resolvedColor }),
                  borderRadius,
                  animation: `waveSpinnerPulse ${duration}s ease-out infinite`,
                  animationDelay: `${getDelayForIndex(idx, animation, gridConfig)}s`,
                }}
              />
            ))}
          </div>
        )}
      </div>
    </div>
  );
};

export { COLOR_PRESETS, DELAY_PATTERNS, GRID_CONFIGS };
export type { ColorPreset, DelayPattern, GridPattern, WaveSpinnerSize };
