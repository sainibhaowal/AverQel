"""Browser automation service tests with a fake DB session and worker client."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.browser.models import BrowserSiteApproval
from app.browser.services.actions import public_browser_arguments
from app.browser.services.client import BrowserWorkerClient, BrowserWorkerError
from app.browser.services.policy import validate_site
from app.browser.services.service import (
    BrowserApprovalError,
    BrowserAutomationService,
)


class FakeResult:
    def __init__(self, *, scalar=None, scalars=None, rowcount=0):
        self._scalar = scalar
        self._scalars = list(scalars or [])
        self.rowcount = rowcount

    def scalar_one_or_none(self):
        return self._scalar

    def scalars(self):
        return self

    def all(self):
        return list(self._scalars)

    def first(self):
        return self._scalars[0] if self._scalars else None


class FakeSession:
    def __init__(self, results):
        self._results = list(results)
        self.calls = []
        self.committed = 0
        self.rolled_back = False
        self.added = []

    def execute(self, stmt, params=None):
        self.calls.append(stmt)
        if not self._results:
            raise AssertionError(f"no more fake results for {stmt!r}")
        return self._results.pop(0)

    def commit(self):
        self.committed += 1

    def rollback(self):
        self.rolled_back = True

    def add(self, obj):
        self.added.append(obj)

    def flush(self):
        pass


class FakeWorkerClient:
    def __init__(self, *, sessions=None, acts=None):
        self.sessions = sessions or {}
        self.acts = acts or {}
        self.closed = []
        self.created = []

    async def create_session(self, *, allowed_sites, ttl_seconds):
        self.created.append((list(allowed_sites), int(ttl_seconds)))
        return {"session_id": str(uuid4()), "expires_at": None}

    async def act(self, session_id, action):
        self.acts.append((session_id, action))
        return dict(self.acts.get(session_id, {"status": "ok", "site": "example.com"}))

    async def close_session(self, session_id):
        self.closed.append(session_id)
        return {"closed": True}

    async def add_site(self, session_id, site):
        return {"ok": True}


def _row(status="pending", site="example.com", kind="browser_site", decision=None):
    now = datetime.now(UTC)
    return SimpleNamespace(
        id=uuid4(),
        tenant_id=uuid4(),
        user_id=uuid4(),
        product="deepspace",
        conversation_id=None,
        kind=kind,
        site=site,
        worker_session_id=None,
        status=status,
        tool_input={"action": "open", "url": "https://example.com/"},
        message="m",
        resolution_note=None,
        requested_at=now,
        expires_at=now + timedelta(seconds=3600),
        resolved_at=None,
        updated_at=now,
        created_at=now,
    )


def _settings():
    return SimpleNamespace(
        browser_worker_enabled=True,
        browser_worker_url="http://browser-worker:3030",
        browser_worker_token="a" * 32,
        browser_worker_timeout_seconds=20,
        browser_worker_session_ttl_seconds=300,
        browser_worker_approval_ttl_seconds=1800,
        browser_worker_handoff_ttl_seconds=900,
    )


def _service(db, *, worker=None):
    import app.browser.services.service.approvals as service_module

    service_module.set_db_tenant_context = lambda *a, **k: None
    service_module.set_db_user_context = lambda *a, **k: None
    return BrowserAutomationService(
        db, _settings(), worker_client=worker or BrowserWorkerClient(_settings())
    )


def test_sanitize_worker_result_redacts_fill_and_url():
    raw = {
        "status": "ok",
        "site": "example.com",
        "url": "https://example.com/page?token=abc#frag",
        "title": "Page",
        "text": "filled secret-value here",
        "elements": [{"ref": "e1", "tag": "input", "label": "Email", "value": "secret-value"}],
    }
    result = BrowserAutomationService._sanitize_worker_result(
        raw, action="fill", site_hint="example.com", scrub_value="secret-value"
    )
    assert result["status"] == "ok"
    assert result["action"] == "fill"
    assert result["url"] == "https://example.com/page"
    assert "secret-value" not in str(result)
    assert "abc" not in str(result)
    assert "frag" not in str(result)
    assert result["text"] == "filled [redacted] here"


@pytest.mark.asyncio
async def test_continue_after_approval_pending_returns_payload():
    row = _row()
    db = FakeSession([FakeResult(scalar=row)])
    svc = _service(db)

    out = await svc.continue_after_approval(
        row.id, tenant_id=row.tenant_id, user_id=row.user_id, product="deepspace"
    )
    assert out["status"] == "pending_approval"
    assert out["approval_id"] == str(row.id)
    assert out["site"] == "example.com"


@pytest.mark.asyncio
async def test_resolve_approval_approved_sets_site_and_returns_prompt():
    row = _row()
    db = FakeSession(
        [
            FakeResult(scalar=row),  # select approval row
            FakeResult(scalar=None),  # no existing site approval -> create
        ]
    )
    svc = _service(db)

    out = await svc.resolve_approval(
        row.id,
        tenant_id=row.tenant_id,
        user_id=row.user_id,
        decision="approved",
        product="deepspace",
    )

    assert out["decision"] == "approved"
    assert out["status"] == "approved"
    assert "approved" in out["resume_prompt"].lower()
    assert db.committed >= 1
    created = db.added[-1]
    assert isinstance(created, BrowserSiteApproval)
    assert created.decision == "approved"
    assert created.site == validate_site("example.com")


@pytest.mark.asyncio
async def test_resolve_approval_denied_sets_site_denied():
    row = _row()
    db = FakeSession(
        [
            FakeResult(scalar=row),  # select approval row
            FakeResult(scalar=None),  # no existing site approval
            FakeResult(scalars=[], rowcount=0),  # no active sessions to close
        ]
    )
    svc = _service(db)

    out = await svc.resolve_approval(
        row.id,
        tenant_id=row.tenant_id,
        user_id=row.user_id,
        decision="denied",
        product="deepspace",
    )

    assert out["decision"] == "denied"
    created = db.added[-1]
    assert isinstance(created, BrowserSiteApproval)
    assert created.decision == "denied"
    assert created.revoked_at is not None


@pytest.mark.asyncio
async def test_resolve_approval_expired_raises_410():
    row = _row(status="pending")
    row.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    db = FakeSession([FakeResult(scalar=row)])
    svc = _service(db)

    with pytest.raises(BrowserApprovalError) as exc:
        await svc.resolve_approval(
            row.id,
            tenant_id=row.tenant_id,
            user_id=row.user_id,
            decision="approved",
            product="deepspace",
        )
    assert exc.value.code == "APPROVAL_EXPIRED"
    assert exc.value.status_code == 410


@pytest.mark.asyncio
async def test_resolve_approval_already_resolved_raises_409():
    row = _row(status="approved")
    db = FakeSession([FakeResult(scalar=row)])
    svc = _service(db)

    with pytest.raises(BrowserApprovalError) as exc:
        await svc.resolve_approval(
            row.id,
            tenant_id=row.tenant_id,
            user_id=row.user_id,
            decision="denied",
            product="deepspace",
        )
    assert exc.value.code == "APPROVAL_ALREADY_RESOLVED"
    assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_worker_client_rejects_bad_session_id():
    client = BrowserWorkerClient(_settings())
    with pytest.raises(BrowserWorkerError, match="Browser session id is invalid"):
        await client.act("not-a-uuid", {"action": "observe"})


def test_public_arguments_never_contain_fill_value():
    out = public_browser_arguments({"action": "select", "ref": "e2", "value": "Option B"})
    assert out == {"action": "select", "ref": "e2", "value": "Option B"}
    out = public_browser_arguments({"action": "fill", "ref": "e2", "value": "hunter2"})
    assert out["value"] == "[redacted]"
