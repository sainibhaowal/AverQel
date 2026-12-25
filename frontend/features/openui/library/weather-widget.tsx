"use client";

import React, { useId, useState } from "react";
import { z } from "zod/v4";
import { defineComponent } from "@openuidev/react-lang";
import { AreaChart } from "@openuidev/react-ui";
import { Droplets, Search, Sun, Wind } from "lucide-react";
import { fetchWithAuth } from "@/lib/api";
import { StreamReveal } from "./shared";

interface WeatherHourlyPoint {
  label: string;
  temp_c: number;
  rain_pct?: number;
}

interface WeatherDailyPoint {
  date: string;
  max_c: number;
  min_c: number;
  rain_pct?: number;
  weather_code?: number;
  condition?: string;
}

interface WeatherWidgetData {
  city: string;
  condition: string;
  temp_c: number;
  feels_like_c: number;
  humidity: number;
  wind_kmh: number;
  uv_max: number;
  weather_code?: number;
  is_day?: boolean;
  hourly: WeatherHourlyPoint[];
  daily: WeatherDailyPoint[];
}

type WeatherKind =
  | "clear"
  | "partly-cloudy"
  | "cloudy"
  | "fog"
  | "drizzle"
  | "rain"
  | "snow"
  | "storm";

function getWeatherKind(code?: number, condition?: string): WeatherKind {
  if (typeof code === "number" && !Number.isNaN(code)) {
    if (code >= 95) return "storm";
    if (code >= 71 && code <= 77) return "snow";
    if (code === 85 || code === 86) return "snow";
    if (code >= 80 && code <= 82) return "rain";
    if (code >= 61 && code <= 67) return "rain";
    if (code >= 51 && code <= 57) return "drizzle";
    if (code === 45 || code === 48) return "fog";
    if (code === 3) return "cloudy";
    if (code === 1 || code === 2) return "partly-cloudy";
    if (code === 0) return "clear";
  }
  const c = (condition || "").toLowerCase();
  if (c.includes("thunder") || c.includes("storm")) return "storm";
  if (c.includes("snow") || c.includes("sleet")) return "snow";
  if (c.includes("drizzle")) return "drizzle";
  if (c.includes("rain") || c.includes("shower")) return "rain";
  if (c.includes("fog") || c.includes("mist") || c.includes("haze")) return "fog";
  if (c.includes("overcast") || c.includes("cloudy")) {
    return c.includes("partly") ? "partly-cloudy" : "cloudy";
  }
  return "clear";
}

function getWeatherAtmosphere(kind: WeatherKind, isDay: boolean) {
  if (!isDay) {
    return {
      bg: "linear-gradient(135deg, #0f172a 0%, #162a3d 48%, #134e4a 100%)",
      glow: "radial-gradient(circle at 82% 18%, rgba(56,189,248,0.22), transparent 45%), radial-gradient(circle at 18% 85%, rgba(20,184,166,0.20), transparent 50%)",
      isDarkText: false,
    };
  }
  switch (kind) {
    case "clear":
      return {
        bg: "linear-gradient(135deg, #e0f2fe 0%, #bae6fd 42%, #fef3c7 100%)",
        glow: "radial-gradient(circle at 14% 20%, rgba(251,191,36,0.42), transparent 42%), radial-gradient(circle at 88% 80%, rgba(14,165,233,0.22), transparent 50%)",
        isDarkText: true,
      };
    case "partly-cloudy":
      return {
        bg: "linear-gradient(135deg, #dbeafe 0%, #e7f0f5 52%, #f5f2e8 100%)",
        glow: "radial-gradient(circle at 16% 18%, rgba(251,191,36,0.28), transparent 42%), radial-gradient(circle at 85% 22%, rgba(15,118,110,0.14), transparent 48%)",
        isDarkText: true,
      };
    case "rain":
    case "drizzle":
      return {
        bg: "linear-gradient(135deg, #1e293b 0%, #274055 50%, #155e63 100%)",
        glow: "radial-gradient(circle at 20% 15%, rgba(125,211,252,0.22), transparent 46%), radial-gradient(circle at 86% 84%, rgba(20,184,166,0.22), transparent 48%)",
        isDarkText: false,
      };
    case "storm":
      return {
        bg: "linear-gradient(135deg, #0f172a 0%, #1f2937 52%, #312e81 100%)",
        glow: "radial-gradient(circle at 24% 18%, rgba(250,204,21,0.18), transparent 36%), radial-gradient(circle at 82% 76%, rgba(99,102,241,0.24), transparent 48%)",
        isDarkText: false,
      };
    case "snow":
      return {
        bg: "linear-gradient(135deg, #e2e8f0 0%, #eef2f6 52%, #dbeafe 100%)",
        glow: "radial-gradient(circle at 20% 20%, rgba(255,255,255,0.75), transparent 45%), radial-gradient(circle at 84% 78%, rgba(147,197,253,0.35), transparent 52%)",
        isDarkText: true,
      };
    case "fog":
      return {
        bg: "linear-gradient(135deg, #d6dce2 0%, #e5e7e2 55%, #cfd9d6 100%)",
        glow: "radial-gradient(circle at 50% 0%, rgba(255,255,255,0.45), transparent 60%)",
        isDarkText: true,
      };
    default:
      return {
        bg: "linear-gradient(135deg, #cbd5e1 0%, #e2e8f0 50%, #d8e4e2 100%)",
        glow: "radial-gradient(circle at 18% 18%, rgba(15,118,110,0.14), transparent 46%)",
        isDarkText: true,
      };
  }
}

