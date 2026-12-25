"""Unit tests for the AverQel Agent Skills (SKILL.md) parser, built-ins, and GitHub installer."""

from __future__ import annotations

import uuid
from unittest.mock import MagicMock, patch

import pytest

from app.deepspace.services.runtime import DeepSpaceToolPolicy
from app.skills.builtin import get_builtin_skill, load_builtin_skills
from app.skills.parser import (
    MAX_SKILL_BYTES,
    parse_skill_markdown,
    render_skill_markdown,
)
from app.skills.services.github_installer import normalize_github_skill_url
from app.skills.services.prompt_injection import format_enabled_skills_prompt
from app.skills.services.retriever import retrieve_relevant_skills
from app.skills.services.semantic import (
    cosine_similarity,
    hybrid_retrieve_skills,
    reciprocal_rank_fusion,
)
from app.skills.services.tool import (
    LOAD_SKILL_TOOL_DEFINITION,
    LOAD_SKILL_TOOL_NAME,
    execute_load_skill,
    search_skills_index,
)

pytestmark = pytest.mark.unit_no_db


def test_parse_and_render_skill_markdown_roundtrip() -> None:
    rendered = render_skill_markdown(
        name="Weekly Exec Summary",
        description="Draft crisp Friday leadership updates.",
        category="productivity",
        tags=["writing", "exec", "weekly"],
        version="1.2.0",
        body="# Weekly Exec Summary\n\n1. Highlight wins.\n2. List risks.\n",
    )
    parsed = parse_skill_markdown(rendered)
    assert parsed.slug == "weekly-exec-summary"
    assert parsed.name == "Weekly Exec Summary"
    assert parsed.description == "Draft crisp Friday leadership updates."
    assert parsed.category == "productivity"
    assert parsed.tags == ("writing", "exec", "weekly")
    assert parsed.version == "1.2.0"
    assert "Highlight wins." in parsed.body


def test_parser_rejects_unclosed_frontmatter_empty_body_and_oversized_content() -> None:
    with pytest.raises(ValueError, match="closing"):
        parse_skill_markdown("---\nname: Broken\n# no closing")
    with pytest.raises(ValueError, match="body"):
        parse_skill_markdown("---\nname: Empty\n---\n   \n")
    with pytest.raises(ValueError, match="limit"):
        parse_skill_markdown("x" * (MAX_SKILL_BYTES + 10))


def test_all_builtin_skills_load_and_validate_cleanly() -> None:
    builtins = load_builtin_skills()
    assert len(builtins) == 8
    slugs = {skill.slug for skill in builtins}
    assert {
        "create-pdf",
        "create-docx",
        "create-pptx",
        "create-spreadsheet",
        "inbox-cleanup",
        "plan-my-day",
        "github-pr-review",
        "research-brief",
    }.issubset(slugs)
    assert get_builtin_skill("create-pdf") is not None


def test_normalize_github_skill_url_accepts_only_safe_github_markdown_urls() -> None:
    assert (
        normalize_github_skill_url(
            "https://github.com/averqel/skills/blob/main/recipes/brief/SKILL.md"
        )
        == "https://raw.githubusercontent.com/averqel/skills/main/recipes/brief/SKILL.md"
    )
    assert (
        normalize_github_skill_url(
            "https://raw.githubusercontent.com/averqel/skills/main/recipes/brief/SKILL.md"
        )
        == "https://raw.githubusercontent.com/averqel/skills/main/recipes/brief/SKILL.md"
    )

    for bad_url in (
        "http://github.com/owner/repo/blob/main/SKILL.md",
        "https://evil.example.com/owner/repo/blob/main/SKILL.md",
        "https://github.com/owner/repo/blob/main/../etc/passwd.md",
        "https://github.com:8443/owner/repo/blob/main/SKILL.md",
        "https://github.com/owner/repo/blob/main/script.py",
    ):
        with pytest.raises(ValueError):
            normalize_github_skill_url(bad_url)


def test_format_enabled_skills_prompt_lists_enabled_skills_only() -> None:
    on_skill = parse_skill_markdown(
        "---\nname: Create PDF\ndescription: Build PDFs.\n---\n\n# PDF Steps\n\n1. Add title.\n",
        fallback_slug="create-pdf",
    )
    with patch(
        "app.skills.services.prompt_injection._load_enabled_parsed_skills",
        return_value=[on_skill],
    ):
        catalog_prompt = format_enabled_skills_prompt(MagicMock(), uuid.uuid4(), uuid.uuid4())
        active_prompt = format_enabled_skills_prompt(
            MagicMock(),
            uuid.uuid4(),
            uuid.uuid4(),
            user_query="Please create a PDF report",
        )

    assert "Enabled AverQel Skills" in catalog_prompt
    assert "[create-pdf] Create PDF" in catalog_prompt
    assert "Active AverQel Skills" in active_prompt
    assert "1. Add title." in active_prompt


