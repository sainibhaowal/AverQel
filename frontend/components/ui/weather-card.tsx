"use client";

import type React from "react";
import { useMemo, useState } from "react";
import {
  ChevronDown,
  MapPin,
  Sunrise,
  Sunset,
  Thermometer,
} from "lucide-react";

import { WeatherDetailItem } from "@/components/ui/weather-detail-item";
import {
  CloudAngledRainIcon,
  CloudAngledZapIcon,
  CloudFogIcon,
  CloudIcon,
  CloudLittleRainIcon,
  CloudSnowIcon,
  DropletIcon,
  FastWindIcon,
  Moon02Icon,
  Sun03Icon,
  Tornado02Icon,
  VisionIcon,
} from "@/components/ui/weather-icons";
import { cn } from "@/lib/utils";

export interface WeatherLocation {
  city: string;
  country: string | null;
  region: string | null;
}

export interface WeatherMain {
  temp: number;
  feels_like: number;
  temp_min: number;
  temp_max: number;
  pressure: number;
  humidity: number;
}

export interface WeatherWind {
  speed: number;
  deg: number;
}

export interface WeatherCondition {
  id: number;
  main: string;
  description: string;
  icon: string;
}

export interface WeatherSys {
  country: string;
  sunrise: number;
  sunset: number;
}

export interface ForecastDay {
  date: string;
  timestamp: number;
  temp_min: number;
  temp_max: number;
  humidity: number;
  weather: {
    main: string;
    description: string;
    icon: string;
  };
}

export interface WeatherData {
  coord?: {
    lon: number;
    lat: number;
  };
  weather: WeatherCondition[];
  main: WeatherMain;
  visibility?: number;
  wind: WeatherWind;
  dt: number;
  sys: WeatherSys;
  timezone: number;
  name: string;
  location: WeatherLocation;
  forecast?: ForecastDay[];
}

export interface WeatherCardProps {
  weatherData: WeatherData;
  className?: string;
  showForecast?: boolean;
  showDetails?: boolean;
  defaultUnit?: "celsius" | "fahrenheit";
}

