"""Safe HTTPS installer for ``SKILL.md`` files hosted on GitHub.

Only accepts ``https://github.com/.../blob/.../SKILL.md`` and
``https://raw.githubusercontent.com/.../SKILL.md`` URLs, enforces a strict byte
limit, and refuses redirects outside GitHub raw content hosts.
"""

from __future__ import annotations

from urllib.parse import urlsplit

import httpx

from app.skills.parser import MAX_SKILL_BYTES, ParsedSkill, parse_skill_markdown

ALLOWED_HOSTS = frozenset({"github.com", "raw.githubusercontent.com"})
RAW_HOST = "raw.githubusercontent.com"
FETCH_TIMEOUT_SECONDS = 10.0


def normalize_github_skill_url(raw_url: str) -> str:
    """Validate and convert a GitHub ``SKILL.md`` URL to its ``raw.githubusercontent.com`` URL."""
    cleaned = (raw_url or "").strip()
    parsed = urlsplit(cleaned)
    if parsed.scheme != "https":
        raise ValueError("Only HTTPS GitHub URLs are allowed.")
    if parsed.username or parsed.password or parsed.port is not None:
        raise ValueError("GitHub skill URL must not include credentials or a custom port.")
    host = (parsed.hostname or "").lower()
    if host not in ALLOWED_HOSTS:
        raise ValueError("Only github.com and raw.githubusercontent.com URLs are supported.")

    path = parsed.path or ""
    if ".." in path.split("/"):
        raise ValueError("Invalid path segments in GitHub skill URL.")

    if host == RAW_HOST:
        if not path.endswith(".md"):
            raise ValueError("GitHub raw URL must point to a .md skill file.")
        return f"https://{RAW_HOST}{path}"

    # github.com/<owner>/<repo>/blob/<ref>/<path/to/SKILL.md>
    parts = [segment for segment in path.split("/") if segment]
    if len(parts) < 5 or parts[2] != "blob":
        raise ValueError(
            "Use a GitHub file URL like https://github.com/owner/repo/blob/main/skills/my-skill/SKILL.md."
        )
    owner, repo, _, ref, *rest = parts
    file_path = "/".join(rest)
    if not file_path.endswith(".md"):
        raise ValueError("GitHub URL must point to a .md skill file.")
    return f"https://{RAW_HOST}/{owner}/{repo}/{ref}/{file_path}"


def _fallback_slug_from_url(raw_url: str) -> str | None:
    parts = [segment for segment in urlsplit(raw_url).path.split("/") if segment]
    if not parts:
        return None
    filename = parts[-1]
    if filename.lower() == "skill.md" and len(parts) >= 2:
        return parts[-2]
    return filename.removesuffix(".md")


async def fetch_and_parse_github_skill(raw_url: str) -> tuple[str, ParsedSkill]:
    """Fetch a validated GitHub ``SKILL.md`` file and return ``(normalized_url, ParsedSkill)``."""
    target_url = normalize_github_skill_url(raw_url)
    async with httpx.AsyncClient(
        timeout=FETCH_TIMEOUT_SECONDS,
        follow_redirects=False,
    ) as client:
        response = await client.get(target_url, headers={"Accept": "text/plain, text/markdown"})
        if response.status_code != 200:
            raise ValueError(f"GitHub returned HTTP {response.status_code} for that skill URL.")
        content = response.content
        if len(content) > MAX_SKILL_BYTES:
            raise ValueError(f"Remote SKILL.md exceeds the {MAX_SKILL_BYTES // 1024} KiB limit.")
        decoded = content.decode("utf-8")
    parsed = parse_skill_markdown(decoded, fallback_slug=_fallback_slug_from_url(target_url))
    return target_url, parsed
