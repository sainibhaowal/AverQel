"""Live enrichment helpers for the 7 extended Daily Briefing OpenUI lanes."""

from __future__ import annotations

import asyncio
import base64
import html
import logging
import re
import uuid
from datetime import datetime
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

import httpx
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthContext
from app.automations.models.automation import Automation
from app.core.config import get_settings
from app.deepspace.models.memory.agent_memory import AgentMemory
from app.deepspace.models.schedules.schedule import DeepSpaceSchedule

logger = logging.getLogger(__name__)

_DEFAULT_WEATHER_CITY = "Berlin"
_DEFAULT_NEWS_QUERY = "top world technology business news today"
_WMO_LABELS: dict[int, str] = {
    0: "Clear sky",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Foggy",
    48: "Rime fog",
    51: "Light drizzle",
    53: "Drizzle",
    55: "Heavy drizzle",
    61: "Light rain",
    63: "Rain",
    65: "Heavy rain",
    71: "Light snow",
    73: "Snow",
    75: "Heavy snow",
    80: "Rain showers",
    81: "Showers",
    82: "Heavy showers",
    95: "Thunderstorm",
}


def _iso_or_none(value: object) -> str | None:
    return value.isoformat() if isinstance(value, datetime) else None


def fetch_automations_activity(
    db: Session,
    tenant_id: uuid.UUID | str,
    user_id: uuid.UUID | str,
) -> list[dict[str, Any]]:
    """Return active, paused, and pending_confirmation automations for the user."""
    try:
        t_uuid = tenant_id if isinstance(tenant_id, uuid.UUID) else uuid.UUID(str(tenant_id))
        u_uuid = user_id if isinstance(user_id, uuid.UUID) else uuid.UUID(str(user_id))
        rows = (
            db.execute(
                select(Automation)
                .where(
                    Automation.tenant_id == t_uuid,
                    Automation.user_id == u_uuid,
                    Automation.status != "deleted",
                )
                .order_by(desc(Automation.updated_at))
                .limit(8)
            )
            .scalars()
            .all()
        )
        return [
            {
                "id": str(r.id),
                "name": str(r.name)[:140],
                "status": str(r.status),
                "trigger_kind": str(getattr(r, "trigger_kind", "")),
                "next_run_at": _iso_or_none(r.next_run_at),
            }
            for r in rows
        ]
    except Exception:  # noqa: BLE001 - isolate enrichment failure
        logger.debug("briefing_automations_enrichment_failed", exc_info=True)
        return []


def fetch_memory_context(
    db: Session,
    tenant_id: uuid.UUID | str,
    user_id: uuid.UUID | str,
) -> list[dict[str, Any]]:
    """Return recent active user memories for briefing context."""
    try:
        rows = (
            db.execute(
                select(AgentMemory)
                .where(
                    AgentMemory.tenant_id == str(tenant_id),
                    AgentMemory.user_id == str(user_id),
                    AgentMemory.status == "active",
                )
                .order_by(desc(AgentMemory.updated_at))
                .limit(8)
            )
            .scalars()
            .all()
        )
        return [
            {
                "id": str(r.id),
                "key": str(r.key)[:100],
                "value": str(r.value)[:220],
            }
            for r in rows
        ]
    except Exception:  # noqa: BLE001 - isolate enrichment failure
        logger.debug("briefing_memory_enrichment_failed", exc_info=True)
        return []


def fetch_drafts_ready(
    db: Session,
    tenant_id: uuid.UUID | str,
    user_id: uuid.UUID | str,
) -> dict[str, Any]:
    """Return reply drafts prepared by the morning briefing worker (drafts only)."""
    try:
        sched = db.execute(
            select(DeepSpaceSchedule).where(
                DeepSpaceSchedule.tenant_id == str(tenant_id),
                DeepSpaceSchedule.user_id == str(user_id),
                DeepSpaceSchedule.kind == "daily_briefing",
            )
        ).scalar_one_or_none()
        if sched is None:
            return {"count": 0, "message_ids": []}
        meta = dict(sched.metadata_json or {})
        drafted_ids = meta.get("drafted_message_ids")
        if not isinstance(drafted_ids, list):
            drafted_ids = []
        ids = [str(mid) for mid in drafted_ids if mid]
        return {
            "count": len(ids),
            "message_ids": ids[-10:],
            "last_run_at": sched.last_run_at.isoformat() if sched.last_run_at else None,
        }
    except Exception:  # noqa: BLE001
        logger.debug("briefing_drafts_enrichment_failed", exc_info=True)
        return {"count": 0, "message_ids": []}


