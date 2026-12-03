import json

import pytest

from app.deepspace.api.chats import _replace_visual_fence_content, _stable_block_id

pytestmark = pytest.mark.unit_no_db


def test_replace_visual_fence_matches_hash_id_when_source_markdown_is_edited():
    original_body = json.dumps(
        {
            "type": "line",
            "title": "AI Model Size Evolution",
            "data": [
                {"label": "2012 · AlexNet", "value": 0.06},
                {"label": "2014 · VGG-16", "value": 0.14},
            ],
        },
        indent=2,
    )
    content = f"Here is the chart:\n\n```chart\n{original_body}\n```\n"
    block_id = _stable_block_id("deepspace-chart", original_body)

    edited_block = {
        "id": block_id,
        "type": "chart",
        "title": "AI Model Size Evolution",
        "chart_type": "line",
        "series": [
            {"label": "2012 · AlexNet", "value": 0.06},
            {"label": "2014 · VGG-16", "value": 0.14},
            {"label": "Point 3", "value": 540},
        ],
        # Frontend withSynchronizedChartSource overwrites source_markdown with new JSON.
        "source_markdown": json.dumps(
            {
                "title": "AI Model Size Evolution",
                "chart_type": "line",
                "series": [
                    {"label": "2012 · AlexNet", "value": 0.06},
                    {"label": "2014 · VGG-16", "value": 0.14},
                    {"label": "Point 3", "value": 540},
                ],
            }
        ),
    }

    updated = _replace_visual_fence_content(
        content,
        block_id=block_id,
        block=edited_block,
        previous_block=None,
    )

    assert updated != content
    assert "Point 3" in updated
    assert "540" in updated
    assert f'"id": "{block_id}"' in updated


def test_replace_visual_fence_updates_second_fence_and_json_fence():
    first_body = json.dumps({"title": "Summary", "items": [{"label": "A", "value": "1"}]})
    second_body = json.dumps(
        {
            "type": "bar",
            "title": "Latency",
            "data": [{"label": "P50", "value": 10}, {"label": "P99", "value": 50}],
        },
        indent=2,
    )
    content = f"```card\n{first_body}\n```\n\n" f"```json\n{second_body}\n```\n"
    block_id = _stable_block_id("deepspace-chart", second_body)

    edited_block = {
        "id": block_id,
        "type": "chart",
        "title": "Latency",
        "chart_type": "bar",
        "series": [
            {"label": "P50", "value": 12},
            {"label": "P99", "value": 50},
            {"label": "P999", "value": 120},
        ],
        "source_markdown": '{"changed":true}',
    }

    updated = _replace_visual_fence_content(
        content,
        block_id=block_id,
        block=edited_block,
        previous_block=None,
    )

    assert first_body in updated
    assert "P999" in updated
    assert "120" in updated
    assert f'"id": "{block_id}"' in updated
