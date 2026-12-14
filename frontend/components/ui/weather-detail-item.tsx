"use client";

import type React from "react";
import type { ReactNode } from "react";

export interface WeatherDetailItemProps {
  icon: ReactNode;
  label: string;
  value: string;
  tooltipText?: string;
  highlight: string;
}

export const WeatherDetailItem: React.FC<WeatherDetailItemProps> = ({
  icon,
  label,
  value,
  tooltipText,
  highlight,
}) => {
  return (
    <div
      className="flex flex-col items-start rounded-2xl bg-black/15 p-2.5 px-3 backdrop-blur-sm"
      title={tooltipText}
    >
      <div className="flex w-full cursor-help flex-row items-start justify-between gap-2">
        <div className="flex flex-col">
          <div className="w-fit text-xs text-white/75">{label}</div>
          <div className="w-fit text-sm font-semibold text-white">{value}</div>
        </div>
        <div style={{ color: highlight }}>{icon}</div>
      </div>
    </div>
  );
};
