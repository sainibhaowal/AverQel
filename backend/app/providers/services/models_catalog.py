from __future__ import annotations

import gzip
import json
import tempfile
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

import httpx

_CATALOG_PATH = Path(__file__).resolve().parent.parent / "data" / "models_catalog.json.gz"
_CATALOG_SHARDS = Path(__file__).resolve().parent.parent / "data"
_LIVE_CATALOG_URL = "https://models.opencode.ai/api.json"
_LIVE_CACHE_PATH = Path(tempfile.gettempdir()) / "averqel-models-catalog.json"
_LIVE_SYNC_TTL_SECONDS = 6 * 3600

_LIVE_CATALOG_STATE: dict[str, Any] = {
    "data": None,
    "etag": None,
    "last_synced_at": None,
    "last_synced_monotonic": 0.0,
    "source": "snapshot",
}

_PROVIDER_TYPE_MAP: dict[str, tuple[str, ...]] = {
    "opencode-zen": ("opencode", "opencode-go"),
    "opencode_zen": ("opencode", "opencode-go"),
    "opencode": ("opencode", "opencode-go"),
    "openai": ("openai",),
    "openai-codex": ("openai",),
    "openai_codex": ("openai",),
    "anthropic": ("anthropic",),
    "google": ("google",),
    "openrouter": ("openrouter",),
    "deepseek": ("deepseek",),
    "groq": ("groq",),
    "groq-openai-compatible": ("groq",),
    "xai": ("xai",),
    "mistral": ("mistral",),
    "fireworks": ("fireworks-ai",),
    "together": ("togetherai",),
    "nvidia-nim": ("nvidia",),
    "nvidia": ("nvidia",),
    "zai": ("zai", "zhipuai"),
    "zhipu": ("zhipuai", "zai"),
    "moonshot": ("moonshotai",),
    "alibaba": ("alibaba",),
    "dashscope": ("alibaba",),
}

_FALLBACK_PROVIDER_ORDER: tuple[str, ...] = (
    "opencode",
    "openai",
    "anthropic",
    "google",
    "deepseek",
    "xai",
    "groq",
    "mistral",
    "moonshotai",
    "zhipuai",
    "minimax",
    "alibaba",
    "nvidia",
    "openrouter",
    "fireworks-ai",
    "togetherai",
)


@dataclass(slots=True, frozen=True)
class ModelPricing:
    input_per_1m: float = 0.0
    output_per_1m: float = 0.0
    cache_read_per_1m: float | None = None
    cache_write_per_1m: float | None = None
    reasoning_per_1m: float | None = None

    def to_dict(self) -> dict[str, float]:
        payload: dict[str, float] = {
            "input_per_1m": self.input_per_1m,
            "output_per_1m": self.output_per_1m,
        }
        if self.cache_read_per_1m is not None:
            payload["cache_read_per_1m"] = self.cache_read_per_1m
        if self.cache_write_per_1m is not None:
            payload["cache_write_per_1m"] = self.cache_write_per_1m
        if self.reasoning_per_1m is not None:
            payload["reasoning_per_1m"] = self.reasoning_per_1m
        return payload


@dataclass(slots=True, frozen=True)
class ModelCatalogEntry:
    provider_id: str
    model_id: str
    context_window: int | None
    max_output_tokens: int | None
    reasoning_supported: bool
    reasoning_toggle: bool
    reasoning_efforts: tuple[str, ...]
    default_reasoning_effort: str | None
    recommended_api: str | None
    pricing: ModelPricing | None


@lru_cache(maxsize=1)
def _load_snapshot_catalog() -> dict[str, dict[str, dict[str, Any]]]:
    paths = (
        [_CATALOG_PATH]
        if _CATALOG_PATH.exists()
        else sorted(_CATALOG_SHARDS.glob("models_catalog-*.json.gz"))
    )
    catalog: dict[str, dict[str, dict[str, Any]]] = {}
    for path in paths:
        with gzip.open(path, "rt", encoding="utf-8") as handle:
            data = json.load(handle)
        if isinstance(data, dict):
            catalog.update(
                {
                    str(provider_id): models
                    for provider_id, models in data.items()
                    if isinstance(provider_id, str) and isinstance(models, dict)
                }
            )
    return catalog


