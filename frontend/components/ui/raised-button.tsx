"use client";

import * as React from "react";

import { cn } from "@/lib/utils";
import {
  getContrastColor,
  getLuminance,
  parseColor,
} from "@/lib/utils/colorUtils";

export type RaisedButtonSize = "sm" | "default" | "lg" | "icon";
export type RaisedButtonVariant = "default";

const BASE_CLASSES =
  "relative inline-flex cursor-pointer items-center justify-center gap-2 whitespace-nowrap border border-sky-500/40 bg-sky-600 text-sm font-medium text-white shadow-md subpixel-antialiased transition-all duration-200 hover:bg-sky-500 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-500 focus-visible:ring-offset-2 active:scale-[0.96] disabled:pointer-events-none disabled:opacity-50 before:pointer-events-none before:absolute before:inset-0 before:border-t before:border-white/40 before:bg-gradient-to-b before:from-white/20 before:to-transparent dark:bg-zinc-600 dark:text-white dark:border-zinc-500/50 dark:hover:bg-zinc-500";

const SIZE_CLASSES: Record<RaisedButtonSize, string> = {
  default: "h-10 rounded-xl px-4 py-2 before:rounded-xl",
  sm: "h-9 rounded-lg px-3 before:rounded-lg",
  lg: "h-11 rounded-xl px-8 before:rounded-xl",
  icon: "h-10 w-10 rounded-xl before:rounded-xl",
};

export function raisedButtonVariants({
  size = "default",
  className,
}: {
  variant?: RaisedButtonVariant;
  size?: RaisedButtonSize;
  className?: string;
} = {}) {
  return cn(BASE_CLASSES, SIZE_CLASSES[size], className);
}

export interface ButtonProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: RaisedButtonVariant;
  size?: RaisedButtonSize;
  color?: string;
}

const RaisedButton = React.forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant = "default", size = "default", color, style = {}, ...props }, ref) => {
    const dynamicStyles = React.useMemo<React.CSSProperties>(() => {
      if (!color) return {};

      const rgb = parseColor(color);
      if (!rgb) return {};

      const luminance = getLuminance(rgb);
      const textColor = getContrastColor(luminance);

      return {
        backgroundColor: color,
        color: textColor,
        borderColor: `rgba(${rgb.r}, ${rgb.g}, ${rgb.b}, 0.5)`,
        "--hover-bg": `rgba(${rgb.r}, ${rgb.g}, ${rgb.b}, 0.9)`,
        "--border": "rgba(255, 255, 255, 0.6)",
        "--gradient": "rgba(255, 255, 255, 0.3)",
        "--shadow-color": `rgba(${rgb.r}, ${rgb.g}, ${rgb.b}, 0.28)`,
        boxShadow: "0 4px 8px 0px var(--shadow-color)",
        transition: "all 0.2s ease-in-out",
      } as React.CSSProperties;
    }, [color]);

    const computedClassName = cn(
      raisedButtonVariants({ variant, size, className }),
      color &&
        "overflow-hidden hover:opacity-90 before:border-[color:var(--border)] before:from-[color:var(--gradient)]",
    );

    return (
      <button
        type={props.type ?? "button"}
        className={computedClassName}
        ref={ref}
        style={{
          ...dynamicStyles,
          ...style,
        }}
        {...props}
      />
    );
  },
);
RaisedButton.displayName = "RaisedButton";

export { RaisedButton };
