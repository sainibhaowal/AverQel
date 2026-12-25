"""Unit tests for Aevora latest-turn alignment, anti-repetition, and RLS scoping."""

from __future__ import annotations

import pathlib

import pytest

from app.voice.services.aevora.core.constants import AEVORA_SYSTEM_IDENTITY

pytestmark = pytest.mark.unit_no_db

BACKEND_ROOT = pathlib.Path(__file__).resolve().parents[2]


def test_aevora_system_identity_enforces_latest_turn_focus_and_valid_tool_names() -> None:
    assert "workspace_briefing_schedule" not in AEVORA_SYSTEM_IDENTITY
    assert "workspace_briefing" in AEVORA_SYSTEM_IDENTITY
    assert "workspace_automations" in AEVORA_SYSTEM_IDENTITY
    assert "Latest-turn focus" in AEVORA_SYSTEM_IDENTITY
    assert "NEVER repeat an earlier refusal" in AEVORA_SYSTEM_IDENTITY


def test_aevora_session_context_caps_history_and_marks_background_only() -> None:
    src = (BACKEND_ROOT / "app" / "voice" / "services" / "aevora_sessions.py").read_text()
    assert "[-8:]" in src
    assert "background reference only" in src
    assert "NEVER repeat an unrelated earlier refusal" in src


def test_aevora_llm_stream_includes_tool_name_and_post_tool_grounding_reminder() -> None:
    src = (
        BACKEND_ROOT / "app" / "voice" / "services" / "aevora" / "providers" / "llm_stream.py"
    ).read_text()
    assert '"name": fn_name,' in src
    assert '"_grounding_note"' in src
    assert '"role": "system",\n                "content": (\n                    "Answer' not in src


def test_aevora_pipeline_skips_preemptive_reply_for_workspace_and_tool_queries() -> None:
    src = (
        BACKEND_ROOT / "app" / "voice" / "services" / "aevora" / "pipeline" / "pipeline_ws.py"
    ).read_text()
    assert "_needs_live_tools" in src
    assert "not _needs_live_tools" in src
    assert "inbox" in src
    assert "calendar" in src
    assert "[Tools used:" in src


def test_aevora_tools_binds_tenant_and_user_rls_context_for_all_db_sessions() -> None:
    src = (BACKEND_ROOT / "app" / "voice" / "services" / "aevora_tools.py").read_text()
    assert "def _scoped_session(auth: AuthContext)" in src
    assert "set_db_tenant_context(db, auth.tenant_id)" in src
    assert "set_db_user_context(db, auth.user_id)" in src
    assert "with SessionLocal()" not in src.replace("with SessionLocal() as db:", "", 1)
    assert src.count("with _scoped_session(auth)") == 7