def _load_catalog() -> dict[str, dict[str, dict[str, Any]]]:
    live_data = _LIVE_CATALOG_STATE.get("data")
    if isinstance(live_data, dict) and live_data:
        return live_data
    if _LIVE_CACHE_PATH.exists():
        try:
            cached = json.loads(_LIVE_CACHE_PATH.read_text(encoding="utf-8"))
            if isinstance(cached, dict) and cached:
                _LIVE_CATALOG_STATE["data"] = cached
                _LIVE_CATALOG_STATE["source"] = "live_cache"
                return cached
        except (OSError, ValueError):
            pass
    return _load_snapshot_catalog()


def _as_dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _compact_live_catalog(raw: dict[str, Any]) -> dict[str, dict[str, dict[str, Any]]]:
    compact: dict[str, dict[str, dict[str, Any]]] = {}
    for pid, raw_pdata in raw.items():
        pdata = _as_dict(raw_pdata)
        models = _as_dict(pdata.get("models"))
        p_out: dict[str, dict[str, Any]] = {}
        for mid, raw_model in models.items():
            if not isinstance(raw_model, dict):
                continue
            m = _as_dict(raw_model)
            entry: dict[str, Any] = {}
            limit = _as_dict(m.get("limit"))
            ctx = limit.get("context")
            if isinstance(ctx, int | float) and ctx > 0:
                entry["c"] = int(ctx)
            out_lim = limit.get("output")
            if isinstance(out_lim, int | float) and out_lim > 0:
                entry["o"] = int(out_lim)
            caps = _as_dict(m.get("capabilities"))
            reasoning = _as_dict(caps.get("reasoning"))
            if reasoning and reasoning.get("supported"):
                r_out: dict[str, Any] = {"s": True}
                if reasoning.get("toggle"):
                    r_out["t"] = True
                if isinstance(reasoning.get("effort"), list):
                    efforts = [
                        e for e in reasoning["effort"] if isinstance(e, str) and e != "default"
                    ]
                    if efforts:
                        r_out["e"] = efforts
                default_val = reasoning.get("default")
                if isinstance(default_val, dict) and isinstance(default_val.get("value"), str):
                    r_out["d"] = default_val["value"]
                entry["r"] = r_out
            rec_api = m.get("recommended_api")
            if isinstance(rec_api, str) and rec_api:
                entry["a"] = rec_api
            cost = _as_dict(m.get("cost"))
            cost_text = _as_dict(cost.get("text"))
            if cost_text:
                p_cost: dict[str, float] = {}
                inp = _as_dict(cost_text.get("input"))
                out_c = _as_dict(cost_text.get("output"))
                if isinstance(inp.get("price"), int | float):
                    p_cost["i"] = float(inp["price"])
                cache = _as_dict(inp.get("cache"))
                if isinstance(cache.get("read"), int | float):
                    p_cost["cr"] = float(cache["read"])
                cw = cache.get("write")
                if isinstance(cw, int | float):
                    p_cost["cw"] = float(cw)
                elif isinstance(cw, dict):
                    for k in ("5m", "1h"):
                        if isinstance(cw.get(k), int | float):
                            p_cost["cw"] = float(cw[k])
                            break
                if isinstance(out_c.get("price"), int | float):
                    p_cost["o"] = float(out_c["price"])
                if isinstance(out_c.get("reasoning"), int | float):
                    p_cost["r"] = float(out_c["reasoning"])
                if p_cost:
                    entry["p"] = p_cost
            if entry:
                p_out[str(mid)] = entry
        if p_out:
            compact[str(pid)] = p_out
    return compact


