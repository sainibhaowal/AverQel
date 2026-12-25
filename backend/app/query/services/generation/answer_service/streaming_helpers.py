"""AnswerService streaming chunks, citations, and formatting (16 methods)."""

from __future__ import annotations

from app.query.services.generation.answer_service._base import AnswerServiceMixinBase
from app.query.services.generation.answer_service.constants import (
    STREAM_BUFFER_FLUSH_PUNCTUATION,
    STREAM_BUFFER_MAX_CHARS,
    STREAM_EVENT_CHART,
    STREAM_EVENT_DELTA,
    STREAM_EVENT_DIAGRAM,
    STREAM_EVENT_DONE,
    STREAM_EVENT_FOLLOWUPS,
    STREAM_EVENT_REPLACE,
    STREAM_EVENT_TABLE,
    Any,
    Iterator,
    QueryType,
    StreamChartPayload,
    StreamDiagramPayload,
    StreamEvent,
    StreamRenderHints,
    StructuredAnswerResponse,
    StructuredChartResponse,
    StructuredDiagramResponse,
    StructuredTableResponse,
    _salvage_loose_chart_payload,
    _unwrap_structured_json_candidate,
    hashlib,
    is_valid_mermaid_syntax,
    json,
    logger,
    normalize_visual_markdown,
    re,
    sanitize_mermaid_syntax,
)


