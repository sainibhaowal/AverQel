"""Plain-English workflow drafter for global automations.

Turns a natural-language sentence (for example:
"Every time I get an email from boss@acme.com, summarize it in DeepSpace")
into a structured ``AutomationCreate``-compatible draft for user review.

Drafting is strictly read-only: it never creates records, never registers
external webhooks, and never enables triggers automatically.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Any

logger = logging.getLogger(__name__)

# Ordered from most specific to most general so e.g. "pull request" matches
# before generic "github".
_EVENT_PATTERNS: tuple[tuple[str, tuple[str, ...], str, tuple[str, ...]], ...] = (
    (
        "github",
        ("pull request", "new pr", "pr opened", "github pr"),
        "GITHUB_PULL_REQUEST_EVENT",
        ("pull_request", "pr", "github"),
    ),
    (
        "github",
        ("github commit", "new commit", "commit pushed", "repo push", "push to github"),
        "GITHUB_COMMIT_EVENT",
        ("commit", "push", "github"),
    ),
    (
        "github",
        ("github issue", "new issue", "issue opened"),
        "GITHUB_ISSUES_EVENT",
        ("issue", "github"),
    ),
    (
        "gmail",
        ("new email", "get an email", "receive an email", "incoming email", "gmail", "email from"),
        "GMAIL_NEW_GMAIL_MESSAGE",
        ("new_gmail_message", "email", "message", "gmail"),
    ),
    (
        "outlook",
        ("outlook email", "outlook message", "office 365 email"),
        "OUTLOOK_NEW_MESSAGE_TRIGGER",
        ("message", "email", "outlook"),
    ),
    (
        "googlecalendar",
        (
            "calendar change",
            "calendar event",
            "new meeting",
            "meeting invite",
            "google calendar",
            "calendar updated",
        ),
        "GOOGLECALENDAR_GOOGLE_CALENDAR_EVENT_CHANGE",
        ("event", "calendar", "sync"),
    ),
    (
        "slack",
        ("slack message", "new slack", "slack mention", "slack dm"),
        "SLACK_RECEIVE_MESSAGE",
        ("message", "mention", "slack"),
    ),
    (
        "linear",
        ("linear issue", "new linear"),
        "LINEAR_ISSUE_CREATED",
        ("issue", "linear"),
    ),
    (
        "notion",
        ("notion page", "notion database", "new notion"),
        "NOTION_PAGE_ADDED",
        ("page", "database", "notion"),
    ),
    (
        "googledrive",
        ("google drive", "drive file", "new file in drive"),
        "GOOGLEDRIVE_FILE_CREATED",
        ("file", "drive"),
    ),
)

_WEEKDAYS: dict[str, int] = {
    "monday": 0,
    "mon": 0,
    "tuesday": 1,
    "tue": 1,
    "tues": 1,
    "wednesday": 2,
    "wed": 2,
    "thursday": 3,
    "thu": 3,
    "thur": 3,
    "thurs": 3,
    "friday": 4,
    "fri": 4,
    "saturday": 5,
    "sat": 5,
    "sunday": 6,
    "sun": 6,
}

_EMAIL_RE = re.compile(r"\b([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})\b")
_TIME_24_RE = re.compile(r"\b(?:at\s+)?([01]?\d|2[0-3]):([0-5]\d)\b", re.IGNORECASE)
_TIME_12_RE = re.compile(r"\b(?:at\s+)?(1[0-2]|0?[1-9])(?::([0-5]\d))?\s*(am|pm)\b", re.IGNORECASE)
_EVERY_INTERVAL_RE = re.compile(
    r"\bevery\s+(\d+)\s*(minute|minutes|min|mins|hour|hours|hr|hrs|day|days)\b",
    re.IGNORECASE,
)
_REPO_RE = re.compile(r"\brepo(?:sitory)?\s+([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)\b", re.IGNORECASE)
_SUBJECT_RE = re.compile(
    r"\bsubject\s+(?:contains|has|includes|with|is|=)\s+[\"']?([^\"',.;]+)[\"']?",
    re.IGNORECASE,
)
_FROM_WORD_RE = re.compile(
    r"\b(?:email|message|mail)\s+from\s+(?:my\s+)?([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}|[A-Za-z0-9._-]+)\b",
    re.IGNORECASE,
)
_EVENT_CUE_RE = re.compile(
    r"\b(when|whenever|every time|on new|on every|as soon as|if i get|if a new)\b",
    re.IGNORECASE,
)
_TIME_CUE_RE = re.compile(
    r"\b(every day|daily|every morning|every evening|every night|every hour|hourly|"
    r"every week|weekly|every (?:mon|tue|wed|thu|fri|sat|sun)\w*|"
    r"every \d+\s*(?:min|hour|hr|day)\w*)\b",
    re.IGNORECASE,
)


def _extract_target_product(text: str, *, default: str) -> str:
    lower = text.lower()
    if re.search(r"\b(aevora|voice assistant|speak|read aloud)\b", lower):
        return "aevora"
    if re.search(r"\b(deepspace|deep space)\b", lower):
        return "deepspace"
    if re.search(r"\b(grounded query|in query|ask query|using query)\b", lower):
        return "query"
    return default


def _extract_run_time(text: str) -> str | None:
    match_12 = _TIME_12_RE.search(text)
    if match_12:
        hour = int(match_12.group(1))
        minute = int(match_12.group(2) or 0)
        meridiem = match_12.group(3).lower()
        if meridiem == "pm" and hour != 12:
            hour += 12
        elif meridiem == "am" and hour == 12:
            hour = 0
        return f"{hour:02d}:{minute:02d}"

    match_24 = _TIME_24_RE.search(text)
    if match_24:
        return f"{int(match_24.group(1)):02d}:{int(match_24.group(2)):02d}"

    lower = text.lower()
    if "every morning" in lower or "each morning" in lower or "morning" in lower:
        return "09:00"
    if "every evening" in lower or "each evening" in lower:
        return "18:00"
    if "every night" in lower or "nightly" in lower:
        return "21:00"
    return None


def _extract_weekday(text: str) -> int | None:
    lower = text.lower()
    for word, idx in _WEEKDAYS.items():
        if re.search(rf"\b{word}\b", lower):
            return idx
    return None


def _extract_action_prompt(text: str) -> str:
    cleaned = text.strip()
    # Prefer the clause after a comma or "then" when the sentence is "When X, do Y".
    for sep in (",", " then ", ":"):
        if sep in cleaned:
            head, tail = cleaned.split(sep, 1)
            candidate = tail.strip().rstrip(".")
            if len(candidate) >= 6 and _EVENT_CUE_RE.search(head) or _TIME_CUE_RE.search(head):
                return candidate[0].upper() + candidate[1:]
    return cleaned


def _build_event_filter(text: str, toolkit: str) -> dict[str, Any]:
    rules: list[dict[str, Any]] = []
    if toolkit in {"gmail", "outlook", "slack"}:
        email_match = _EMAIL_RE.search(text)
        if email_match:
            rules.append(
                {
                    "field": "sender",
                    "operator": "contains",
                    "value": email_match.group(1),
                }
            )
        else:
            from_match = _FROM_WORD_RE.search(text)
            if from_match:
                sender = from_match.group(1).strip()
                if sender.lower() not in {"a", "an", "the", "someone", "anyone", "me"}:
                    rules.append(
                        {
                            "field": "sender",
                            "operator": "contains",
                            "value": sender,
                        }
                    )
        subj_match = _SUBJECT_RE.search(text)
        if subj_match:
            rules.append(
                {
                    "field": "subject",
                    "operator": "contains",
                    "value": subj_match.group(1).strip(),
                }
            )
    elif toolkit == "github":
        repo_match = _REPO_RE.search(text)
        if repo_match:
            rules.append(
                {
                    "field": "repository",
                    "operator": "contains",
                    "value": repo_match.group(1),
                }
            )
    return {"match": "all", "rules": rules}


def _match_trigger_from_catalog(
    *,
    catalog: list[dict[str, Any]],
    toolkit: str,
    suggested_slug: str,
    keywords: tuple[str, ...],
) -> dict[str, Any] | None:
    if not catalog:
        return None
    for item in catalog:
        if str(item.get("slug") or "").upper() == suggested_slug.upper():
            return item
    best: dict[str, Any] | None = None
    best_score = 0
    for item in catalog:
        slug = str(item.get("slug") or "").lower()
        name = str(item.get("name") or "").lower()
        tk = item.get("toolkit")
        item_toolkit = str((tk or {}).get("slug") if isinstance(tk, dict) else "").lower()
        score = 0
        if toolkit and item_toolkit == toolkit:
            score += 5
        for kw in keywords:
            if kw in slug:
                score += 3
            elif kw in name:
                score += 2
        if score > best_score:
            best_score = score
            best = item
    return best if best_score >= 3 else None


def _match_connected_account(
    *,
    connected_accounts: list[dict[str, Any]],
    toolkit: str,
) -> dict[str, Any] | None:
    if not connected_accounts or not toolkit:
        return None
    target = toolkit.lower()
    active_matches = [
        acct
        for acct in connected_accounts
        if str(acct.get("toolkit_slug") or "").lower() == target
        and str(acct.get("status") or "").upper() == "ACTIVE"
    ]
    if active_matches:
        return active_matches[0]
    for acct in connected_accounts:
        if str(acct.get("toolkit_slug") or "").lower() == target:
            return acct
    return None


def _build_name(text: str, *, trigger_kind: str, toolkit: str | None) -> str:
    action = _extract_action_prompt(text)
    if trigger_kind == "event" and toolkit:
        label = {
            "gmail": "Gmail",
            "outlook": "Outlook",
            "googlecalendar": "Calendar",
            "github": "GitHub",
            "slack": "Slack",
            "linear": "Linear",
            "notion": "Notion",
            "googledrive": "Drive",
        }.get(toolkit, toolkit.capitalize())
        name = f"{label}: {action}"
    else:
        name = action
    return name[:120].strip() or "New automation"


def draft_automation_with_optional_llm(
    text: str,
    *,
    timezone: str = "UTC",
    trigger_catalog: list[dict[str, Any]] | None = None,
    connected_accounts: list[dict[str, Any]] | None = None,
    db: Any | None = None,
    settings: Any | None = None,
    tenant_id: Any | None = None,
    user_id: Any | None = None,
) -> dict[str, Any]:
    """Draft an automation using the user's active LLM when available, falling
    back cleanly to the deterministic parser."""
    baseline = draft_automation_from_text(
        text,
        timezone=timezone,
        trigger_catalog=trigger_catalog,
        connected_accounts=connected_accounts,
    )
    if db is None or settings is None or tenant_id is None or user_id is None:
        return baseline

    try:
        llm_override = _try_refine_draft_with_llm(
            text=text,
            timezone=timezone,
            baseline=baseline,
            trigger_catalog=list(trigger_catalog or []),
            db=db,
            settings=settings,
            tenant_id=tenant_id,
            user_id=user_id,
        )
        if llm_override is None:
            return baseline
        return llm_override
    except Exception:  # noqa: BLE001 - deterministic fallback is authoritative
        logger.debug("LLM automation draft refinement skipped", exc_info=True)
        return baseline


def _try_refine_draft_with_llm(
    *,
    text: str,
    timezone: str,
    baseline: dict[str, Any],
    trigger_catalog: list[dict[str, Any]],
    db: Any,
    settings: Any,
    tenant_id: Any,
    user_id: Any,
) -> dict[str, Any] | None:
    from app.auth.dependencies import AuthContext
    from app.voice.api import aevora as aevora_api

    provider = aevora_api._select_voice_provider(
        db,
        tenant_id=tenant_id,
        user_id=user_id,
        provider_id=None,
    )
    api_key = aevora_api.ProviderSecretService(db).get_secret_value(
        tenant_id=tenant_id,
        provider_config_id=provider.id,
        secret_type="api_key",
    )
    auth = AuthContext(
        user_id=user_id,
        tenant_id=tenant_id,
        roles=frozenset({"user"}),
        permissions=frozenset({"user"}),
        token_id="automation-drafter",
        auth_type="worker",
    )
    available_slugs = [str(item.get("slug")) for item in trigger_catalog[:40] if item.get("slug")]
    system_instruction = (
        "You convert a plain-English automation request into a single JSON object. "
        "Return ONLY raw JSON (no markdown fences, no commentary) with optional keys: "
        "name, trigger_kind ('time'|'event'), cadence ('interval'|'hourly'|'daily'|'weekly'|null), "
        "interval_seconds (int|null), run_time ('HH:MM'|null), weekday (0-6|null), "
        "target_product ('query'|'deepspace'|'aevora'), target_prompt, "
        "trigger_slug (string|null), event_filter ({match:'all'|'any', rules:[{field,operator,value}]}), "
        "explanation."
    )
    user_text = (
        f"Request: {text}\n"
        f"Timezone: {timezone}\n"
        f"Available trigger slugs: {', '.join(available_slugs) or 'none'}\n"
        f"Initial draft: {json.dumps(baseline['draft'])}\n"
        "Refine only what improves accuracy. Return valid JSON only."
    )
    collected: list[str] = []

    async def _run() -> None:
        async for chunk in aevora_api._stream_pipeline_reply_sentences(
            settings=settings,
            provider=provider,
            api_key=api_key,
            llm_model=None,
            system_instruction=system_instruction,
            history=[],
            user_text=user_text,
            auth=auth,
            session_id=None,
        ):
            if chunk:
                collected.append(chunk)

    asyncio.run(asyncio.wait_for(_run(), timeout=8.0))
    raw_output = " ".join(collected).strip()
    if not raw_output:
        return None
    # Strip optional markdown code fences if the provider included them.
    raw_output = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_output.strip(), flags=re.IGNORECASE)
    start = raw_output.find("{")
    end = raw_output.rfind("}")
    if start < 0 or end <= start:
        return None
    parsed = json.loads(raw_output[start : end + 1])
    if not isinstance(parsed, dict):
        return None

    draft = dict(baseline["draft"])
    for key in ("name", "target_prompt", "run_time", "trigger_slug"):
        val = parsed.get(key)
        if isinstance(val, str) and val.strip():
            draft[key] = val.strip()[:2000]
    if parsed.get("trigger_kind") in {"time", "event"}:
        draft["trigger_kind"] = parsed["trigger_kind"]
    if parsed.get("cadence") in {"interval", "hourly", "daily", "weekly", None}:
        draft["cadence"] = parsed["cadence"]
    if parsed.get("target_product") in {"query", "deepspace", "aevora"}:
        draft["target_product"] = parsed["target_product"]
    if isinstance(parsed.get("interval_seconds"), int) and parsed["interval_seconds"] >= 60:
        draft["interval_seconds"] = parsed["interval_seconds"]
    if isinstance(parsed.get("weekday"), int) and 0 <= parsed["weekday"] <= 6:
        draft["weekday"] = parsed["weekday"]
    if isinstance(parsed.get("event_filter"), dict) and isinstance(
        parsed["event_filter"].get("rules"), list
    ):
        draft["event_filter"] = {
            "match": "any" if parsed["event_filter"].get("match") == "any" else "all",
            "rules": parsed["event_filter"]["rules"][:50],
        }

    raw_explanation = parsed.get("explanation")
    explanation = (
        raw_explanation.strip()
        if isinstance(raw_explanation, str) and raw_explanation.strip()
        else baseline["explanation"]
    )
    return {
        **baseline,
        "draft": draft,
        "source": "llm",
        "needs_confirmation": draft.get("trigger_kind") == "event",
        "explanation": explanation,
    }


def draft_automation_from_text(
    text: str,
    *,
    timezone: str = "UTC",
    trigger_catalog: list[dict[str, Any]] | None = None,
    connected_accounts: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Parse plain English into a structured automation draft for user review.

    Always returns a JSON-serializable dict containing ``draft``, ``explanation``,
    ``warnings``, ``needs_confirmation``, ``matched_trigger``, and
    ``matched_account``. Never mutates database state or registers triggers.
    """
    raw = (text or "").strip()
    if not raw:
        raise ValueError("Describe the automation in plain English.")

    lower = raw.lower()
    catalog = list(trigger_catalog or [])
    accounts = list(connected_accounts or [])
    warnings: list[str] = []

    detected_event: tuple[str, str, tuple[str, ...]] | None = None
    for toolkit, phrases, suggested_slug, keywords in _EVENT_PATTERNS:
        if any(phrase in lower for phrase in phrases):
            detected_event = (toolkit, suggested_slug, keywords)
            break

    is_time_cue = bool(_TIME_CUE_RE.search(lower))
    is_event_cue = bool(_EVENT_CUE_RE.search(lower))
    is_event = detected_event is not None and (is_event_cue or not is_time_cue)

    target_prompt = _extract_action_prompt(raw)

    if is_event and detected_event is not None:
        toolkit, suggested_slug, keywords = detected_event
        target_product = _extract_target_product(raw, default="deepspace")
        event_filter = _build_event_filter(raw, toolkit)

        matched_trigger = _match_trigger_from_catalog(
            catalog=catalog,
            toolkit=toolkit,
            suggested_slug=suggested_slug,
            keywords=keywords,
        )
        matched_account = _match_connected_account(
            connected_accounts=accounts,
            toolkit=toolkit,
        )

        trigger_slug = (
            str(matched_trigger.get("slug") or "")
            if matched_trigger is not None
            else suggested_slug
        )
        connected_account_id = (
            str(matched_account.get("connected_account_id") or "")
            if matched_account is not None
            else None
        )

        if matched_trigger is None:
            warnings.append(
                f"No matching Composio trigger was found in your catalog; "
                f"suggested '{suggested_slug}'. Verify before saving."
            )
        if matched_account is None:
            warnings.append(
                f"No connected '{toolkit}' account was found. Connect it in MCP/Integrations "
                f"and select it before enabling this trigger."
            )
        if target_product == "aevora":
            warnings.append("Select a target Aevora session before saving.")

        draft: dict[str, Any] = {
            "name": _build_name(raw, trigger_kind="event", toolkit=toolkit),
            "description": raw[:500],
            "trigger_kind": "event",
            "cadence": None,
            "interval_seconds": None,
            "timezone": timezone or "UTC",
            "run_time": None,
            "weekday": None,
            "target_product": target_product,
            "target_prompt": target_prompt,
            "target_conversation_id": None,
            "trigger_slug": trigger_slug,
            "connected_account_id": connected_account_id,
            "event_filter": event_filter,
        }
        return {
            "draft": draft,
            "source": "deterministic",
            "needs_confirmation": True,
            "explanation": (
                f"Drafted an event automation triggered by {trigger_slug} "
                f"({toolkit}) targeting {target_product}. External triggers stay "
                "in 'pending_confirmation' until you explicitly confirm."
            ),
            "warnings": warnings,
            "matched_trigger": matched_trigger,
            "matched_account": matched_account,
        }

    # Time-based schedule draft
    cadence = "daily"
    interval_seconds: int | None = None
    run_time = _extract_run_time(raw)
    weekday = _extract_weekday(raw)

    interval_match = _EVERY_INTERVAL_RE.search(raw)
    if interval_match:
        amount = max(1, int(interval_match.group(1)))
        unit = interval_match.group(2).lower()
        cadence = "interval"
        if unit.startswith("min"):
            interval_seconds = max(60, amount * 60)
        elif unit.startswith("hr") or unit.startswith("hour"):
            interval_seconds = max(60, amount * 3600)
        else:
            interval_seconds = max(60, amount * 86_400)
        run_time = None
        weekday = None
    elif "hourly" in lower or "every hour" in lower:
        cadence = "hourly"
        run_time = run_time or "00:00"
        weekday = None
    elif "weekly" in lower or weekday is not None:
        cadence = "weekly"
        weekday = weekday if weekday is not None else 0
        run_time = run_time or "09:00"
    else:
        cadence = "daily"
        run_time = run_time or "09:00"
        weekday = None

    target_product = _extract_target_product(raw, default="query")
    if target_product == "aevora":
        warnings.append("Select a target Aevora session before saving.")

    draft = {
        "name": _build_name(raw, trigger_kind="time", toolkit=None),
        "description": raw[:500],
        "trigger_kind": "time",
        "cadence": cadence,
        "interval_seconds": interval_seconds,
        "timezone": timezone or "UTC",
        "run_time": run_time,
        "weekday": weekday,
        "target_product": target_product,
        "target_prompt": target_prompt,
        "target_conversation_id": None,
        "trigger_slug": None,
        "connected_account_id": None,
        "event_filter": {"match": "all", "rules": []},
    }
    return {
        "draft": draft,
        "source": "deterministic",
        "needs_confirmation": False,
        "explanation": (
            f"Drafted a {cadence} time-based automation targeting {target_product}. "
            "Review the schedule and prompt before saving."
        ),
        "warnings": warnings,
        "matched_trigger": None,
        "matched_account": None,
    }