function WeatherArtwork({
  kind,
  isDay,
  size = 84,
}: {
  kind: WeatherKind;
  isDay: boolean;
  size?: number;
}) {
  const uid = useId().replace(/:/g, "");
  const showSun = isDay && (kind === "clear" || kind === "partly-cloudy");
  const showMoon = !isDay && (kind === "clear" || kind === "partly-cloudy");
  const showCloud = kind !== "clear";
  const isStorm = kind === "storm";
  const isRain = kind === "rain" || kind === "drizzle" || kind === "storm";
  const isSnow = kind === "snow";
  const isFog = kind === "fog";
  const rainCount = kind === "drizzle" ? 3 : 5;

  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 96 96"
      fill="none"
      aria-hidden="true"
      className="shrink-0 drop-shadow-md"
    >
      <defs>
        <radialGradient id={`sun-${uid}`} cx="38%" cy="35%" r="65%">
          <stop offset="0%" stopColor="#fef08a" />
          <stop offset="55%" stopColor="#f59e0b" />
          <stop offset="100%" stopColor="#ea580c" />
        </radialGradient>
        <linearGradient id={`moon-${uid}`} x1="20%" y1="15%" x2="80%" y2="85%">
          <stop offset="0%" stopColor="#f8fafc" />
          <stop offset="100%" stopColor="#bae6fd" />
        </linearGradient>
        <linearGradient id={`cloud-top-${uid}`} x1="0%" y1="0%" x2="0%" y2="100%">
          <stop offset="0%" stopColor={isStorm ? "#64748b" : isRain ? "#cbd5e1" : "#ffffff"} />
          <stop offset="100%" stopColor={isStorm ? "#334155" : isRain ? "#64748b" : "#cbd5e1"} />
        </linearGradient>
        <linearGradient id={`cloud-front-${uid}`} x1="0%" y1="0%" x2="0%" y2="100%">
          <stop offset="0%" stopColor={isStorm ? "#475569" : isRain ? "#94a3b8" : "#f8fafc"} />
          <stop offset="100%" stopColor={isStorm ? "#1e293b" : isRain ? "#475569" : "#94a3b8"} />
        </linearGradient>
        <linearGradient id={`rain-${uid}`} x1="0%" y1="0%" x2="0%" y2="100%">
          <stop offset="0%" stopColor="#7dd3fc" stopOpacity="0.95" />
          <stop offset="100%" stopColor="#0284c7" stopOpacity="0.25" />
        </linearGradient>
      </defs>

      {showSun ? (
        <g className={kind === "clear" ? "wx-anim-spin-slow" : ""}>
          <circle
            cx={kind === "clear" ? 48 : 34}
            cy={kind === "clear" ? 48 : 34}
            r={kind === "clear" ? 28 : 20}
            fill="#fbbf24"
            opacity="0.22"
          />
          {Array.from({ length: 8 }).map((_, i) => {
            const cx = kind === "clear" ? 48 : 34;
            const cy = kind === "clear" ? 48 : 34;
            const r1 = kind === "clear" ? 23 : 16;
            const r2 = kind === "clear" ? 31 : 22;
            const a = (i * Math.PI) / 4;
            return (
              <line
                key={i}
                x1={cx + Math.cos(a) * r1}
                y1={cy + Math.sin(a) * r1}
                x2={cx + Math.cos(a) * r2}
                y2={cy + Math.sin(a) * r2}
                stroke="#f59e0b"
                strokeWidth="3"
                strokeLinecap="round"
              />
            );
          })}
          <circle
            cx={kind === "clear" ? 48 : 34}
            cy={kind === "clear" ? 48 : 34}
            r={kind === "clear" ? 18 : 13}
            fill={`url(#sun-${uid})`}
          />
        </g>
      ) : null}

      {showMoon ? (
        <g>
          <path
            d={
              kind === "clear"
                ? "M56 26A22 22 0 1 0 70 60 18 18 0 0 1 56 26Z"
                : "M38 18A15 15 0 1 0 49 41 12 12 0 0 1 38 18Z"
            }
            fill={`url(#moon-${uid})`}
          />
          <circle cx="24" cy="24" r="1.8" fill="#fef08a" className="wx-anim-twinkle" />
          <circle cx="72" cy="28" r="1.5" fill="#e0f2fe" className="wx-anim-twinkle" style={{ animationDelay: "0.7s" }} />
          <circle cx="64" cy="18" r="1.2" fill="#fef9c3" className="wx-anim-twinkle" style={{ animationDelay: "1.4s" }} />
        </g>
      ) : null}

      {showCloud ? (
        <g>
          <path
            d="M36 48a14 14 0 0 1 26-7 11 11 0 0 1 13 11H28a9 9 0 0 1 8-4Z"
            fill={`url(#cloud-top-${uid})`}
            opacity="0.72"
            className="wx-anim-drift"
          />
          <path
            d="M27 64h44a12 12 0 0 0 2-23.8 16 16 0 0 0-30.8-4.4A11 11 0 0 0 27 64Z"
            fill={`url(#cloud-front-${uid})`}
            className="wx-anim-float"
          />
        </g>
      ) : null}

      {isRain ? (
        <g>
          {Array.from({ length: rainCount }).map((_, i) => {
            const x = 30 + i * (rainCount === 3 ? 16 : 9);
            return (
              <line
                key={i}
                x1={x}
                y1={66}
                x2={x - 3}
                y2={75}
                stroke={`url(#rain-${uid})`}
                strokeWidth="2.6"
                strokeLinecap="round"
                className="wx-anim-rain"
                style={{ animationDelay: `${i * 0.24}s` }}
              />
            );
          })}
        </g>
      ) : null}

      {isSnow ? (
        <g>
          {[32, 46, 60].map((x, i) => (
            <circle
              key={i}
              cx={x}
              cy={69}
              r={i === 1 ? 3 : 2.3}
              fill="#e0f2fe"
              className="wx-anim-snow"
              style={{ animationDelay: `${i * 0.75}s` }}
            />
          ))}
        </g>
      ) : null}

      {isStorm ? (
        <polygon
          points="49,60 41,73 48,73 44,85 57,69 50,69 54,60"
          fill="#facc15"
          className="wx-anim-bolt"
        />
      ) : null}

      {isFog ? (
        <g opacity="0.78">
          <rect x="18" y="66" width="56" height="4" rx="2" fill="#94a3b8" className="wx-anim-drift" />
          <rect
            x="24"
            y="74"
            width="48"
            height="3.5"
            rx="1.75"
            fill="#cbd5e1"
            className="wx-anim-drift"
            style={{ animationDelay: "1.1s" }}
          />
        </g>
      ) : null}
    </svg>
  );
}