def test_dynamic_retriever_selects_exact_skills_among_120_installed() -> None:
    builtins = list(load_builtin_skills())
    noise = [
        parse_skill_markdown(
            f"---\nname: Custom Tool {i}\ndescription: Unrelated helper number {i}.\n"
            f"category: misc\ntags: [helper{i}, utility{i}]\n---\n\n# Tool {i}\n\nDo unrelated thing {i}.\n",
            fallback_slug=f"custom-tool-{i}",
        )
        for i in range(120)
    ]
    all_skills = [*noise, *builtins]

    pdf_matches = retrieve_relevant_skills(all_skills, "can you create a PDF report for Q4?")
    assert pdf_matches and pdf_matches[0].skill.slug == "create-pdf"

    pr_matches = retrieve_relevant_skills(all_skills, "please review this pull request diff")
    assert pr_matches and pr_matches[0].skill.slug == "github-pr-review"

    mail_matches = retrieve_relevant_skills(all_skills, "clean up my unread gmail inbox")
    assert mail_matches and mail_matches[0].skill.slug == "inbox-cleanup"

    # Unrelated question must NOT inject noise
    unrelated = retrieve_relevant_skills(all_skills, "what is 2 + 2?")
    assert unrelated == []


def test_stage2_semantic_cosine_and_rrf_fusion_surfaces_indirect_match() -> None:
    exec_memo = parse_skill_markdown(
        "---\nname: Executive Memo\ndescription: Distill notes for leadership.\n---\n\n# Memo\n\nKeep brief.\n",
        fallback_slug="executive-memo",
    )
    other = parse_skill_markdown(
        "---\nname: Recipe Finder\ndescription: Find dinner ideas.\n---\n\n# Dinner\n\nCook.\n",
        fallback_slug="recipe-finder",
    )
    assert round(cosine_similarity([1.0, 0.0], [1.0, 0.0]), 4) == 1.0
    assert cosine_similarity([1.0, 0.0], [0.0, 1.0]) == 0.0
    assert cosine_similarity([], [1.0]) == 0.0

    # Zero lexical overlap, yet semantic embeddings find Executive Memo cleanly.
    fused = hybrid_retrieve_skills(
        [exec_memo, other],
        "boil these messy notes down for the CEO",
        query_embedding=[0.9, 0.1],
        skill_embeddings={
            "executive-memo": [0.92, 0.08],
            "recipe-finder": [0.05, 0.99],
        },
        top_k=2,
    )
    assert fused and fused[0].skill.slug == "executive-memo"
    assert reciprocal_rank_fusion(fused, fused, top_k=1)[0].skill.slug == "executive-memo"


def test_stage3_jit_load_skill_tool_and_search_index() -> None:
    assert LOAD_SKILL_TOOL_DEFINITION["function"]["name"] == LOAD_SKILL_TOOL_NAME
    assert DeepSpaceToolPolicy().is_read_only(LOAD_SKILL_TOOL_NAME) is True

    skill = parse_skill_markdown(
        "---\nname: Create PDF\ndescription: Build PDFs.\n---\n\n# Steps\n\n1. Title.\n",
        fallback_slug="create-pdf",
    )
    with patch(
        "app.skills.services.tool._load_enabled_parsed_skills",
        return_value=[skill],
    ):
        found = execute_load_skill(
            MagicMock(),
            tenant_id=uuid.uuid4(),
            user_id=uuid.uuid4(),
            slug="create-pdf",
        )
        missing = execute_load_skill(
            MagicMock(),
            tenant_id=uuid.uuid4(),
            user_id=uuid.uuid4(),
            slug="disabled-skill",
        )
        indexed = search_skills_index(
            MagicMock(),
            tenant_id=uuid.uuid4(),
            user_id=uuid.uuid4(),
            query="pdf",
        )

    assert found["ok"] is True
    assert "1. Title." in found["instructions"]
    assert missing["ok"] is False
    assert indexed and indexed[0]["slug"] == "create-pdf"
