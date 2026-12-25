"""Offline golden evaluation cases for AverQel's skill retriever."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SkillEvalCase:
    name: str
    query: str
    expected_top_slug: str | None


SKILL_RETRIEVAL_CASES: tuple[SkillEvalCase, ...] = (
    SkillEvalCase(
        name="pdf_report",
        query="create a PDF report summarizing Q4 results",
        expected_top_slug="create-pdf",
    ),
    SkillEvalCase(
        name="slide_deck",
        query="build a presentation slide deck for the launch",
        expected_top_slug="create-pptx",
    ),
    SkillEvalCase(
        name="spreadsheet",
        query="prepare an Excel spreadsheet budget tracker",
        expected_top_slug="create-spreadsheet",
    ),
    SkillEvalCase(
        name="word_doc",
        query="draft a Word docx memo for engineering",
        expected_top_slug="create-docx",
    ),
    SkillEvalCase(
        name="inbox_triage",
        query="clean up my unread gmail inbox",
        expected_top_slug="inbox-cleanup",
    ),
    SkillEvalCase(
        name="pr_review",
        query="review this pull request diff for risks",
        expected_top_slug="github-pr-review",
    ),
    SkillEvalCase(
        name="unrelated_math",
        query="what is 2 + 2?",
        expected_top_slug=None,
    ),
)