function WeatherMiniIcon({ code, condition }: { code?: number; condition?: string }) {
  const kind = getWeatherKind(code, condition);
  switch (kind) {
    case "clear":
      return (
        <svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true" className="mx-auto">
          <circle cx="12" cy="12" r="5" fill="#f59e0b" />
          <path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M19.1 4.9L17 7M7 17l-2.1 2.1" stroke="#f59e0b" strokeWidth="1.8" strokeLinecap="round" />
        </svg>
      );
    case "partly-cloudy":
      return (
        <svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true" className="mx-auto">
          <circle cx="9" cy="9" r="4" fill="#f59e0b" />
          <path d="M8 18h9a4 4 0 0 0 .5-7.9A5 5 0 0 0 8 11.4 3.5 3.5 0 0 0 8 18Z" fill="#94a3b8" />
        </svg>
      );
    case "rain":
    case "drizzle":
      return (
        <svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true" className="mx-auto">
          <path d="M6 15h11a4 4 0 0 0 .6-7.9A5 5 0 0 0 8 8.4 3.5 3.5 0 0 0 6 15Z" fill="#64748b" />
          <path d="M9 17l-1 3M13 17l-1 3M17 17l-1 3" stroke="#0284c7" strokeWidth="1.8" strokeLinecap="round" />
        </svg>
      );
    case "storm":
      return (
        <svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true" className="mx-auto">
          <path d="M6 14h11a4 4 0 0 0 .6-7.9A5 5 0 0 0 8 7.4 3.5 3.5 0 0 0 6 14Z" fill="#475569" />
          <polygon points="12,13 9,18 12,18 11,22 16,16 13,16" fill="#eab308" />
        </svg>
      );
    case "snow":
      return (
        <svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true" className="mx-auto">
          <path d="M6 14h11a4 4 0 0 0 .6-7.9A5 5 0 0 0 8 7.4 3.5 3.5 0 0 0 6 14Z" fill="#94a3b8" />
          <circle cx="9" cy="18" r="1.4" fill="#38bdf8" />
          <circle cx="13" cy="19.5" r="1.4" fill="#38bdf8" />
          <circle cx="16.5" cy="17.5" r="1.4" fill="#38bdf8" />
        </svg>
      );
    default:
      return (
        <svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true" className="mx-auto">
          <path d="M6 17h11a4 4 0 0 0 .6-7.9A5 5 0 0 0 8 10.4 3.5 3.5 0 0 0 6 17Z" fill="#94a3b8" />
        </svg>
      );
  }
}

