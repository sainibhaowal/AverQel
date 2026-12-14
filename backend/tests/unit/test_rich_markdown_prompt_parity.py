from __future__ import annotations

import pytest

from app.deepspace.services.chat_service import DEEPSPACE_RESPONSE_FORMAT_POLICY
from app.query.services.prompt_templates import PromptTemplates
from app.voice.api.aevora import AEVORA_SYSTEM_IDENTITY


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
    )
    prompts = {
        "DeepSpace": DEEPSPACE_RESPONSE_FORMAT_POLICY,
        "Grounded Query": PromptTemplates.BASE_SYSTEM_PROMPT,
        "Aevora": AEVORA_SYSTEM_IDENTITY,
    }

    for surface, prompt in prompts.items():
        for feature in shared_features:
            assert (
                feature in prompt
            ), f"{surface} prompt is missing rich Markdown guidance for {feature}"
