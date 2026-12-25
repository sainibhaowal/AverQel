from __future__ import annotations

import pytest

from app.deepspace.services.chat.chat_service import DEEPSPACE_RESPONSE_FORMAT_POLICY
from app.query.services.generation.prompt_templates import PromptTemplates
from app.voice.api.aevora import AEVORA_SYSTEM_IDENTITY
from app.voice.services.pipeline_runtime import PIPELINE_NARRATION_INSTRUCTION


@pytest.mark.unit_no_db
def test_rich_markdown_guidance_stays_aligned_across_assistant_surfaces() -> None:
    shared_features = (
        "[!TIP]",
        "[!CARD]",
        "[!DETAILS]",
        "[!COLLAPSE]",
        "pill:done",
        "kbd:Ctrl+K",
        "chart_type",
        "deepspace.visual.v1",
        "This capability guidance applies to DeepSpace, Grounded Query, and Aevora",
        "do not claim the assistant or app lacks that supported capability",
        "1–240 elements",
        "sphere",
        "infographic",
        "feature_grid",
        "```graph",
        "```calendar",
        "```component-preview",
        "```email",
        "```files",
        "```menu",
        "```notification",
        "```radar",
        "```cta",
        "```kpi",
        "```tweet",
        "```weather",
        "```workflow",
        "```goal",
        "```todo",
        "```gauge",
        "generative-ui",
        "svg",
        "diff",
        # Phase 0 hygiene: gallery shape and card evaluation/referral shapes
        "```gallery",
        '"layout": "evaluation"',
        '"layout": "referral"',
    )
    prompts = {
        "DeepSpace": DEEPSPACE_RESPONSE_FORMAT_POLICY,
        "Grounded Query": PromptTemplates.BASE_SYSTEM_PROMPT,
        "Aevora": AEVORA_SYSTEM_IDENTITY + PIPELINE_NARRATION_INSTRUCTION,
    }

    for surface, prompt in prompts.items():
        for feature in shared_features:
            assert (
                feature in prompt
            ), f"{surface} prompt is missing rich Markdown guidance for {feature}"
        assert "openui-lang" not in prompt, f"{surface} prompt still contains openui-lang"


@pytest.mark.unit_no_db
def test_rich_prompt_has_no_fence_kind_contradictions() -> None:
    from app.core.rich_markdown_prompt import SHARED_RICH_MARKDOWN_PROMPT

    # radar/gauge/stats are valid extended fence kinds taught below; the
    # prompt must not also forbid them as fence-kind names.
    assert "radar, gauge) as fence kinds" not in SHARED_RICH_MARKDOWN_PROMPT
    assert "feature_grid, stats) as fence kinds" not in SHARED_RICH_MARKDOWN_PROMPT
    assert "```radar" in SHARED_RICH_MARKDOWN_PROMPT
    assert "```gauge" in SHARED_RICH_MARKDOWN_PROMPT
    assert "```kpi" in SHARED_RICH_MARKDOWN_PROMPT
    assert "VALID FENCE KINDS FOR VISUAL BLOCKS" in SHARED_RICH_MARKDOWN_PROMPT