function formatTime(timestamp: number, timezone: number): string {
  const date = new Date((timestamp + timezone) * 1000);
  return date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function celsiusToFahrenheit(celsius: number): number {
  return (celsius * 9) / 5 + 32;
}

function getDayOfWeek(dateStr: string): string {
  const date = new Date(dateStr);
  if (Number.isNaN(date.getTime())) return dateStr;
  return date.toLocaleDateString("en-US", { weekday: "long" });
}

function getWeatherIcon(main: string, className = "", fill = "") {
  switch (main.toLowerCase()) {
    case "thunderstorm":
      return <CloudAngledZapIcon className={className} color={fill} />;
    case "drizzle":
      return <CloudLittleRainIcon className={className} color={fill} />;
    case "rain":
      return <CloudAngledRainIcon className={className} color={fill} />;
    case "snow":
      return <CloudSnowIcon className={className} color={fill} />;
    case "haze":
      return <Sun03Icon className={className} color={fill} />;
    case "mist":
    case "smoke":
    case "dust":
    case "sand":
    case "ash":
    case "squall":
    case "fog":
      return <CloudFogIcon className={className} color={fill} />;
    case "tornado":
      return <Tornado02Icon className={className} color={fill} />;
    case "clear":
      return <Sun03Icon className={className} fill={fill} color={fill} />;
    case "clouds":
    default:
      return <CloudIcon className={className} color="#E5E7EB" />;
  }
}

export const WeatherCard: React.FC<WeatherCardProps> = ({
  weatherData,
  className,
  showForecast = true,
  showDetails = true,
  defaultUnit = "celsius",
}) => {
  const [useFahrenheit, setUseFahrenheit] = useState(
    defaultUnit === "fahrenheit",
  );
  const [unitMenuOpen, setUnitMenuOpen] = useState(false);
  const [forecastExpanded, setForecastExpanded] = useState(true);
  const [detailsExpanded, setDetailsExpanded] = useState(false);

  const temp = weatherData.main.temp;
  const feelsLike = weatherData.main.feels_like;
  const weatherId = weatherData.weather[0]?.id ?? 800;
  const sunriseTime = formatTime(weatherData.sys.sunrise, weatherData.timezone);
  const sunsetTime = formatTime(weatherData.sys.sunset, weatherData.timezone);

  const displayTemp = useFahrenheit
    ? Math.round(celsiusToFahrenheit(temp))
    : Math.round(temp);
  const displayFeelsLike = useFahrenheit
    ? Math.round(celsiusToFahrenheit(feelsLike))
    : Math.round(feelsLike);

  const weatherTheme = useMemo(() => {
    if (weatherId >= 200 && weatherId < 300) {
      return {
        name: "Thunderstorm",
        icon: <CloudAngledZapIcon className="h-14 w-14" color="#FCD34D" />,
        gradient: "bg-gradient-to-br from-slate-800/90 to-purple-900/90",
        colorCode: "#FCD34D",
      };
    }
    if (weatherId >= 300 && weatherId < 400) {
      return {
        name: "Drizzle",
        icon: <CloudLittleRainIcon className="h-14 w-14" color="#93C5FD" />,
        gradient: "bg-gradient-to-br from-slate-700/90 to-blue-800/90",
        colorCode: "#93C5FD",
      };
    }
    if (weatherId >= 500 && weatherId < 600) {
      return {
        name: "Rain",
        icon: <CloudAngledRainIcon className="h-14 w-14" color="#60A5FA" />,
        gradient: "bg-gradient-to-br from-slate-800/90 to-blue-900/90",
        colorCode: "#60A5FA",
      };
    }
    if (weatherId >= 600 && weatherId < 700) {
      return {
        name: "Snow",
        icon: <CloudSnowIcon className="h-14 w-14" color="#E0F2FE" />,
        gradient: "bg-gradient-to-br from-slate-500/90 to-indigo-700/90",
        colorCode: "#E0F2FE",
      };
    }
    if (weatherId >= 700 && weatherId < 800) {
      if (weatherId === 701) {
        return {
          name: "Mist",
          icon: <CloudFogIcon className="h-14 w-14" color="#D1D5DB" />,
          gradient: "bg-gradient-to-br from-slate-500/90 to-slate-700/90",
          colorCode: "#D1D5DB",
        };
      }
      if (weatherId === 711) {
        return {
          name: "Smoke",
          icon: <CloudFogIcon className="h-14 w-14" color="#9CA3AF" />,
          gradient: "bg-gradient-to-br from-gray-600/90 to-gray-800/90",
          colorCode: "#9CA3AF",
        };
      }
      if (weatherId === 721) {
        return {
          name: "Haze",
          icon: <Sun03Icon className="h-14 w-14" color="#FDE68A" />,
          gradient: "bg-gradient-to-br from-amber-500/90 to-amber-700/90",
          colorCode: "#FDE68A",
        };
      }
      if (weatherId === 731 || weatherId === 761) {
        return {
          name: "Dust",
          icon: <CloudFogIcon className="h-14 w-14" color="#FEF08A" />,
          gradient: "bg-gradient-to-br from-yellow-600/90 to-amber-800/90",
          colorCode: "#FEF08A",
        };
      }
      if (weatherId === 741) {
        return {
          name: "Fog",
          icon: <CloudFogIcon className="h-14 w-14" color="#D1D5DB" />,
          gradient: "bg-gradient-to-br from-gray-500/90 to-gray-700/90",
          colorCode: "#D1D5DB",
        };
      }
      if (weatherId === 751) {
        return {
          name: "Sand",
          icon: <CloudFogIcon className="h-14 w-14" color="#FDBA74" />,
          gradient: "bg-gradient-to-br from-orange-500/90 to-orange-700/90",
          colorCode: "#FDBA74",
        };
      }
      if (weatherId === 762) {
        return {
          name: "Volcanic Ash",
          icon: <CloudFogIcon className="h-14 w-14" color="#D4D4D8" />,
          gradient: "bg-gradient-to-br from-zinc-600/90 to-zinc-800/90",
          colorCode: "#D4D4D8",
        };
      }
      if (weatherId === 771) {
        return {
          name: "Squall",
          icon: <FastWindIcon className="h-14 w-14" color="#93C5FD" />,
          gradient: "bg-gradient-to-br from-blue-600/90 to-blue-800/90",
          colorCode: "#93C5FD",
        };
      }
      if (weatherId === 781) {
        return {
          name: "Tornado",
          icon: <Tornado02Icon className="h-14 w-14" color="#CBD5E1" />,
          gradient: "bg-gradient-to-br from-slate-700/90 to-slate-900/90",
          colorCode: "#CBD5E1",
        };
      }
      return {
        name: "Atmosphere",
        icon: <CloudFogIcon className="h-14 w-14" color="#D1D5DB" />,
        gradient: "bg-gradient-to-br from-slate-500/90 to-slate-700/90",
        colorCode: "#D1D5DB",
      };
    }
    if (weatherId === 800) {
      return {
        name: "Clear",
        icon: <Sun03Icon className="h-14 w-14" color="#FBBF24" />,
        gradient: "bg-gradient-to-br from-amber-500/90 to-orange-600/90",
        colorCode: "#FDE68A",
      };
    }
    if (weatherId >= 801 && weatherId <= 802) {
      return {
        name: "Partly Cloudy",
        icon: <CloudIcon className="h-14 w-14" color="#E5E7EB" />,
        gradient: "bg-gradient-to-br from-sky-500/90 to-blue-700/90",
        colorCode: "#E5E7EB",
      };
    }
    return {
      name: "Cloudy",
      icon: <CloudIcon className="h-14 w-14" color="#E5E7EB" />,
      gradient: "bg-gradient-to-br from-slate-600/90 to-slate-800/90",
      colorCode: "#E5E7EB",
    };
  }, [weatherId]);

  return (
    <div
      className={cn(
        "relative w-full overflow-hidden rounded-3xl p-6 shadow-lg backdrop-blur-sm sm:max-w-md",
        weatherTheme.gradient,
        className,
      )}
      data-weather-card="true"
      data-weather-condition={weatherTheme.name}
    >
      {/* Location Info & Unit Switcher */}
      <div className="mb-3 flex items-start justify-between gap-4">
        <div className="flex items-start">
          <MapPin className="mt-1 mr-2 h-5 w-5 shrink-0 text-white" />
          <div>
            <h2 className="text-xl font-bold text-white">
              {weatherData.location.city}
              {weatherData.location.region ? `, ${weatherData.location.region}` : ""}
            </h2>
            {weatherData.location.country && (
              <p className="text-xs font-medium text-white/80">
                {weatherData.location.country}
              </p>
            )}
          </div>
        </div>

        <div className="relative">
          <button
            type="button"
            onClick={() => setUnitMenuOpen((prev) => !prev)}
            className="flex h-8 w-8 items-center justify-center rounded-full bg-white/15 text-white transition-colors hover:bg-white/25"
            aria-label="Temperature settings"
          >
            <Thermometer className="h-4 w-4" />
          </button>

          {unitMenuOpen && (
            <div className="absolute right-0 z-20 mt-2 w-36 rounded-xl border border-zinc-700 bg-zinc-900 p-2 text-white shadow-xl">
              <p className="px-1.5 pb-1.5 text-[11px] font-semibold text-zinc-400">
                Temperature Unit
              </p>
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => {
                    setUseFahrenheit(true);
                    setUnitMenuOpen(false);
                  }}
                  className={cn(
                    "flex-1 rounded-lg px-2 py-1 text-xs font-semibold transition-colors",
                    useFahrenheit
                      ? "bg-sky-500 text-white"
                      : "bg-zinc-800 text-zinc-300 hover:bg-zinc-700",
                  )}
                >
                  °F
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setUseFahrenheit(false);
                    setUnitMenuOpen(false);
                  }}
                  className={cn(
                    "flex-1 rounded-lg px-2 py-1 text-xs font-semibold transition-colors",
                    !useFahrenheit
                      ? "bg-sky-500 text-white"
                      : "bg-zinc-800 text-zinc-300 hover:bg-zinc-700",
                  )}
                >
                  °C
                </button>
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Main Weather Display */}
      <div className="mb-2 flex items-center justify-between gap-4">
        <div className="flex items-center justify-center">{weatherTheme.icon}</div>
        <div>
          <div className="flex items-baseline">
            <span className="text-4xl font-bold text-white">{displayTemp}°</span>
            <span className="ml-1 text-sm font-medium text-white/85">
              {useFahrenheit ? "F" : "C"}
            </span>
          </div>
          <p className="text-xs font-medium text-white/85">
            Feels like: {displayFeelsLike}°
          </p>
        </div>
        <p className="text-right font-medium capitalize text-white">
          {weatherData.weather[0]?.description ?? weatherTheme.name}
        </p>
      </div>

      {/* Weekly Forecast */}
      {showForecast &&
        weatherData.forecast &&
        weatherData.forecast.length > 0 && (
          <div className="mt-4">
            <button
              type="button"
              onClick={() => setForecastExpanded(!forecastExpanded)}
              className="mb-2 flex w-full items-center justify-between text-sm font-medium text-white"
            >
              <span>Weekly Forecast</span>
              <ChevronDown
                className={cn(
                  "h-4 w-4 transition-transform",
                  forecastExpanded && "rotate-180",
                )}
              />
            </button>
            {forecastExpanded && (
              <div className="space-y-2 pb-1">
                {weatherData.forecast.map((day, idx) => {
                  const dayTemp = useFahrenheit
                    ? Math.round(celsiusToFahrenheit(day.temp_max))
                    : Math.round(day.temp_max);
                  const nightTemp = useFahrenheit
                    ? Math.round(celsiusToFahrenheit(day.temp_min))
                    : Math.round(day.temp_min);

                  return (
                    <div
                      key={`${day.date}-${idx}`}
                      className="flex items-center justify-between rounded-2xl bg-black/15 px-3 py-1.5 text-white"
                    >
                      <div className="flex items-center gap-2">
                        {getWeatherIcon(
                          day.weather.main,
                          "h-6 w-6",
                          weatherTheme.colorCode,
                        )}
                        <span className="text-xs font-semibold text-white">
                          {getDayOfWeek(day.date)}
                        </span>
                      </div>
                      <div className="flex items-center gap-3 text-xs">
                        <div className="flex items-center gap-1">
                          <Sun03Icon
                            className="h-4 w-4"
                            color="#FCD34D"
                            fill="#FCD34D"
                          />
                          <span className="font-semibold text-white">
                            {dayTemp}°
                          </span>
                        </div>
                        <div className="flex items-center gap-1">
                          <Moon02Icon
                            className="h-4 w-4"
                            color="#93C5FD"
                            fill="#93C5FD"
                          />
                          <span className="text-white/80">{nightTemp}°</span>
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        )}

      {/* Additional Weather Details */}
      {showDetails && (
        <div className="mt-4">
          <button
            type="button"
            onClick={() => setDetailsExpanded(!detailsExpanded)}
            className="mb-2 flex w-full items-center justify-between text-sm font-medium text-white"
          >
            <span>Additional Information</span>
            <ChevronDown
              className={cn(
                "h-4 w-4 transition-transform",
                detailsExpanded && "rotate-180",
              )}
            />
          </button>
          {detailsExpanded && (
            <div className="mt-2 grid grid-cols-3 gap-2">
              {[
                {
                  icon: (
                    <FastWindIcon
                      className="h-5 w-5"
                      color={weatherTheme.colorCode}
                    />
                  ),
                  label: "Wind",
                  value: `${weatherData.wind.speed} m/s`,
                  tooltipText: "Wind speed in meters per second",
                },
                {
                  icon: (
                    <DropletIcon
                      className="h-5 w-5"
                      color={weatherTheme.colorCode}
                    />
                  ),
                  label: "Humidity",
                  value: `${weatherData.main.humidity}%`,
                  tooltipText: "Amount of water vapor in the air",
                },
                ...(weatherData.visibility !== undefined
                  ? [
                      {
                        icon: (
                          <VisionIcon
                            className="h-5 w-5"
                            color={weatherTheme.colorCode}
                          />
                        ),
                        label: "Visibility",
                        value: `${(weatherData.visibility / 1000).toFixed(1)} km`,
                        tooltipText: "Maximum visibility distance",
                      },
                    ]
                  : []),
                {
                  icon: (
                    <CloudIcon
                      className="h-5 w-5"
                      color={weatherTheme.colorCode}
                    />
                  ),
                  label: "Pressure",
                  value: `${weatherData.main.pressure} hPa`,
                  tooltipText: "Atmospheric pressure in hectopascals",
                },
                {
                  icon: (
                    <Sunrise
                      className="h-5 w-5"
                      style={{ color: weatherTheme.colorCode }}
                    />
                  ),
                  label: "Sunrise",
                  value: sunriseTime,
                  tooltipText: "Time when the sun rises above the horizon",
                },
                {
                  icon: (
                    <Sunset
                      className="h-5 w-5"
                      style={{ color: weatherTheme.colorCode }}
                    />
                  ),
                  label: "Sunset",
                  value: sunsetTime,
                  tooltipText: "Time when the sun disappears below the horizon",
                },
              ].map((detail, index) => (
                <WeatherDetailItem
                  key={index}
                  icon={detail.icon}
                  label={detail.label}
                  value={detail.value}
                  tooltipText={detail.tooltipText}
                  highlight={weatherTheme.colorCode}
                />
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
};