async def fetch_live_weather(city: str | None = None) -> dict[str, Any] | None:
    """Fetch free live weather + hourly + 7-day forecast from Open-Meteo (no API key)."""
    query_city = (city or _DEFAULT_WEATHER_CITY).strip()[:80]
    if not query_city:
        query_city = _DEFAULT_WEATHER_CITY

    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(12.0, connect=8.0)) as client:
            geo_resp = await client.get(
                "https://geocoding-api.open-meteo.com/v1/search",
                params={"name": query_city, "count": 1, "language": "en", "format": "json"},
            )
            if geo_resp.status_code != 200:
                return None
            results = (geo_resp.json() or {}).get("results") or []
            if not results:
                return None
            place = results[0]
            lat = place["latitude"]
            lon = place["longitude"]
            resolved_name = ", ".join(p for p in [place.get("name"), place.get("country")] if p)

            wx_resp = await client.get(
                "https://api.open-meteo.com/v1/forecast",
                params={
                    "latitude": lat,
                    "longitude": lon,
                    "current": "temperature_2m,apparent_temperature,relative_humidity_2m,wind_speed_10m,weather_code,is_day",
                    "hourly": "temperature_2m,precipitation_probability",
                    "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,uv_index_max",
                    "timezone": "auto",
                    "forecast_days": 7,
                },
            )
            if wx_resp.status_code != 200:
                return None
            data = wx_resp.json() or {}
            cur = data.get("current") or {}
            hourly = data.get("hourly") or {}
            daily = data.get("daily") or {}

            h_times = list(hourly.get("time") or [])[:12]
            h_temps = list(hourly.get("temperature_2m") or [])[:12]
            h_rain = list(hourly.get("precipitation_probability") or [])[:12]

            d_times = list(daily.get("time") or [])[:7]
            d_max = list(daily.get("temperature_2m_max") or [])[:7]
            d_min = list(daily.get("temperature_2m_min") or [])[:7]
            d_code = list(daily.get("weather_code") or [])[:7]
            d_rain = list(daily.get("precipitation_probability_max") or [])[:7]
            d_uv = list(daily.get("uv_index_max") or [])[:7]

            code = int(cur.get("weather_code") or 0)
            raw_is_day = cur.get("is_day")
            is_day = bool(int(raw_is_day)) if isinstance(raw_is_day, int | str) else True
            return {
                "city": resolved_name or query_city,
                "temp_c": round(float(cur.get("temperature_2m") or 0), 1),
                "feels_like_c": round(float(cur.get("apparent_temperature") or 0), 1),
                "humidity": int(cur.get("relative_humidity_2m") or 0),
                "wind_kmh": round(float(cur.get("wind_speed_10m") or 0), 1),
                "uv_max": round(float(d_uv[0]), 1) if d_uv and d_uv[0] is not None else 0,
                "condition": _WMO_LABELS.get(code, "Clear"),
                "weather_code": code,
                "is_day": is_day,
                "hourly": [
                    {
                        "label": str(t).split("T")[-1][:5],
                        "temp_c": round(float(h_temps[i]), 1) if i < len(h_temps) else 0,
                        "rain_pct": (
                            int(h_rain[i]) if i < len(h_rain) and h_rain[i] is not None else 0
                        ),
                    }
                    for i, t in enumerate(h_times)
                ],
                "daily": [
                    {
                        "date": str(d),
                        "max_c": round(float(d_max[i]), 1) if i < len(d_max) else 0,
                        "min_c": round(float(d_min[i]), 1) if i < len(d_min) else 0,
                        "rain_pct": (
                            int(d_rain[i]) if i < len(d_rain) and d_rain[i] is not None else 0
                        ),
                        "weather_code": (
                            int(d_code[i]) if i < len(d_code) and d_code[i] is not None else 0
                        ),
                        "condition": (
                            _WMO_LABELS.get(int(d_code[i]), "Clear")
                            if i < len(d_code) and d_code[i] is not None
                            else "Clear"
                        ),
                    }
                    for i, d in enumerate(d_times)
                ],
            }
    except Exception:  # noqa: BLE001 - weather lane gracefully skips if offline/slow
        logger.debug("briefing_weather_fetch_failed city=%s", query_city, exc_info=True)
        return None