def sync_live_models_catalog(
    *, force: bool = False, timeout_seconds: float = 15.0
) -> dict[str, Any]:
    """Sync models.dev catalog from https://models.opencode.ai/api.json with ETag caching."""
    now_mono = time.monotonic()
    last_mono = float(_LIVE_CATALOG_STATE.get("last_synced_monotonic") or 0.0)
    if not force and last_mono > 0 and (now_mono - last_mono) < _LIVE_SYNC_TTL_SECONDS:
        return get_catalog_status()

    headers: dict[str, str] = {"Accept": "application/json"}
    etag = _LIVE_CATALOG_STATE.get("etag")
    if isinstance(etag, str) and etag and not force:
        headers["If-None-Match"] = etag

    try:
        with httpx.Client(timeout=timeout_seconds, follow_redirects=True) as client:
            response = client.get(_LIVE_CATALOG_URL, headers=headers)
        if response.status_code == 304:
            _LIVE_CATALOG_STATE["last_synced_monotonic"] = now_mono
            _LIVE_CATALOG_STATE["last_synced_at"] = datetime.now(tz=UTC).isoformat()
            return get_catalog_status()
        response.raise_for_status()
        raw = response.json()
        if isinstance(raw, dict):
            compact = _compact_live_catalog(raw)
            if compact:
                _LIVE_CATALOG_STATE["data"] = compact
                _LIVE_CATALOG_STATE["etag"] = response.headers.get("etag")
                _LIVE_CATALOG_STATE["last_synced_at"] = datetime.now(tz=UTC).isoformat()
                _LIVE_CATALOG_STATE["last_synced_monotonic"] = now_mono
                _LIVE_CATALOG_STATE["source"] = "live"
                try:
                    _LIVE_CACHE_PATH.write_text(
                        json.dumps(compact, separators=(",", ":")), encoding="utf-8"
                    )
                except OSError:
                    pass
    except Exception:
        # Keep existing live cache or bundled snapshot on transient network error
        pass
    return get_catalog_status()


def get_catalog_status() -> dict[str, Any]:
    catalog = _load_catalog()
    model_count = sum(len(models) for models in catalog.values())
    return {
        "source": _LIVE_CATALOG_STATE.get("source") or "snapshot",
        "provider_count": len(catalog),
        "model_count": model_count,
        "etag": _LIVE_CATALOG_STATE.get("etag"),
        "last_synced_at": _LIVE_CATALOG_STATE.get("last_synced_at"),
    }


def _candidate_model_keys(model_name: str) -> list[str]:
    raw = model_name.strip()
    if not raw:
        return []
    candidates: list[str] = [raw, raw.lower()]
    if raw.startswith("models/"):
        stripped = raw[len("models/") :]
        candidates.extend([stripped, stripped.lower()])
    if "/" in raw:
        tail = raw.split("/", 1)[1]
        candidates.extend([tail, tail.lower()])
    for base in list(candidates):
        if "@" in base:
            no_quant = base.split("@", 1)[0]
            candidates.append(no_quant)
        if ":" in base:
            no_tag = base.split(":", 1)[0]
            candidates.append(no_tag)
    seen: set[str] = set()
    unique: list[str] = []
    for item in candidates:
        if item and item not in seen:
            seen.add(item)
            unique.append(item)
    return unique


def _resolve_efforts(entry: dict[str, Any]) -> tuple[bool, bool, tuple[str, ...], str | None]:
    reasoning = entry.get("r")
    if not isinstance(reasoning, dict) or not reasoning.get("s"):
        return False, False, (), None

    toggle = bool(reasoning.get("t"))
    raw_efforts = reasoning.get("e")
    default_val = reasoning.get("d") if isinstance(reasoning.get("d"), str) else None
    rec_api = str(entry.get("a") or "").lower()

    if isinstance(raw_efforts, list) and raw_efforts:
        efforts = tuple(
            str(e).strip().lower() for e in raw_efforts if isinstance(e, str) and e.strip()
        )
        if efforts:
            return True, toggle, efforts, default_val

    if toggle:
        return True, True, ("none", "thinking"), default_val

    if rec_api == "responses":
        return True, False, ("none", "minimal", "low", "medium", "high", "xhigh"), default_val
    if rec_api == "messages":
        return True, False, ("low", "medium", "high", "max"), default_val
    if rec_api == "interactions":
        return True, False, ("low", "medium", "high"), default_val
    return True, False, ("low", "medium", "high"), default_val


