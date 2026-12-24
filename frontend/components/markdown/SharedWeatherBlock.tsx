"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { Check, CloudSun, Code2, Copy, Eye } from "lucide-react";

import {
  WeatherCard,
  type WeatherData,
} from "@/components/ui/weather-card";

export interface ParsedWeatherBlockPayload {
  weatherData: WeatherData;
  showForecast: boolean;
  showDetails: boolean;
  defaultUnit: "celsius" | "fahrenheit";
}

function asNumber(value: unknown, fallback: number): number {
  return typeof value === "number" && Number.isFinite(value) ? value : fallback;
}

function asString(value: unknown, fallback: string): string {
  return typeof value === "string" && value.trim().length > 0
    ? value.trim()
    : fallback;
}

export function parseWeatherPayload(
  source: string,
): ParsedWeatherBlockPayload | null {
  const trimmed = source.trim();
  if (!trimmed) return null;

  let parsed: unknown;
  try {
    parsed = JSON.parse(trimmed);
  } catch {
    return null;
  }

  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
    return null;
  }

  const root = parsed as Record<string, unknown>;
  const rawWeather =
    root.weatherData &&
    typeof root.weatherData === "object" &&
    !Array.isArray(root.weatherData)
      ? (root.weatherData as Record<string, unknown>)
      : root;

  const mainObj = rawWeather.main as Record<string, unknown> | undefined;
  if (!mainObj || typeof mainObj.temp !== "number") {
    return null;
  }

  const weatherArr = Array.isArray(rawWeather.weather)
    ? rawWeather.weather
    : [];
  const firstCond =
    weatherArr[0] && typeof weatherArr[0] === "object"
      ? (weatherArr[0] as Record<string, unknown>)
      : {};

  const locObj =
    rawWeather.location && typeof rawWeather.location === "object"
      ? (rawWeather.location as Record<string, unknown>)
      : {};
  const sysObj =
    rawWeather.sys && typeof rawWeather.sys === "object"
      ? (rawWeather.sys as Record<string, unknown>)
      : {};
  const windObj =
    rawWeather.wind && typeof rawWeather.wind === "object"
      ? (rawWeather.wind as Record<string, unknown>)
      : {};

  const cityName = asString(
    locObj.city ?? rawWeather.name ?? rawWeather.city,
    "Current Location",
  );

  const weatherData: WeatherData = {
    coord:
      rawWeather.coord && typeof rawWeather.coord === "object"
        ? (rawWeather.coord as { lon: number; lat: number })
        : undefined,
    weather: [
      {
        id: asNumber(firstCond.id, 800),
        main: asString(firstCond.main, "Clear"),
        description: asString(firstCond.description, "clear sky"),
        icon: asString(firstCond.icon, "01d"),
      },
    ],
    main: {
      temp: mainObj.temp,
      feels_like: asNumber(mainObj.feels_like, mainObj.temp),
      temp_min: asNumber(mainObj.temp_min, mainObj.temp - 2),
      temp_max: asNumber(mainObj.temp_max, mainObj.temp + 2),
      pressure: asNumber(mainObj.pressure, 1013),
      humidity: asNumber(mainObj.humidity, 60),
    },
    visibility:
      typeof rawWeather.visibility === "number"
        ? rawWeather.visibility
        : undefined,
    wind: {
      speed: asNumber(windObj.speed, 3.5),
      deg: asNumber(windObj.deg, 180),
    },
    dt: asNumber(rawWeather.dt, 1699641600),
    sys: {
      country: asString(sysObj.country, ""),
      sunrise: asNumber(sysObj.sunrise, 1699622400),
      sunset: asNumber(sysObj.sunset, 1699660800),
    },
    timezone: asNumber(rawWeather.timezone, 0),
    name: asString(rawWeather.name, cityName),
    location: {
      city: cityName,
      country:
        typeof locObj.country === "string"
          ? locObj.country
          : typeof sysObj.country === "string"
            ? sysObj.country
            : null,
      region: typeof locObj.region === "string" ? locObj.region : null,
    },
    forecast: Array.isArray(rawWeather.forecast)
      ? (rawWeather.forecast as WeatherData["forecast"])
      : undefined,
  };

  return {
    weatherData,
    showForecast:
      typeof root.showForecast === "boolean" ? root.showForecast : true,
    showDetails:
      typeof root.showDetails === "boolean" ? root.showDetails : true,
    defaultUnit: root.defaultUnit === "fahrenheit" ? "fahrenheit" : "celsius",
  };
}

export interface SharedWeatherBlockProps {
  source: string;
  streaming?: boolean;
  defaultPreview?: boolean;
}

