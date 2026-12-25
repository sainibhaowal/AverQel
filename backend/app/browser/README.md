# browser - Approval-gated native browser use via an isolated worker

## Purpose
Backend control plane for agent browser use. The API never launches a browser; it validates targets,
manages per-user site approvals and sessions, and proxies actions to a separately deployed, authenticated
browser worker. Disabled unless the worker is configured.

## Layout
```
browser/
├── __init__.py          Re-exports BrowserApproval, BrowserSessionRecord, BrowserSiteApproval
├── api/
│   ├── __init__.py      Re-exports `router`
│   └── router.py        FastAPI router (prefix /browser): approvals, sites, live session panel
├── models/
│   ├── __init__.py      Re-exports SQLAlchemy models
│   └── browser.py       BrowserSiteApproval, BrowserApproval, BrowserSessionRecord
└── services/
    ├── __init__.py      Service package marker
    ├── service.py       BrowserAutomationService: approvals, sessions, action execution, result sanitising
    ├── client.py        BrowserWorkerClient: async HTTP client for the worker (Bearer token)
    ├── policy.py        URL/site validation (public HTTPS only), browser_available()
    └── actions.py       Action argument normalisation/redaction/summaries
```

## Public API / entry points
Registered in `app/main.py`: `app.include_router(browser_router, prefix=settings.api_prefix)`.
Router prefix `/browser`, every route requires permission `queries:run`:
- `GET /approvals`, `POST /approvals/{approval_id}` (resolve)
- `GET /sites`, `DELETE /sites/{site}` (revoke)
- `GET /session`, `POST /session/open`, `GET /session/frame`, `POST /session/input`, `DELETE /session`

Key functions/classes: `BrowserAutomationService` (`preflight`, `execute`, `resolve_approval`,
`continue_after_approval`, `panel_*`), `validate_browser_url`, `validate_site`, `browser_available`,
`normalize_browser_action`, `public_browser_arguments`, `browser_action_summary`.

## Data models
- `browser_site_approvals` (`BrowserSiteApproval`) - approved sites per tenant/user.
- `browser_approvals` (`BrowserApproval`) - kind `browser_site`/`browser_handoff`; status
  `pending/approved/denied/expired/cancelled`.
- `browser_sessions` (`BrowserSessionRecord`) - status `active/closed/expired`.
All have FKs to `tenants.id` and `users.id` (CASCADE).

## Background jobs / workers
None in this package (no Celery tasks). The browser worker is an external service reached via
`BrowserWorkerClient`; expiry is handled lazily inside the service.

## Dependencies
- Imports: `app.auth.dependencies`, `app.auth.rbac`, `app.core.config`/`errors`/`ids`,
  `app.infra.database` (`base`, `session`).
- Imported by: `app/main.py`, `app/infra/database/model_registry.py`, `app/deepspace/api/chats.py`,
  `app/deepspace/services/chat/chat_service/`, `app/voice/api/aevora_browser_routes.py`,
  `app/voice/services/{aevora_sessions,aevora_tools}.py`.
- External: isolated browser worker over HTTP (`httpx`-style client in `client.py`).
- Settings: `browser_worker_enabled`, `browser_worker_url`, `browser_worker_token`,
  `browser_worker_timeout_seconds`, `browser_worker_session_ttl_seconds`,
  `browser_worker_approval_ttl_seconds`, `browser_worker_handoff_ttl_seconds`.
  (Distinct from `deepspace_research_browser_*`, which belongs to research.)

## Security & tenancy notes
- `browser_available()` requires enabled flag, URL and token all set.
- Only credential-free public HTTPS URLs on port 443 are accepted; IP literals, single-label and
  private/local/internal hostnames are rejected. DNS/rebinding protection is enforced in the worker and
  egress proxy (per `validate_browser_url` docstring), not here.
- Sites require explicit user approval; handoff requests are approvals too.
- Service binds DB tenant/user context (`set_db_tenant_context`, `set_db_user_context`) and filters by `tenant_id`/`user_id`.
- Worker results are sanitised/scrubbed of secrets before returning (`_sanitize_worker_result`, `_scrub_value`).

## Tests
`backend/tests/unit/test_browser_policy.py`, `backend/tests/unit/test_browser_service.py`.
(`test_browser_reader.py` tests `app.deepspace.services.research.browser_reader`, not this package.)

## Related docs
- [docs/capabilities/15-native-browser-use.md](../../docs/capabilities/15-native-browser-use.md)
- [docs/capabilities/03-browser-research.md](../../docs/capabilities/03-browser-research.md)