_META_IMAGE_RE = re.compile(
    r'<meta[^>]+(?:property|name)=["\'](?:og:image|og:image:secure_url|twitter:image)["\'][^>]+content=["\']([^"\']+)["\']',
    re.IGNORECASE,
)
_META_IMAGE_REV_RE = re.compile(
    r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\'](?:og:image|og:image:secure_url|twitter:image)["\']',
    re.IGNORECASE,
)


def _is_valid_http_url(url: str) -> bool:
    parsed = urlparse(url)
    return parsed.scheme in {"https", "http"} and bool(parsed.netloc) and "." in parsed.netloc


def _clean_source_domain(url: str) -> str:
    host = (urlparse(url).netloc or "").lower().strip()
    if host.startswith("www."):
        host = host[4:]
    return host[:64]


def _extract_hd_thumbnail(raw_thumbnail: str, raw_img_src: str) -> str:
    """Resolve the sharpest valid thumbnail URL from SearXNG metadata.

    Brave proxy URLs (`imgs.search.brave.com/.../g:ce/<base64>`) embed the original
    full-resolution publisher image URL in base64; Bing news thumbnails accept larger `w`/`h`.
    """
    for candidate in (raw_img_src, raw_thumbnail):
        raw = str(candidate or "").strip()
        if not raw:
            continue
        if "imgs.search.brave.com/" in raw and "/g:ce/" in raw:
            encoded = raw.split("/g:ce/", 1)[1].split("?", 1)[0].replace("/", "")
            # Pad URL-safe base64 cleanly before decoding.
            padded = encoded + "=" * (-len(encoded) % 4)
            try:
                decoded = (
                    base64.urlsafe_b64decode(padded.encode("ascii"))
                    .decode("utf-8", errors="ignore")
                    .strip()
                )
                if _is_valid_http_url(decoded):
                    return decoded
            except Exception:  # noqa: BLE001
                pass
        if "bing.com" in raw and "/th" in raw:
            normalized = raw.replace("bing.com//th", "bing.com/th")
            parsed = urlparse(normalized)
            qs = parse_qs(parsed.query, keep_blank_values=False)
            qs["w"] = ["800"]
            qs["h"] = ["450"]
            qs["c"] = ["14"]
            qs["qlt"] = ["90"]
            upgraded = urlunparse(parsed._replace(query=urlencode(qs, doseq=True)))
            if _is_valid_http_url(upgraded):
                return upgraded
        if _is_valid_http_url(raw):
            return raw
    return ""


async def _fetch_og_image_url(client: httpx.AsyncClient, url: str) -> str:
    """Best-effort OpenGraph/Twitter image fallback for articles missing SearXNG thumbnails."""
    if not _is_valid_http_url(url) or url.lower().endswith(".pdf"):
        return ""
    try:
        resp = await client.get(
            url,
            follow_redirects=True,
            timeout=httpx.Timeout(4.0, connect=2.5),
            headers={"User-Agent": "Mozilla/5.0 (compatible; AverQelBriefing/1.0)"},
        )
        if resp.status_code != 200:
            return ""
        content_type = resp.headers.get("content-type", "").lower()
        if "text/html" not in content_type:
            return ""
        snippet = resp.text[:65536]
        match = _META_IMAGE_RE.search(snippet) or _META_IMAGE_REV_RE.search(snippet)
        if not match:
            return ""
        img = html.unescape(match.group(1).strip())
        if img.startswith("//"):
            img = f"https:{img}"
        return img if _is_valid_http_url(img) else ""
    except Exception:  # noqa: BLE001 - best-effort enrichment only
        return ""