class StreamingHelpersMixin(AnswerServiceMixinBase):
    def _emit_buffered_text_with_events(
        self,
        text: str,
        query_type: QueryType,
        *,
        suppress_done: bool = False,
        suppress_replace: bool = False,
    ) -> Iterator[StreamEvent]:
        for chunk in self._buffer_text_for_stream(text):
            yield StreamEvent(event=STREAM_EVENT_DELTA, data={"text": chunk})

        yield from self._emit_post_stream_events(
            text,
            query_type,
            emit_done=not suppress_done,
            emit_replace=not suppress_replace,
        )

    def _emit_post_stream_events(
        self,
        text: str,
        query_type: QueryType,
        *,
        emit_done: bool = True,
        emit_replace: bool = True,
        emitted_payloads: dict[str, dict[str, str]] | None = None,
    ) -> Iterator[StreamEvent]:
        structured = self._try_parse_structured_answer(text)
        final_content = (
            self._structured_answer_to_markdown(structured)
            if structured is not None
            else self._strip_markdown_metadata(text)
        )
        final_content, visual_errors = normalize_visual_markdown(final_content)
        if visual_errors:
            logger.warning("Demoted invalid visual Markdown fences: %s", visual_errors[:5])

        if emit_replace:
            yield StreamEvent(
                event=STREAM_EVENT_REPLACE,
                data={
                    "content": final_content,
                    "format": "structured" if structured is not None else "markdown",
                    "structured": (
                        structured.model_dump(mode="json") if structured is not None else None
                    ),
                },
            )

        table_payloads = (
            [self._build_table_payload(structured.comparison_table, index=1)]
            if structured is not None and structured.comparison_table is not None
            else []
        )
        for table_payload in table_payloads:
            if not self._should_emit_payload(emitted_payloads, "table", table_payload):
                continue
            yield StreamEvent(event=STREAM_EVENT_TABLE, data=table_payload)

        chart_payloads = (
            [self._build_chart_payload(structured.chart, index=1)]
            if structured is not None and structured.chart is not None
            else self._extract_chart_payloads(final_content)
        )
        for chart_payload in chart_payloads:
            if not self._should_emit_payload(emitted_payloads, "chart", chart_payload):
                continue
            yield StreamEvent(event=STREAM_EVENT_CHART, data=chart_payload)

        diagram_payloads = (
            [self._build_diagram_payload(structured.diagram, index=1)]
            if structured is not None and structured.diagram is not None
            else self._extract_diagram_payloads(final_content)
        )
        for diagram_payload in diagram_payloads:
            if not self._should_emit_payload(emitted_payloads, "diagram", diagram_payload):
                continue
            yield StreamEvent(event=STREAM_EVENT_DIAGRAM, data=diagram_payload)

        followups = (
            structured.follow_up_suggestions
            if structured is not None
            else self._extract_markdown_suggestions(text)
        )
        if followups:
            yield StreamEvent(event=STREAM_EVENT_FOLLOWUPS, data={"items": followups})

        if emit_done:
            yield StreamEvent(event=STREAM_EVENT_DONE, data={"completed": True})

    @staticmethod
    def _buffer_text_for_stream(text: str) -> Iterator[str]:
        """
        Buffer fallback text into smaller semantic chunks.
        This is still fallback-mode streaming, but it should not stall on long sentences
        or cut through words unnecessarily.
        """
        if not text:
            return

        tokens = re.findall(r"\S+\s*|\n", text)
        buffer: list[str] = []
        current_len = 0

        for token in tokens:
            token_len = len(token)
            if (
                buffer
                and current_len + token_len > STREAM_BUFFER_MAX_CHARS
                and not token.endswith(tuple(STREAM_BUFFER_FLUSH_PUNCTUATION))
            ):
                chunk = "".join(buffer).strip()
                if chunk:
                    yield chunk
                buffer = []
                current_len = 0

            buffer.append(token)
            current_len += token_len

            if (
                token.rstrip().endswith(STREAM_BUFFER_FLUSH_PUNCTUATION)
                or current_len >= STREAM_BUFFER_MAX_CHARS
            ):
                chunk = "".join(buffer).strip()
                if chunk:
                    yield chunk
                buffer = []
                current_len = 0

        if buffer:
            chunk = "".join(buffer).strip()
            if chunk:
                yield chunk

    @staticmethod
    def _build_render_hints(text: str, query_type: QueryType) -> StreamRenderHints:
        lowered = text.lower()
        return StreamRenderHints(
            has_table_markdown="|" in text and "---" in text,
            has_code_block="```" in text,
            has_chart_hint=("chart data" in lowered) or ("graph" in lowered) or ("plot" in lowered),
            has_bullets=("\n-" in text) or ("\n*" in text) or ("\n1." in text),
            query_type=(query_type.value if hasattr(query_type, "value") else str(query_type)),
        )

    @staticmethod
    def _try_parse_structured_answer(text: str) -> StructuredAnswerResponse | None:
        if not text:
            return None
        candidate = _unwrap_structured_json_candidate(text)
        if not candidate.startswith("{"):
            return None
        try:
            return StructuredAnswerResponse.model_validate_json(candidate)
        except Exception:  # noqa: BLE001
            return StreamingHelpersMixin._salvage_structured_answer(candidate)

    @staticmethod
    def _salvage_structured_answer(candidate: str) -> StructuredAnswerResponse | None:
        try:
            parsed = json.loads(candidate)
        except Exception:  # noqa: BLE001
            return None

        if not isinstance(parsed, dict):
            return None

        payload: dict[str, Any] = {
            "key_findings": (
                [str(item).strip() for item in parsed.get("key_findings", []) if str(item).strip()]
                if isinstance(parsed.get("key_findings"), list)
                else []
            ),
            "detailed_analysis": str(parsed.get("detailed_analysis", "") or ""),
            "limitations": str(parsed.get("limitations", "") or ""),
            "conclusion": str(parsed.get("conclusion", "") or ""),
            "confidence_score": float(parsed.get("confidence_score", 0.0) or 0.0),
            "follow_up_suggestions": (
                [
                    str(item).strip()
                    for item in parsed.get("follow_up_suggestions", [])
                    if str(item).strip()
                ]
                if isinstance(parsed.get("follow_up_suggestions"), list)
                else []
            ),
        }

        comparison_table = parsed.get("comparison_table")
        if isinstance(comparison_table, dict):
            try:
                payload["comparison_table"] = StructuredTableResponse.model_validate(
                    comparison_table
                )
            except Exception:  # noqa: BLE001
                logger.debug("Discarding invalid salvaged comparison_table.", exc_info=True)

        chart = parsed.get("chart")
        if isinstance(chart, dict):
            try:
                payload["chart"] = StructuredChartResponse.model_validate(chart)
            except Exception:  # noqa: BLE001
                loose_chart = _salvage_loose_chart_payload(
                    chart,
                    payload["confidence_score"],
                )
                if loose_chart is not None:
                    payload["chart"] = loose_chart
                else:
                    logger.debug("Discarding invalid salvaged chart.", exc_info=True)

        diagram = parsed.get("diagram")
        if isinstance(diagram, dict):
            try:
                payload["diagram"] = StructuredDiagramResponse.model_validate(diagram)
            except Exception:  # noqa: BLE001
                logger.debug("Discarding invalid salvaged diagram.", exc_info=True)

        has_structured_signal = any(
            [
                payload["key_findings"],
                payload["detailed_analysis"],
                payload["limitations"],
                payload["conclusion"],
                payload.get("comparison_table"),
                payload.get("chart"),
                payload.get("diagram"),
                payload["follow_up_suggestions"],
            ]
        )
        if not has_structured_signal:
            return None

        try:
            return StructuredAnswerResponse.model_validate(payload)
        except Exception:  # noqa: BLE001
            logger.debug("Failed to salvage structured answer payload.", exc_info=True)
            return None

    @staticmethod
    def _structured_answer_to_markdown(answer: StructuredAnswerResponse) -> str:
        sections: list[str] = []

        # ── Diagram Handling (Absolute TOP) ──
        has_diagram = (
            answer.diagram
            and answer.diagram.source == "mermaid"
            and (answer.diagram.syntax or "").strip()
        )

        analysis_text = answer.detailed_analysis or ""

        if has_diagram:
            syntax = answer.diagram.syntax.strip()
            # Self-heal common LLM syntax errors
            import re

            syntax = re.sub(
                r"^graph\s+(TD|LR|BT|RL)([A-Za-z])",
                r"graph \1\n\2",
                syntax,
                flags=re.MULTILINE,
            )
            syntax = re.sub(r"(subgraph)(\S)", r"\1 \2", syntax, flags=re.MULTILINE)

            # Absolute Top Placement
            sections.append(f"### {answer.diagram.title or 'Diagram'}\n\n```mermaid\n{syntax}\n```")

            # STRIP inline duplicates from detailed_analysis to prevent "jumping down"
            # We look for any mermaid code block that matches the core syntax signature
            def get_signature(text: str) -> str:
                return "".join(text.split()).replace('"', "").replace("'", "")

            syntax_sig = get_signature(syntax)

            # Find and remove inline mermaid blocks that match this syntax
            blocks = re.findall(r"```mermaid\s*([\s\S]*?)```", analysis_text)
            for block in blocks:
                if get_signature(block) == syntax_sig:
                    # Remove the block (including fences) from analysis_text
                    # Use a safely escaped version of the block for re.sub
                    escaped_block = re.escape(block.strip())
                    analysis_text = re.sub(
                        rf"```mermaid\s*{escaped_block}\s*```\s*", "", analysis_text
                    )

        if answer.key_findings:
            sections.append(
                "### Key Findings\n" + "\n".join(f"- {item}" for item in answer.key_findings)
            )
        if analysis_text.strip():
            sections.append(analysis_text.strip())
        if answer.limitations:
            sections.append(f"### Limitations\n{answer.limitations.strip()}")
        if answer.conclusion:
            sections.append(f"### Conclusion\n{answer.conclusion.strip()}")
        return "\n\n".join(section for section in sections if section).strip()

    @staticmethod
    def _build_table_payload(table: Any, *, index: int) -> dict[str, Any]:
        return {
            "id": f"table-{index}",
            "title": table.title,
            "headers": table.headers,
            "rows": table.rows,
        }

    @staticmethod
    def _build_chart_payload(chart: Any, *, index: int) -> dict[str, Any]:
        payload = StreamChartPayload(
            id=f"chart-{index}",
            title=chart.title,
            chart_type=chart.chart_type,
            series=[point.model_dump(mode="json") for point in chart.series],
            equation=getattr(chart, "equation", None),
            x_label=getattr(chart, "x_label", None),
            y_label=getattr(chart, "y_label", None),
        )
        return payload.model_dump(mode="json")

    @staticmethod
    def _build_diagram_payload(diagram: Any, *, index: int) -> dict[str, Any]:
        payload = StreamDiagramPayload(
            id=f"diagram-{index}",
            title=diagram.title,
            diagram_type=diagram.diagram_type,
            source=diagram.source,
            syntax=diagram.syntax,
            description=diagram.description,
            graph=(
                diagram.graph.model_dump(mode="json")
                if getattr(diagram, "graph", None) is not None
                else None
            ),
        )
        return payload.model_dump(mode="json")

    def _emit_progressive_rich_events(
        self,
        *,
        full_text: str,
        emitted_payloads: dict[str, dict[str, str]],
    ) -> Iterator[StreamEvent]:
        structured = self._try_parse_structured_answer(full_text)

        table_payloads = (
            [self._build_table_payload(structured.comparison_table, index=1)]
            if structured is not None and structured.comparison_table is not None
            else self._extract_markdown_tables(full_text)
        )
        for table_payload in table_payloads:
            if not self._should_emit_payload(emitted_payloads, "table", table_payload):
                continue
            yield StreamEvent(event=STREAM_EVENT_TABLE, data=table_payload)

        chart_payloads = (
            [self._build_chart_payload(structured.chart, index=1)]
            if structured is not None and structured.chart is not None
            else self._extract_chart_payloads(full_text)
        )
        for chart_payload in chart_payloads:
            if not self._should_emit_payload(emitted_payloads, "chart", chart_payload):
                continue
            yield StreamEvent(event=STREAM_EVENT_CHART, data=chart_payload)

        diagram_payloads = (
            [self._build_diagram_payload(structured.diagram, index=1)]
            if structured is not None and structured.diagram is not None
            else self._extract_diagram_payloads(full_text)
        )
        for diagram_payload in diagram_payloads:
            if not self._should_emit_payload(emitted_payloads, "diagram", diagram_payload):
                continue
            yield StreamEvent(event=STREAM_EVENT_DIAGRAM, data=diagram_payload)

    @staticmethod
    def _extract_markdown_tables(text: str) -> list[dict[str, Any]]:
        tables: list[dict[str, Any]] = []
        lines = text.splitlines()
        i = 0
        while i < len(lines) - 1:
            current = lines[i].strip()
            separator = lines[i + 1].strip()
            if "|" not in current or "|" not in separator:
                i += 1
                continue
            normalized_separator = (
                separator.replace("|", "").replace(":", "").replace("-", "").strip()
            )
            if normalized_separator:
                i += 1
                continue

            headers = [cell.strip() for cell in current.strip("|").split("|")]
            rows: list[list[str]] = []
            i += 2
            while i < len(lines):
                row_line = lines[i].strip()
                if not row_line or "|" not in row_line:
                    break
                rows.append([cell.strip() for cell in row_line.strip("|").split("|")])
                i += 1

            if headers and rows:
                tables.append(
                    {
                        "id": f"table-{len(tables) + 1}",
                        "title": "Comparison Table",
                        "headers": headers,
                        "rows": rows,
                    }
                )
            continue
        return tables

    @staticmethod
    def _extract_chart_payloads(text: str) -> list[dict[str, Any]]:
        payloads: list[dict[str, Any]] = []
        marker = "chart data"
        lowered = text.lower()
        if marker not in lowered:
            return payloads

        section = text[lowered.index(marker) :]
        lines = [line.strip("- *") for line in section.splitlines()[1:] if line.strip()]
        series: list[dict[str, float | str]] = []
        for line in lines:
            if ":" not in line:
                if series:
                    break
                continue
            label, raw_value = line.split(":", 1)
            value_str = raw_value.strip().rstrip("%")
            try:
                value = float(value_str)
            except ValueError:
                continue
            series.append({"label": label.strip(), "value": value})

        if series:
            payloads.append(
                {
                    "id": "chart-1",
                    "title": "Chart Data",
                    "chart_type": "bar",
                    "series": series,
                }
            )
        return payloads

    @staticmethod
    def _extract_diagram_payloads(text: str) -> list[dict[str, Any]]:
        payloads: list[dict[str, Any]] = []
        for index, match in enumerate(
            re.finditer(r"```mermaid\s+([\s\S]*?)```", text, flags=re.IGNORECASE),
            start=1,
        ):
            syntax = match.group(1).strip()
            if not syntax:
                continue
            syntax = sanitize_mermaid_syntax(syntax)
            if not is_valid_mermaid_syntax(syntax):
                continue
            payloads.append(
                {
                    "id": f"diagram-{index}",
                    "title": "Generated Diagram",
                    "diagram_type": StreamingHelpersMixin._detect_mermaid_diagram_type(syntax),
                    "source": "mermaid",
                    "syntax": syntax,
                    "description": "",
                    "incomplete": False,
                }
            )
        if payloads:
            return payloads

        incomplete_match = re.search(r"```mermaid\s+([\s\S]*)$", text, flags=re.IGNORECASE)
        if not incomplete_match:
            return payloads

        syntax = incomplete_match.group(1).strip()
        if not syntax or "```" in syntax:
            return payloads
        syntax = sanitize_mermaid_syntax(syntax)

        payloads.append(
            {
                "id": "diagram-1",
                "title": "Generated Diagram",
                "diagram_type": StreamingHelpersMixin._detect_mermaid_diagram_type(syntax),
                "source": "mermaid",
                "syntax": syntax,
                "description": "",
                "incomplete": True,
            }
        )
        return payloads

    @staticmethod
    def _detect_mermaid_diagram_type(syntax: str) -> str:
        normalized = syntax.lstrip().lower()
        if normalized.startswith("sequencediagram"):
            return "mermaid_sequence"
        if normalized.startswith("statediagram"):
            return "mermaid_state"
        if normalized.startswith("classdiagram"):
            return "mermaid_class"
        if normalized.startswith("erdiagram"):
            return "mermaid_er"
        if normalized.startswith("journey"):
            return "mermaid_journey"
        if normalized.startswith("timeline"):
            return "mermaid_timeline"
        if normalized.startswith("gantt"):
            return "mermaid_gantt"
        if normalized.startswith("mindmap"):
            return "mermaid_mindmap"
        if normalized.startswith("pie"):
            return "mermaid_pie"
        if normalized.startswith("gitgraph"):
            return "mermaid_gitgraph"
        if normalized.startswith("quadrantchart"):
            return "mermaid_quadrant"
        if normalized.startswith("requirementdiagram"):
            return "mermaid_requirement"
        if normalized.startswith("block-beta"):
            return "mermaid_block"
        if normalized.startswith("xychart-beta"):
            return "mermaid_xychart"
        if normalized.startswith("architecture-beta"):
            return "mermaid_architecture"
        if normalized.startswith("sankey"):
            return "mermaid_sankey"
        if normalized.startswith("packet"):
            return "mermaid_packet"
        if normalized.startswith("kanban"):
            return "mermaid_kanban"
        if normalized.startswith(
            ("c4context", "c4container", "c4component", "c4dynamic", "c4deployment")
        ):
            return "mermaid_c4"
        return "mermaid_flowchart"

    @staticmethod
    def _payload_signature(payload: dict[str, Any]) -> str:
        serialized = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(serialized.encode("utf-8")).hexdigest()
