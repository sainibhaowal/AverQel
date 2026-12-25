# 03. Controlled browser research audit

## 1. What it does

1. Renders public JavaScript pages that the secure text reader cannot parse.
2. Supports research retrieval only; it is not an unrestricted browser.
3. Prevents cookies, credentials, downloads, private-network access, and
   side-effecting interactions.

> **Two browser systems — do not conflate.** This document covers the
> **read-only research renderer** (`backend/services/research-renderer/`, internal port
> 3010, Compose profile `research-browser`, settings
> `AKS_DEEPSPACE_RESEARCH_BROWSER_*`, expose-only health semantics: HTTP 404
> expected on `/`). Interactive, side-effecting browser use (forms, logins,
> clicking, the in-app sidebar panel) is a separate capability with its own
> worker (`backend/services/browser-worker/`, port 3030, profile `browser-use`,
> settings `AKS_BROWSER_WORKER_*`, unauthenticated `GET /health`): see
> [15-native-browser-use.md](15-native-browser-use.md). The renderer in this
> document backs `read_url`/`web_fetch` fallback only (including Aevora's
> `read_url`/`web_fetch` tools); it cannot log in, click, or fill forms. The
> local `docker-compose.yml` defines this profile's services as well as
> `docker-compose.prod.yml`.

```mermaid
flowchart LR
    Query[Research query] --> Plan[Deterministic query planner]
    Plan --> Validate[URL and SSRF validation]
    Validate --> Proxy[Internal egress proxy]
    Proxy --> Browser[Isolated Chromium renderer]
    Browser --> Extract[Bounded page extraction]
    Extract --> Rank[Evidence ranking and citation]
    Validate -. blocked target .-> Fallback[Snippet-only or unavailable]
```

| Public use case | What the user gets | What is deliberately blocked |
| --- | --- | --- |
| Research a JavaScript-heavy public page | Rendered, readable page evidence | Cookies, logins, downloads, private networks |
| Verify a current claim | Fetched passage with source status | Treating a search snippet as a fetched page |
| Open an unsafe or unavailable URL | Clear blocked/unavailable status | Silent access or fabricated evidence |

## 2. Exact implementation

1. Adapter: `backend/app/deepspace/services/research/browser_reader.py`.
2. Renderer: `backend/services/research-renderer/server.mjs`.
3. Egress policy: `backend/services/research-renderer/squid.conf`.
4. Deployment profile: `research-browser` in
   `backend/docker-compose.prod.yml`.
5. Static public-page extraction: `backend/app/deepspace/services/research/url_reader.py`
   and the `url_read` dispatcher in `chat_service.py`.
6. Research orchestration and snippet-only fallback: DeepSpace's native
   `web_search` path.

## 3. Execution flow

1. Research intent selects deterministic query planning.
2. `web_search` returns candidate URLs and snippets.
3. The model calls `url_read` for a selected public HTTPS URL returned by
   search, or directly when the user provides a URL.
4. The secure URL validator checks the target before static fetching or
   rendering.
5. If static extraction returns an empty JavaScript shell or a static-read
   error, or the page presents a Cloudflare/anti-bot challenge
   (`_needs_browser_fallback`, `_is_automated_access_challenge` in
   `browser_reader.py`), and the optional renderer is enabled, Chromium runs
   behind Squid on an internal network.
6. Every browser request is checked again; blocked requests are aborted.
7. Extracted HTML is bounded and returned to evidence ranking.
8. If reading or rendering fails, the source is labeled unavailable or
   snippet-only; snippets are never presented as fetched page text.

## 4. What users see

1. Static pages contribute extracted text immediately; JavaScript-heavy pages
   contribute rendered text when the optional renderer is enabled.
2. Sources that cannot be opened are visibly distinguished from verified
   fetched pages.
3. Research progress and citations continue through the normal DeepSpace SSE.

## 5. Security audit

1. SSRF checks reject private, link-local, loopback, and service hostnames.
2. Squid is the only browser egress path and has internal-destination ACLs.
3. Renderer requests require a strong bearer token and strict timeouts.
4. No user-approved side-effecting automation is exposed by this profile.
   Side-effecting browser automation exists only in the separate interactive
   capability ([15-native-browser-use.md](15-native-browser-use.md)), under
   its own approvals, token, Squid policy, and disabled-by-default profile.

## 6. Verification and production state

1. The renderer and egress proxy are health-checked when the
   `research-browser` Compose profile is deployed.
2. The default local Compose deployment does not start that optional profile;
   the API therefore reports browser rendering as unavailable until the profile
   is deployed on the same internal network.
3. Operators must smoke-test the profile in their target environment before
   enabling it; the profile is deliberately separate from normal API traffic.

### Current implementation status

Search-to-page extraction is wired end to end. Research requests expose both
`web_search` and `url_read`; direct HTTPS URLs expose `url_read` without a
search provider; fetched results include title, bounded text, links, final URL,
and citations. The optional browser adapter is used when static extraction
looks like an empty JavaScript shell, fails with a static-read error, or hits
an automated-access challenge, and the isolated renderer is enabled. For
interactive browser automation (clicking, forms, logins, sidebar panel), see
[15-native-browser-use.md](15-native-browser-use.md) — that capability is
distinct from this read-only renderer and is not exercised by `url_read`.
Providers that skip the second just-in-time discovery call are handled by a
bounded compatibility path for the three public web readers (`web_search`,
`url_read`, and `image_read`). Workspace and write tools still require explicit
discovery selection.
