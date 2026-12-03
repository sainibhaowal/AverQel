from __future__ import annotations

import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.auth.dependencies import AuthContext
from app.core.errors import ApiError
from app.voice.api import aevora


@pytest.mark.unit_no_db
def test_widget_html_save_is_persisted_in_the_authenticated_aevora_workspace(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr(
        aevora,
        "get_settings",
        lambda: SimpleNamespace(storage_local_root=str(tmp_path)),
    )
    owner = AuthContext(
        user_id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        roles=frozenset(),
        token_id="widget-save-test",
    )
    source = '<!doctype html><button id="go">Run</button>'

    saved = aevora.save_aevora_file(
        "widget-123.html",
        aevora.AevoraFileWriteRequest(content=source),
        owner,
    )
    loaded = aevora.read_aevora_file("widget-123.html", owner)

    assert saved["filename"] == "widget-123.html"
    assert saved["content"] == source
    assert loaded["content"] == source
    assert loaded["extension"] == "html"

    other_user = AuthContext(
        user_id=uuid.uuid4(),
        tenant_id=owner.tenant_id,
        roles=frozenset(),
        token_id="widget-save-other-user",
    )
    with pytest.raises(ApiError) as error:
        aevora.read_aevora_file("widget-123.html", other_user)
    assert error.value.code == "FILE_NOT_FOUND"
