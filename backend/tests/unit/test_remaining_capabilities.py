"""Unit tests for Redis bridge pub/sub, skill embeddings, onboarding, timings, budget, and evals."""

from __future__ import annotations

import asyncio
import time
import uuid
from typing import Any

import pytest

from app.deepspace.services.runtime.cost_budget import (
    CostBudgetPolicy,
    estimate_token_cost_usd,
    evaluate_budget,
)
from app.deepspace.services.runtime.turn_timings import TurnTimer
from app.desktop_bridge.services.hub import DesktopBridgeError, DesktopBridgeHub
from app.desktop_bridge.services.pubsub import invoke_channel, presence_key, reply_channel
from app.onboarding.services.checklist import build_onboarding_checklist
from app.skills.builtin import load_builtin_skills
from app.skills.evals import run_all_evals
from app.skills.services.embeddings import build_skill_embedding_text, hash_embedding
from app.skills.services.semantic import hybrid_retrieve_skills

pytestmark = pytest.mark.unit_no_db


class _FakeSocket:
    def __init__(self, hub: DesktopBridgeHub, tenant_id: uuid.UUID, user_id: uuid.UUID) -> None:
        self.hub = hub
        self.tenant_id = tenant_id
        self.user_id = user_id

    async def send_json(self, data: dict[str, Any]) -> None:
        if data.get("type") == "bridge.invoke":
            self.hub.resolve_result(
                tenant_id=self.tenant_id,
                user_id=self.user_id,
                request_id=data["request_id"],
                payload={"ok": True, "result": {"entries": ["hello.txt"]}},
            )


class _FakeBus:
    def __init__(self) -> None:
        self.presence: dict[tuple[str, str], dict[str, Any]] = {}
        self.handlers: dict[str, tuple[Any, Any]] = {}


class _FakePubSubAdapter:
    def __init__(self, bus: _FakeBus, worker_id: str) -> None:
        self._bus = bus
        self._worker_id = worker_id
        self.active = True

    async def set_presence(
        self, *, tenant_id: str, user_id: str, record: dict[str, Any], ttl_seconds: int = 90
    ) -> None:
        self._bus.presence[(tenant_id, user_id)] = record

    async def clear_presence(self, *, tenant_id: str, user_id: str, connection_id: str) -> None:
        cur = self._bus.presence.get((tenant_id, user_id))
        if cur and cur.get("connection_id") == connection_id:
            self._bus.presence.pop((tenant_id, user_id), None)

    async def get_presence(self, *, tenant_id: str, user_id: str) -> dict[str, Any] | None:
        return self._bus.presence.get((tenant_id, user_id))

    async def publish_invoke(self, target_worker_id: str, payload: dict[str, Any]) -> bool:
        pair = self._bus.handlers.get(target_worker_id)
        if not pair:
            return False
        asyncio.create_task(pair[0](payload))
        return True

    async def publish_reply(self, origin_worker_id: str, payload: dict[str, Any]) -> bool:
        pair = self._bus.handlers.get(origin_worker_id)
        if not pair:
            return False
        asyncio.create_task(pair[1](payload))
        return True


def test_desktop_bridge_cross_worker_pubsub_routing() -> None:
    async def _run() -> None:
        bus = _FakeBus()
        hub_a = DesktopBridgeHub(worker_id="worker-a")
        hub_b = DesktopBridgeHub(worker_id="worker-b")
        ps_a = _FakePubSubAdapter(bus, "worker-a")
        ps_b = _FakePubSubAdapter(bus, "worker-b")
        hub_a._pubsub = ps_a  # type: ignore[assignment]
        hub_b._pubsub = ps_b  # type: ignore[assignment]
        bus.handlers["worker-a"] = (hub_a._handle_remote_invoke, hub_a._handle_remote_reply)
        bus.handlers["worker-b"] = (hub_b._handle_remote_invoke, hub_b._handle_remote_reply)

        tid = uuid.uuid4()
        uid = uuid.uuid4()
        sock = _FakeSocket(hub_a, tid, uid)
        conn = hub_a.register(
            tenant_id=tid,
            user_id=uid,
            socket=sock,
            capabilities={"fs.list": True},
        )
        await asyncio.sleep(0.01)

        status_from_b = await hub_b.status_async(tenant_id=tid, user_id=uid)
        assert status_from_b["connected"] is True
        assert status_from_b["connection_id"] == conn.connection_id

        result = await hub_b.invoke(
            tenant_id=tid,
            user_id=uid,
            tool="fs.list",
            args={"path": "/tmp/demo"},
        )
        assert result == {"entries": ["hello.txt"]}

    asyncio.run(_run())


def test_skill_hash_embeddings_and_hybrid_retrieval() -> None:
    skills = load_builtin_skills()
    vectors = {s.slug: hash_embedding(build_skill_embedding_text(s)) for s in skills}
    q = "build a presentation slide deck for my launch"
    matches = hybrid_retrieve_skills(
        skills,
        q,
        query_embedding=hash_embedding(q),
        skill_embeddings=vectors,
        top_k=3,
    )
    assert matches
    assert matches[0].skill.slug == "create-pptx"


def test_onboarding_checklist_computes_live_counts() -> None:
    class _FakeDb:
        def __init__(self, values: list[int]) -> None:
            self._values = values
            self._idx = 0

        def scalar(self, _stmt: object) -> int:
            val = self._values[self._idx]
            self._idx += 1
            return val

    report = build_onboarding_checklist(
        _FakeDb([1, 0, 2, 1, 0]),  # type: ignore[arg-type]
        tenant_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
    )
    assert report["total_count"] == 5
    assert report["completed_count"] == 3
    assert report["progress_percent"] == 60
    assert report["all_completed"] is False


def test_turn_timer_and_cost_budget() -> None:
    timer = TurnTimer()
    with timer.phase("retrieval"):
        time.sleep(0.002)
    timer.record("synthesis", 12.5)
    summary = timer.to_dict()
    assert summary["span_count"] == 2
    assert summary["total_ms"] >= 0.0  # type: ignore[operator]
    phases = summary["phases_ms"]
    assert isinstance(phases, dict) and phases["synthesis"] == 12.5

    cost = estimate_token_cost_usd(input_tokens=100_000, output_tokens=50_000)
    assert cost == pytest.approx(0.75)

    policy = CostBudgetPolicy(max_usd=1.0, warning_ratio=0.8)
    assert evaluate_budget(0.5, policy).status == "ok"
    assert evaluate_budget(0.85, policy).status == "warning"
    assert evaluate_budget(1.0, policy).status == "exceeded"


def test_agent_eval_harness_passes_all_cases() -> None:
    report = run_all_evals()
    assert report.total_count == 9
    assert report.passed_count == report.total_count, [r for r in report.results if not r.passed]
    assert report.pass_rate == 1.0


def test_pubsub_key_helpers_and_offline_status() -> None:
    assert presence_key("t1", "u1") == "averqel:desktop_bridge:presence:t1:u1"
    assert invoke_channel("w1") == "averqel:desktop_bridge:invoke:w1"
    assert reply_channel("w1") == "averqel:desktop_bridge:reply:w1"

    async def _run() -> None:
        hub = DesktopBridgeHub(worker_id="solo")
        tid = uuid.uuid4()
        uid = uuid.uuid4()
        st = await hub.status_async(tenant_id=tid, user_id=uid)
        assert st["connected"] is False
        with pytest.raises(DesktopBridgeError) as exc_info:
            await hub.invoke(tenant_id=tid, user_id=uid, tool="fs.list", args={})
        assert exc_info.value.code == "BRIDGE_OFFLINE"

    asyncio.run(_run())