def _build_entry(provider_id: str, model_id: str, raw: dict[str, Any]) -> ModelCatalogEntry:
    context_window = int(raw["c"]) if isinstance(raw.get("c"), int) and raw["c"] > 0 else None
    max_output_tokens = int(raw["o"]) if isinstance(raw.get("o"), int) and raw["o"] > 0 else None
    r_supported, r_toggle, r_efforts, r_default = _resolve_efforts(raw)
    pricing_raw = raw.get("p")
    pricing: ModelPricing | None = None
    if isinstance(pricing_raw, dict):
        pricing = ModelPricing(
            input_per_1m=float(pricing_raw.get("i", 0.0)),
            output_per_1m=float(pricing_raw.get("o", 0.0)),
            cache_read_per_1m=(
                float(pricing_raw["cr"]) if isinstance(pricing_raw.get("cr"), int | float) else None
            ),
            cache_write_per_1m=(
                float(pricing_raw["cw"]) if isinstance(pricing_raw.get("cw"), int | float) else None
            ),
            reasoning_per_1m=(
                float(pricing_raw["r"]) if isinstance(pricing_raw.get("r"), int | float) else None
            ),
        )
    return ModelCatalogEntry(
        provider_id=provider_id,
        model_id=model_id,
        context_window=context_window,
        max_output_tokens=max_output_tokens,
        reasoning_supported=r_supported,
        reasoning_toggle=r_toggle,
        reasoning_efforts=r_efforts,
        default_reasoning_effort=r_default,
        recommended_api=str(raw["a"]) if isinstance(raw.get("a"), str) else None,
        pricing=pricing,
    )


def lookup_model_catalog_entry(
    model_name: str,
    *,
    provider_type: str | None = None,
) -> ModelCatalogEntry | None:
    if not model_name or not model_name.strip():
        return None
    catalog = _load_catalog()
    if not catalog:
        return None

    normalized_provider = (provider_type or "").strip().lower().replace("_", "-")
    primary_providers = _PROVIDER_TYPE_MAP.get(normalized_provider, ())
    provider_order: list[str] = list(primary_providers)
    for fallback in _FALLBACK_PROVIDER_ORDER:
        if fallback not in provider_order:
            provider_order.append(fallback)

    keys = _candidate_model_keys(model_name)
    for pid in provider_order:
        models = catalog.get(pid)
        if not models:
            continue
        for key in keys:
            raw = models.get(key)
            if isinstance(raw, dict):
                return _build_entry(pid, key, raw)
    return None


def calculate_usage_cost(
    model_name: str,
    *,
    provider_type: str | None = None,
    usage: dict[str, Any] | None = None,
) -> float | None:
    if not isinstance(usage, dict):
        return None
    entry = lookup_model_catalog_entry(model_name, provider_type=provider_type)
    if entry is None or entry.pricing is None:
        return None

    p = entry.pricing
    input_tokens = usage.get("input_tokens")
    output_tokens = usage.get("output_tokens")
    cached_read = usage.get("cached_input_tokens")
    cache_write = usage.get("cache_write_input_tokens")
    reasoning_tokens = usage.get("reasoning_tokens")

    if not any(
        isinstance(v, int) and v >= 0
        for v in (input_tokens, output_tokens, cached_read, cache_write, reasoning_tokens)
    ):
        return None

    in_tok = int(input_tokens) if isinstance(input_tokens, int) and input_tokens > 0 else 0
    out_tok = int(output_tokens) if isinstance(output_tokens, int) and output_tokens > 0 else 0
    cr_tok = int(cached_read) if isinstance(cached_read, int) and cached_read > 0 else 0
    cw_tok = int(cache_write) if isinstance(cache_write, int) and cache_write > 0 else 0
    r_tok = (
        int(reasoning_tokens) if isinstance(reasoning_tokens, int) and reasoning_tokens > 0 else 0
    )

    uncached_in = max(0, in_tok - cr_tok)
    total = (uncached_in / 1_000_000.0) * p.input_per_1m
    total += (out_tok / 1_000_000.0) * p.output_per_1m
    if cr_tok > 0:
        total += (cr_tok / 1_000_000.0) * (
            p.cache_read_per_1m if p.cache_read_per_1m is not None else p.input_per_1m
        )
    if cw_tok > 0:
        total += (cw_tok / 1_000_000.0) * (
            p.cache_write_per_1m if p.cache_write_per_1m is not None else p.input_per_1m
        )
    if r_tok > 0 and p.reasoning_per_1m is not None and p.reasoning_per_1m != p.output_per_1m:
        # Only add differential if reasoning has a distinct rate and isn't already priced at output rate
        pass
    return round(total, 8)