export default function SharedWeatherBlock({
  source,
  streaming = false,
  defaultPreview = true,
}: SharedWeatherBlockProps) {
  const payload = useMemo(() => parseWeatherPayload(source), [source]);
  const [viewMode, setViewMode] = useState<"preview" | "code">(
    defaultPreview ? "preview" : "code",
  );
  const [copied, setCopied] = useState(false);
  const copyTimerRef = useRef<number | null>(null);

  const formattedCode = useMemo(() => {
    try {
      return JSON.stringify(JSON.parse(source), null, 2);
    } catch {
      return source;
    }
  }, [source]);

  useEffect(() => {
    return () => {
      if (copyTimerRef.current !== null) {
        window.clearTimeout(copyTimerRef.current);
      }
    };
  }, []);

  if (!payload) {
    if (streaming) {
      return (
        <div className="my-4 rounded-2xl border border-border/70 bg-white/60 p-4 text-xs text-slate-600 backdrop-blur-md dark:border-white/10 dark:bg-white/[0.03] dark:text-zinc-400">
          Rendering weather forecast...
        </div>
      );
    }
    return (
      <pre className="my-4 overflow-auto rounded-xl border border-border/70 bg-slate-950/95 p-4 text-xs leading-6 text-slate-100 dark:border-white/10 dark:bg-black/35">
        <code className="font-mono">{source}</code>
      </pre>
    );
  }

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(source);
      setCopied(true);
      copyTimerRef.current = window.setTimeout(() => setCopied(false), 1600);
    } catch {
      // Ignore clipboard failures in restricted environments.
    }
  };

  return (
    <div
      className="my-4 overflow-hidden rounded-2xl border border-border/80 bg-surface-0/85 shadow-sm backdrop-blur-md dark:border-white/12 dark:bg-white/[0.03]"
      data-weather-block="true"
    >
      <div className="flex flex-nowrap items-center justify-between gap-1.5 border-b border-border/70 bg-surface-1/55 px-3 py-1.5 dark:border-white/10 dark:bg-white/[0.03]">
        <div className="flex items-center gap-2 text-xs font-semibold text-slate-800 dark:text-zinc-200">
          <CloudSun className="h-3.5 w-3.5 text-sky-600 dark:text-sky-400" />
          <span>Weather · {payload.weatherData.location.city}</span>
        </div>

        <div className="flex items-center gap-1.5">
          <div className="inline-flex items-center gap-0.5 rounded-[7px] border border-border/80 bg-surface-1/75 p-0.5 dark:border-white/12 dark:bg-white/[0.04]">
            <button
              type="button"
              onClick={() => setViewMode("preview")}
              className={`inline-flex h-[22px] items-center gap-1 rounded-[5px] px-2 py-0 text-[11px] leading-none font-medium transition-colors ${
                viewMode === "preview"
                  ? "bg-[#0f766e] text-white dark:bg-teal-600"
                  : "text-slate-600 hover:text-slate-900 dark:text-zinc-400 dark:hover:text-zinc-100"
              }`}
            >
              <Eye className="h-3 w-3" />
              <span>Preview</span>
            </button>
            <button
              type="button"
              onClick={() => setViewMode("code")}
              className={`inline-flex h-[22px] items-center gap-1 rounded-[5px] px-2 py-0 text-[11px] leading-none font-medium transition-colors ${
                viewMode === "code"
                  ? "bg-[#0f766e] text-white dark:bg-teal-600"
                  : "text-slate-600 hover:text-slate-900 dark:text-zinc-400 dark:hover:text-zinc-100"
              }`}
            >
              <Code2 className="h-3 w-3" />
              <span>Code</span>
            </button>
          </div>

          <button
            type="button"
            onClick={handleCopy}
            className="inline-flex h-[26px] items-center gap-1 rounded-[6px] border border-border/80 bg-surface-1/75 px-2 py-0 text-[11px] leading-none font-medium text-slate-700 transition-colors hover:bg-surface-0 dark:border-white/12 dark:bg-white/[0.04] dark:text-zinc-300 dark:hover:bg-white/[0.08]"
            aria-label="Copy weather JSON"
          >
            {copied ? (
              <>
                <Check className="h-3 w-3 text-emerald-600 dark:text-emerald-400" />
                <span>Copied</span>
              </>
            ) : (
              <>
                <Copy className="h-3 w-3" />
                <span>Copy</span>
              </>
            )}
          </button>
        </div>
      </div>

      {viewMode === "preview" ? (
        <div className="flex justify-center p-3.5">
          <WeatherCard
            weatherData={payload.weatherData}
            showForecast={payload.showForecast}
            showDetails={payload.showDetails}
            defaultUnit={payload.defaultUnit}
          />
        </div>
      ) : (
        <pre className="max-h-[min(45vh,28rem)] overflow-auto bg-slate-950/95 p-4 text-xs leading-6 text-slate-100 dark:bg-black/40">
          <code className="font-mono">{formattedCode}</code>
        </pre>
      )}
    </div>
  );
}