function toDisplayTemp(tempC: number, unit: "C" | "F"): string {
  const val = unit === "F" ? (tempC * 9) / 5 + 32 : tempC;
  return `${Math.round(val)}°${unit}`;
}

function WeatherWidgetRenderer(initial: WeatherWidgetData) {
  const [data, setData] = useState<WeatherWidgetData>(initial);
  const [unit, setUnit] = useState<"C" | "F">("C");
  const [cityInput, setCityInput] = useState("");
  const [loading, setLoading] = useState(false);

  const handleCitySearch = async (e: React.FormEvent) => {
    e.preventDefault();
    const q = cityInput.trim();
    if (!q) return;
    setLoading(true);
    try {
      const resp = await fetchWithAuth(
        `/workspace/briefing/weather?city=${encodeURIComponent(q)}`,
        { method: "GET" },
      );
      if (resp.ok) {
        const next = (await resp.json()) as WeatherWidgetData | null;
        if (next && next.city) {
          setData(next);
          setCityInput("");
        }
      }
    } finally {
      setLoading(false);
    }
  };

  const kind = getWeatherKind(data.weather_code, data.condition);
  const isDay = data.is_day !== false;
  const atm = getWeatherAtmosphere(kind, isDay);
  const darkSurface = !atm.isDarkText;

  const hourly = Array.isArray(data.hourly) ? data.hourly : [];
  const hourlyChart = hourly.map((h) => ({
    name: h.label,
    Temp: unit === "F" ? Math.round(((h.temp_c || 0) * 9) / 5 + 32) : h.temp_c || 0,
  }));
  const daily = Array.isArray(data.daily) ? data.daily : [];
  const weekMin = daily.length ? Math.min(...daily.map((d) => Number(d.min_c ?? 0))) : 0;
  const weekMax = daily.length ? Math.max(...daily.map((d) => Number(d.max_c ?? 1))) : 1;
  const weekSpan = Math.max(weekMax - weekMin, 1);

  const scopeClass = darkSurface ? "wx-atmos-dark" : "wx-atmos-light";

  return (
    <StreamReveal>
      <div
        className={`${scopeClass} relative w-full overflow-hidden rounded-2xl border p-4 shadow-sm sm:p-5`}
        style={{ background: `${atm.glow}, ${atm.bg}` }}
      >
        {/* Top atmospheric hero + controls */}
        <div className="relative flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3.5">
            <WeatherArtwork kind={kind} isDay={isDay} size={82} />
            <div>
              <div className="flex flex-wrap items-baseline gap-2.5">
                <span className="wx-text-strong text-3xl font-bold tracking-tight tabular-nums sm:text-4xl">
                  {toDisplayTemp(Number(data.temp_c || 0), unit)}
                </span>
                <span className="wx-text-strong text-base font-semibold">{data.city}</span>
              </div>
              <div className="wx-text-muted mt-0.5 text-xs font-medium">
                {data.condition} · Feels like {toDisplayTemp(Number(data.feels_like_c || 0), unit)}
              </div>
              <div className="wx-glass-tile mt-1.5 inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-[10px] font-medium">
                <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" />
                Live Open-Meteo Forecast
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <form onSubmit={handleCitySearch} className="flex items-center gap-1.5">
              <div className="relative">
                <Search
                  size={12}
                  className="wx-text-muted pointer-events-none absolute top-1/2 left-2.5 -translate-y-1/2"
                />
                <input
                  value={cityInput}
                  onChange={(e) => setCityInput(e.target.value)}
                  placeholder="Switch city…"
                  className="wx-input h-8 w-36 rounded-lg pr-2 pl-7 text-xs focus:outline-none sm:w-44"
                />
              </div>
              <button
                type="submit"
                disabled={loading}
                className="wx-glass-tile h-8 rounded-lg px-2.5 text-[11px] font-semibold transition hover:opacity-90 disabled:opacity-50"
              >
                {loading ? "…" : "Go"}
              </button>
            </form>

            <div className="wx-glass-tile inline-flex rounded-lg p-0.5 text-[11px] font-semibold">
              {(["C", "F"] as const).map((u) => (
                <button
                  key={u}
                  type="button"
                  data-active={unit === u ? "true" : "false"}
                  onClick={() => setUnit(u)}
                  className="wx-unit-btn rounded-md px-2.5 py-1 transition"
                >
                  °{u}
                </button>
              ))}
            </div>
          </div>
        </div>

        {/* Lower forecasting grid */}
        <div className="relative mt-4 grid gap-4 xl:grid-cols-12">
          <div className="space-y-3 xl:col-span-6">
            <div className="grid grid-cols-3 gap-2">
              <div className="wx-glass-tile rounded-xl p-2.5 text-xs">
                <div className="wx-text-muted flex items-center gap-1 text-[10px]">
                  <Droplets size={11} className={darkSurface ? "text-sky-300" : "text-[#0f766e]"} /> Humidity
                </div>
                <div className="wx-text-strong mt-0.5 text-sm font-bold tabular-nums">
                  {data.humidity}%
                </div>
              </div>
              <div className="wx-glass-tile rounded-xl p-2.5 text-xs">
                <div className="wx-text-muted flex items-center gap-1 text-[10px]">
                  <Wind size={11} className={darkSurface ? "text-teal-300" : "text-[#0f766e]"} /> Wind
                </div>
                <div className="wx-text-strong mt-0.5 text-sm font-bold tabular-nums">
                  {data.wind_kmh} km/h
                </div>
              </div>
              <div className="wx-glass-tile rounded-xl p-2.5 text-xs">
                <div className="wx-text-muted flex items-center gap-1 text-[10px]">
                  <Sun size={11} className={darkSurface ? "text-amber-300" : "text-amber-600"} /> Max UV
                </div>
                <div className="wx-text-strong mt-0.5 text-sm font-bold tabular-nums">
                  {data.uv_max}
                </div>
              </div>
            </div>

            {daily.length > 0 ? (
              <div className="wx-glass-tile rounded-xl p-2.5">
                <div className="wx-text-muted mb-2 text-[10px] font-semibold tracking-wide uppercase">
                  7-Day Outlook
                </div>
                <div className="grid grid-cols-4 gap-1.5 sm:grid-cols-7">
                  {daily.map((d, idx) => {
                    const dt = new Date(`${d.date}T12:00:00`);
                    const dayLabel = Number.isNaN(dt.getTime())
                      ? d.date.slice(5)
                      : dt.toLocaleDateString([], { weekday: "short" });
                    const leftPct = ((Number(d.min_c ?? 0) - weekMin) / weekSpan) * 100;
                    const widthPct = Math.max(
                      12,
                      ((Number(d.max_c ?? 0) - Number(d.min_c ?? 0)) / weekSpan) * 100,
                    );
                    return (
                      <div
                        key={`${d.date}-${idx}`}
                        className="wx-day-tile rounded-lg px-1.5 py-2 text-center text-[10px]"
                      >
                        <div className="wx-text-muted font-semibold">{dayLabel}</div>
                        <div className="my-1">
                          <WeatherMiniIcon code={d.weather_code} condition={d.condition} />
                        </div>
                        <div className="wx-text-strong font-bold tabular-nums">
                          {toDisplayTemp(Number(d.max_c || 0), unit)}
                        </div>
                        <div className="wx-range-track mx-auto my-1 h-1.5 w-full overflow-hidden rounded-full">
                          <div
                            className="h-full rounded-full"
                            style={{
                              marginLeft: `${Math.min(Math.max(leftPct, 0), 88)}%`,
                              width: `${Math.min(widthPct, 100 - Math.min(Math.max(leftPct, 0), 88))}%`,
                              background: "linear-gradient(90deg, #38bdf8 0%, #f59e0b 100%)",
                            }}
                          />
                        </div>
                        <div className="wx-text-muted tabular-nums">
                          {toDisplayTemp(Number(d.min_c || 0), unit)}
                        </div>
                        {typeof d.rain_pct === "number" && d.rain_pct > 0 ? (
                          <div className="wx-text-rain mt-0.5 text-[9px] font-medium">
                            {d.rain_pct}%
                          </div>
                        ) : null}
                      </div>
                    );
                  })}
                </div>
              </div>
            ) : null}
          </div>

          {hourlyChart.length > 0 ? (
            <div className="wx-glass-tile space-y-2 rounded-xl p-3 xl:col-span-6">
              <div className="flex items-center justify-between">
                <span className="wx-text-strong text-[11px] font-semibold">
                  Next 12 Hours (°{unit})
                </span>
                <span className="wx-text-muted text-[10px]">Temperature & rain chance</span>
              </div>
              <div className="wx-chart-shell overflow-hidden rounded-lg px-2 py-1.5">
                <AreaChart
                  data={hourlyChart}
                  categoryKey="name"
                  variant="natural"
                  customPalette={[darkSurface ? "#5eead4" : "#0f766e"]}
                />
              </div>
              <div className="grid grid-cols-12 items-end gap-1 pt-1">
                {hourly.slice(0, 12).map((h, idx) => {
                  const pct = Math.max(0, Math.min(100, Number(h.rain_pct ?? 0)));
                  return (
                    <div key={`${h.label}-${idx}`} className="flex flex-col items-center gap-0.5" title={`${h.label}: ${pct}% rain`}>
                      <div className="wx-range-track flex h-7 w-full items-end overflow-hidden rounded-sm">
                        <div
                          className="w-full rounded-sm transition-all"
                          style={{
                            height: `${Math.max(pct, pct > 0 ? 14 : 4)}%`,
                            background: pct > 0 ? "linear-gradient(180deg, #38bdf8, #0284c7)" : "transparent",
                          }}
                        />
                      </div>
                      <span className="wx-text-muted text-[8px] tabular-nums">
                        {h.label.slice(0, 2)}
                      </span>
                    </div>
                  );
                })}
              </div>
            </div>
          ) : null}
        </div>
      </div>
    </StreamReveal>
  );
}

export const WeatherWidgetBlockComponent = defineComponent({
  name: "WeatherWidgetBlock",
  description: "Interactive live weather widget with realistic animated SVG vector, atmospheric background, °C/°F toggle, city switcher, 12-hour area chart + rain probability, and 7-day thermal range forecast.",
  props: z.object({
    city: z.string(),
    condition: z.string(),
    temp_c: z.number(),
    feels_like_c: z.number(),
    humidity: z.number(),
    wind_kmh: z.number(),
    uv_max: z.number(),
    hourly: z.array(
      z.object({
        label: z.string(),
        temp_c: z.number(),
        rain_pct: z.number().optional(),
      }),
    ),
    daily: z.array(
      z.object({
        date: z.string(),
        max_c: z.number(),
        min_c: z.number(),
        rain_pct: z.number().optional(),
        weather_code: z.number().optional(),
        condition: z.string().optional(),
      }),
    ),
    weather_code: z.number().optional(),
    is_day: z.boolean().optional(),
  }),
  component: ({ props }) => <WeatherWidgetRenderer {...props} />,
});