async def _query_searxng(
    *,
    query: str,
    categories: str,
    limit: int = 6,
) -> list[dict[str, str]]:
    """Query the local averqel-searxng instance and attach HD thumbnails + publisher favicons."""
    base_url = (get_settings().searxng_base_url or "http://searxng:8080").rstrip("/")
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(12.0, connect=8.0)) as client:
            resp = await client.get(
                f"{base_url}/search",
                params={
                    "q": query,
                    "format": "json",
                    "categories": categories,
                    "language": "en",
                },
            )
            if resp.status_code != 200:
                return []
            results = (resp.json() or {}).get("results") or []
            seen: set[str] = set()
            items: list[dict[str, str]] = []
            for r in results:
                url = str(r.get("url") or "").strip()
                title = str(r.get("title") or "").strip()
                if not _is_valid_http_url(url) or not title or url in seen:
                    continue
                seen.add(url)
                domain = _clean_source_domain(url)
                thumb = _extract_hd_thumbnail(
                    str(r.get("thumbnail") or ""),
                    str(r.get("img_src") or ""),
                )
                favicon = (
                    f"https://www.google.com/s2/favicons?domain={domain}&sz=64" if domain else ""
                )
                items.append(
                    {
                        "title": title[:160],
                        "url": url,
                        "source": domain or str(r.get("engine") or "Web")[:40],
                        "source_domain": domain,
                        "favicon": favicon,
                        "thumbnail": thumb,
                        "snippet": str(r.get("content") or "").strip()[:220],
                    }
                )
                if len(items) >= limit:
                    break

            # Fill any missing thumbnails from the article's og:image / twitter:image in parallel.
            missing_idxs = [idx for idx, it in enumerate(items) if not it.get("thumbnail")]
            if missing_idxs:
                og_results = await asyncio.gather(
                    *[_fetch_og_image_url(client, items[idx]["url"]) for idx in missing_idxs],
                    return_exceptions=True,
                )
                for idx, og_url in zip(missing_idxs, og_results, strict=False):
                    if isinstance(og_url, str) and og_url:
                        items[idx]["thumbnail"] = og_url
            return items
    except Exception:  # noqa: BLE001 - news/discover skip gracefully
        logger.debug("briefing_searxng_fetch_failed query=%s", query, exc_info=True)
        return []


def _derive_discover_query(
    memories: list[dict[str, Any]],
    pins: list[dict[str, Any]],
    custom_topics: str | None = None,
) -> str:
    if custom_topics and custom_topics.strip():
        return custom_topics.strip()[:120]
    for mem in memories:
        key = str(mem.get("key") or "").lower()
        if any(w in key for w in ("interest", "topic", "focus", "project", "goal")):
            val = str(mem.get("value") or "").strip()
            if val:
                return val[:80]
    if pins:
        title = str(pins[0].get("title") or "").strip()
        words = [w for w in title.split() if len(w) > 3][:5]
        if words:
            return " ".join(words)
    return "artificial intelligence software engineering trends"


async def enrich_briefing_snapshot(
    *,
    db: Session,
    auth: AuthContext,
    snapshot: dict[str, Any],
    weather_city: str | None = None,
    topics: str | None = None,
) -> dict[str, Any]:
    """Enrich a briefing snapshot with DB + live Weather + SearXNG News/Discover in parallel."""
    automations = fetch_automations_activity(db, auth.tenant_id, auth.user_id)
    memories = fetch_memory_context(db, auth.tenant_id, auth.user_id)
    drafts = fetch_drafts_ready(db, auth.tenant_id, auth.user_id)
    pins = list(snapshot.get("recent_pins") or [])

    discover_query = _derive_discover_query(memories, pins, topics)
    news_query = (topics or "").strip() or _DEFAULT_NEWS_QUERY

    weather_res, news_res, discover_res = await asyncio.gather(
        fetch_live_weather(weather_city),
        _query_searxng(query=news_query, categories="news", limit=6),
        _query_searxng(query=discover_query, categories="general", limit=6),
        return_exceptions=True,
    )

    enriched = dict(snapshot)
    enriched["automations"] = automations
    enriched["memories"] = memories
    enriched["drafts_ready"] = drafts
    enriched["weather"] = weather_res if isinstance(weather_res, dict) else None
    enriched["news"] = news_res if isinstance(news_res, list) else []
    enriched["discover"] = discover_res if isinstance(discover_res, list) else []
    enriched["discover_topic"] = discover_query
    return enriched
