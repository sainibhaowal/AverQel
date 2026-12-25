"use client";

import { useId } from "react";

type QueryMarkProps = {
  size?: number;
  className?: string;
};

/**
 * Shared Query mark for navigation and Grounded Query surfaces.
 * Rendered inline from `public/query/icon.svg` so it always loads immediately
 * without depending on static-asset proxy caching or extra HTTP requests.
 */
export default function QueryMark({ size = 20, className }: QueryMarkProps) {
  const id = useId();
  const markGradId = `${id}-markGrad`;
  const markGrad2Id = `${id}-markGrad2`;
  const shieldFillId = `${id}-shieldFill`;

  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 80 80"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      aria-hidden="true"
      focusable="false"
      className={`query-mark ${className ?? ""}`.trim()}
      style={{ width: size, height: size, display: "block", flexShrink: 0 }}
    >
      <defs>
        <linearGradient id={markGradId} x1="0%" y1="0%" x2="100%" y2="100%">
          <stop offset="0%" stopColor="#3b82f6" />
          <stop offset="50%" stopColor="#06b6d4" />
          <stop offset="100%" stopColor="#8b5cf6" />
        </linearGradient>
        <linearGradient id={markGrad2Id} x1="100%" y1="0%" x2="0%" y2="100%">
          <stop offset="0%" stopColor="#06b6d4" />
          <stop offset="100%" stopColor="#3b82f6" />
        </linearGradient>
        <linearGradient id={shieldFillId} x1="50%" y1="0%" x2="50%" y2="100%">
          <stop offset="0%" stopColor="rgba(59,130,246,0.15)" />
          <stop offset="100%" stopColor="rgba(139,92,246,0.05)" />
        </linearGradient>
      </defs>

      {/* Shield / Document shape */}
      <path
        d="M16 8 L56 8 L64 16 L64 62 C64 66 61 70 57 72 L40 78 L23 72 C19 70 16 66 16 62 Z"
        fill={`url(#${shieldFillId})`}
        stroke={`url(#${markGradId})`}
        strokeWidth="2.5"
        strokeLinejoin="round"
      />

      {/* Document fold corner */}
      <path
        d="M56 8 L56 16 L64 16"
        stroke={`url(#${markGrad2Id})`}
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
        fill="none"
      />
      <path d="M56 8 L64 16 L56 16 Z" fill="rgba(6,182,212,0.1)" />

      {/* Bold D letterform */}
      <path
        d="M30 28 L30 54 L42 54 C51 54 54 48 54 41 C54 34 51 28 42 28 Z"
        fill="none"
        stroke={`url(#${markGradId})`}
        strokeWidth="3.5"
        strokeLinecap="round"
        strokeLinejoin="round"
      />

      {/* Inner D fill */}
      <path
        d="M33 31 L33 51 L41 51 C48 51 51 46.5 51 41 C51 35.5 48 31 41 31 Z"
        fill={`url(#${markGradId})`}
        fillOpacity="0.12"
      />

      {/* Search/intelligence accent */}
      <circle cx="50" cy="48" r="5" fill="none" stroke="#06b6d4" strokeWidth="2" />
      <line
        x1="54"
        y1="52"
        x2="58"
        y2="56"
        stroke="#06b6d4"
        strokeWidth="2.5"
        strokeLinecap="round"
      />
    </svg>
  );
}
