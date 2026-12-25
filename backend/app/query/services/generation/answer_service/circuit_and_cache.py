"""AnswerService circuit breaker, caching, and retry helpers (15 methods)."""

from __future__ import annotations

from app.query.services.generation.answer_service._base import AnswerServiceMixinBase
from app.query.services.generation.answer_service.constants import (
    _ARCHITECTURE_QUERY_RE,
    _CARD_LAYOUT_QUERY_RE,
    _CHART_QUERY_RE,
    _GRAPH_CANVAS_QUERY_RE,
    _OPEN_CHAT_CODE_QUERY_RE,
    APP_ASSISTANT_NAME,
    APP_BRAND_NAME,
    APP_ENGINE_NAME,
    LOCAL_LLM_PROVIDERS,
    MAX_LOCAL_SNIPPET_COUNT,
    MAX_STREAM_HISTORY_MESSAGES,
    UTC,
    UUID,
    AnswerCitation,
    Any,
    PromptTemplates,
    ProviderSelectionCandidate,
    QueryType,
    RetrievedChunk,
    SnippetService,
    datetime,
    get_redis_client,
    ipaddress,
    logger,
    time,
    timedelta,
    urlparse,
)


class CircuitAndCacheMixin(AnswerServiceMixinBase):
    @classmethod
    def _should_emit_payload(
        cls,
        emitted_payloads: dict[str, dict[str, str]] | None,
        payload_type: str,
        payload: dict[str, Any],
    ) -> bool:
        if emitted_payloads is None:
            return True

        payload_id = str(payload["id"])
        signature = cls._payload_signature(payload)
        previous_signature = emitted_payloads[payload_type].get(payload_id)
        if previous_signature == signature:
            return False
        emitted_payloads[payload_type][payload_id] = signature
        return True

    def _build_local_fallback_answer(self, ranked: list[RetrievedChunk]) -> str:
        top = ranked[:MAX_LOCAL_SNIPPET_COUNT]
        answer_snippets = [SnippetService.clean(item.content, 200) for item in top]
        return " ".join(snippet for snippet in answer_snippets if snippet)

    @staticmethod
    def _rank_chunks(chunks: list[RetrievedChunk]) -> list[RetrievedChunk]:
        return sorted(chunks, key=lambda item: item.similarity_score, reverse=True)

    @staticmethod
    def _build_citations(ranked: list[RetrievedChunk]) -> list[AnswerCitation]:
        citations: list[AnswerCitation] = []
        for item in ranked:
            citations.append(
                AnswerCitation(
                    document_id=str(item.document_id),
                    chunk_id=str(item.chunk_id),
                    filename=item.filename,
                    snippet=SnippetService.clean(item.content, 240),
                    similarity_score=round(item.similarity_score, 6),
                    source_type=item.source_type,
                    section_header=item.section_header,
                    page_number=item.page_number,
                    source_row_numbers=list(item.source_row_numbers or []),
                    matched_row_count=item.matched_row_count,
                )
            )
        return citations

    def _llm_generation_enabled(
        self,
        *,
        provider_candidates: list[ProviderSelectionCandidate] | None = None,
    ) -> bool:
        if self.settings is None:
            return False
        if provider_candidates is not None:
            return len(provider_candidates) > 0
        if self.settings.ai_integration_scope != "embeddings_and_generation":
            return False
        if self.settings.llm_provider == "disabled":
            return False
        if self.settings.llm_provider in LOCAL_LLM_PROVIDERS:
            return True
        return bool(self.settings.llm_api_key)

    def _calculate_confidence(self, chunks: list[RetrievedChunk]) -> float:
        if not chunks:
            return 0.0

        scores = [c.similarity_score for c in chunks]
        top_score = scores[0]
        top3 = scores[:3]
        avg_top3 = sum(top3) / len(top3)
        unique_docs = len({c.document_id for c in chunks})
        source_bonus = min(unique_docs / 3.0, 1.0)

        if len(scores) >= 2:
            mean = sum(scores) / len(scores)
            variance = sum((s - mean) ** 2 for s in scores) / len(scores)
            agreement = max(0.0, 1.0 - (variance * 10))
        else:
            agreement = 1.0

        spread = scores[0] - scores[-1] if len(scores) > 1 else 0.0
        spread_factor = max(0.0, 1.0 - spread)

        raw = (
            0.40 * top_score
            + 0.25 * avg_top3
            + 0.15 * source_bonus
            + 0.10 * agreement
            + 0.10 * spread_factor
        )
        return round(max(0.0, min(raw, 1.0)), 6)

    @staticmethod
    def _is_local_provider_candidate(candidate: ProviderSelectionCandidate) -> bool:
        if bool(candidate.metadata.get("is_local")):
            return True
        if candidate.provider_type in {"ollama", "lmstudio", "vllm"}:
            return True
        base_url = candidate.base_url
        if not base_url:
            return False
        hostname = (urlparse(base_url).hostname or "").strip().lower()
        if hostname in {"localhost", "127.0.0.1", "host.docker.internal"}:
            return True
        try:
            ip = ipaddress.ip_address(hostname)
        except ValueError:
            return False
        return ip.is_loopback or ip.is_private

    def _allow_llm_usage(
        self,
        *,
        tenant_id: UUID,
        estimated_input_tokens: int,
        provider_candidates: list[ProviderSelectionCandidate] | None = None,
    ) -> bool:
        settings = self.settings
        if settings is None:
            return False
        if settings.env == "test" and provider_candidates:
            return True
        if provider_candidates and any(
            self._is_local_provider_candidate(candidate) for candidate in provider_candidates
        ):
            return True
        if estimated_input_tokens > settings.llm_max_tokens_per_request:
            return False

        month_key = datetime.now(tz=UTC).strftime("%Y%m")
        rpm_key = f"llm_usage:{tenant_id}:rpm:{int(time.time() // 60)}"
        budget_key = f"llm_usage:{tenant_id}:budget:{month_key}"

        estimated_cost = (
            estimated_input_tokens / 1_000_000.0
        ) * settings.llm_cost_per_1m_input_tokens_usd + (
            settings.llm_max_tokens_per_request / 1_000_000.0
        ) * settings.llm_cost_per_1m_output_tokens_usd
        estimated_cost_micros = int(estimated_cost * 1_000_000)

        try:
            client = get_redis_client()
            with client.pipeline() as pipe:
                pipe.incr(rpm_key)
                pipe.expire(rpm_key, 120, nx=True)
                pipe.get(budget_key)
                raw = pipe.execute()  # type: ignore[no-untyped-call]

            rpm_count = int(raw[0])
            current_budget = float(raw[2]) if raw[2] is not None else 0.0

            if rpm_count > settings.llm_max_requests_per_minute:
                return False
            if (
                current_budget + (estimated_cost_micros / 1_000_000.0)
                > settings.llm_monthly_budget_usd
            ):
                return False

            client.incrbyfloat(budget_key, estimated_cost_micros / 1_000_000.0)
            client.expire(budget_key, 35 * 24 * 3600, nx=True)
            return True
        except Exception:  # noqa: BLE001
            logger.warning("LLM usage guard Redis unavailable; using in-memory fallback.")
            with self._limit_lock:
                now = time.time()
                rpm_current = self._limit_state.requests.get(rpm_key)
                if rpm_current is None or rpm_current[1] <= now:
                    rpm_count = 1
                    self._limit_state.requests[rpm_key] = (rpm_count, now + 120)
                else:
                    rpm_count = rpm_current[0] + 1
                    self._limit_state.requests[rpm_key] = (rpm_count, rpm_current[1])

                if rpm_count > settings.llm_max_requests_per_minute:
                    return False

                existing_micros = self._limit_state.cost_micros.get(budget_key, 0)
                if existing_micros + estimated_cost_micros > int(
                    settings.llm_monthly_budget_usd * 1_000_000
                ):
                    return False

                self._limit_state.cost_micros[budget_key] = existing_micros + estimated_cost_micros
                return True

    @classmethod
    def _llm_is_circuit_open(cls) -> bool:
        opened_until = cls._llm_circuit.opened_until
        if opened_until is None:
            return False
        if datetime.now(tz=UTC) < opened_until:
            return True
        cls._llm_circuit.failures = 0
        cls._llm_circuit.opened_until = None
        return False

    def _record_llm_failure(self) -> None:
        if self.settings is None:
            return
        self._llm_circuit.failures += 1
        if self._llm_circuit.failures >= self.settings.provider_circuit_breaker_threshold:
            self._llm_circuit.opened_until = datetime.now(tz=UTC) + timedelta(
                seconds=self.settings.provider_circuit_breaker_reset_seconds,
            )

    def _record_llm_success(self) -> None:
        self._llm_circuit.failures = 0
        self._llm_circuit.opened_until = None

    def _build_llm_messages(
        self,
        query: str,
        context: str,
        history: list[dict[str, str]] | None,
        query_type: QueryType = QueryType.FACTUAL,
        *,
        structured_output: bool = True,
        response_directive: str | None = None,
    ) -> list[dict[str, str]]:
        # Templates contain literal JSON examples with braces. `str.format`
        # treats those as fields and raises KeyError (for example on `"title"`)
        # before any provider request is made. Only replace the one supported
        # placeholder so JSON and user document text remain literal.
        sys_prompt = PromptTemplates.get_template(query_type).replace("{context}", context)
        sys_prompt += (
            "\nIMPORTANT: You must respond in the exact same language that the user's Question is written in."
            "\nIMPORTANT: Prefer clean markdown with headings, bullets, and tables when helpful."
            "\nIMPORTANT: Open and close every fenced block with exactly three backticks on their own lines, "
            "and close diagram fences before following Markdown prose."
            "\nIMPORTANT: For compact numeric trends or quantitative comparisons, use a ` ```chart ` block with valid JSON. When the user requests a designed chart, dashboard, or visual story, use the native ` ```visual ` scene format instead."
            "\nIMPORTANT: Do not use Mermaid for numeric charts or trends; use ` ```chart ` for compact charts and ` ```visual ` for designed visual scenes."
        )
        if structured_output:
            sys_prompt += self._build_structured_output_instruction(
                query=query,
                query_type=query_type,
            )
        else:
            sys_prompt += (
                "\nIMPORTANT: Respond as clean readable markdown only. Do not wrap the answer in JSON."
                "\nIMPORTANT: If a diagram helps, render it directly as a Mermaid code block."
                "\nIMPORTANT: Use markdown tables directly instead of JSON fields."
            )
        if response_directive:
            sys_prompt += f"\nIMPORTANT: {response_directive.strip()}"

        messages: list[dict[str, str]] = [{"role": "system", "content": sys_prompt}]

        if history:
            messages.extend(history[-MAX_STREAM_HISTORY_MESSAGES:])

        messages.append(
            {
                "role": "user",
                "content": (
                    f"Context Documents:\n{context}\n\nQuestion: {query}\n\nGrounded Answer:"
                ),
            }
        )
        return messages

    def _build_open_chat_messages(
        self,
        query: str,
        history: list[dict[str, str]] | None,
        *,
        structured_output: bool = False,
        response_directive: str | None = None,
    ) -> list[dict[str, str]]:
        sys_prompt = (
            f"You are {APP_ASSISTANT_NAME}, the {APP_BRAND_NAME} intelligence running on the {APP_ENGINE_NAME} engine inside AverQel."
            "\nIMPORTANT: This is open chat, not grounded query mode."
            "\nIMPORTANT: Answer naturally and helpfully, even when no documents are involved."
            "\nIMPORTANT: Do not claim document verification, citations, references, or evidence unless the user explicitly provides source text in the chat."
            "\nIMPORTANT: Prefer clean markdown with headings, bullets, and tables when helpful."
            "\nIMPORTANT: Respond in the same language as the user's message."
            "\nIMPORTANT: You are an autonomous agent with access to tools. When you need to search documents, crawl websites, or sync services, output a tool call block. The system will execute it and feed the results back to you."
            '\nIMPORTANT: To call a tool, output: ```tool_call\n{"name": "tool_name", "arguments": {}}\n```'
            "\nIMPORTANT: Available tools: search_ecosystem_docs, web_search, crawl_url, sync_connector, list_connectors, get_connector_status, gmail_search, gmail_read, gmail_send, gmail_manage, calendar_list_events, calendar_find_free_slots, calendar_create_event, notion_create_page, notion_append_content."
            "\nIMPORTANT: You have full access to the user's Gmail, Google Calendar, and Notion if connected. You can search communications, manage your schedule, and create/update documentation. Always ask for permission before destructive actions (delete) or outbound actions (send email, create meeting) if not explicitly instructed."
            "\nIMPORTANT: You are a proactive brain. You can perform multi-app workflows (e.g., 'Draft a reply to this email and save it to my Notion'). You can also see and analyze images or screenshots provided in the chat to troubleshoot issues or extract data."
            "\nIMPORTANT: You have the authority to trigger autonomous actions such as web crawling, ecosystem synchronization, and cross-app data transfers. Always acknowledge the action you have initiated."
            "\nIMPORTANT: Open and close every fenced block with exactly three backticks on their own lines, "
            "and close diagram fences before following Markdown prose."
            "\nIMPORTANT: Use Mermaid code blocks only for real diagrams such as architecture, workflow, sequence, ER, state, class, journey, timeline, or mindmap."
            "\nIMPORTANT: Do not use Mermaid for ordinary charts or numeric trends."
            "\nIMPORTANT: AverQel can render native charts, tables, diagrams, and code blocks directly in the chat."
            "\nIMPORTANT: Never say you cannot generate a chart, diagram, table, or code block just because it is not an image."
            "\nIMPORTANT: When the user asks for code, answer with a proper fenced code block using the correct language tag."
        )
        if structured_output:
            sys_prompt += self._build_structured_output_instruction(
                query=query,
                query_type=QueryType.FACTUAL,
            )
            sys_prompt += (
                f"\nIMPORTANT: In open chat, use the {APP_BRAND_NAME} structured artifact system when charts, tables, or diagrams are requested."
                "\nIMPORTANT: Do not refuse chart or diagram creation."
            )
        else:
            sys_prompt += (
                "\nIMPORTANT: Respond as clean readable markdown only. Do not wrap the answer in JSON."
                "\nIMPORTANT: DO NOT output internal 'Response Object' or structured JSON blocks as code blocks."
                '\nIMPORTANT: For quantitative analysis (trends, metrics, distributions), always use a high-fidelity ` ```chart ` block with exactly: `{"chart_type": "bar|line|pie|area", "title": "...", "series": [{"label": "...", "value": 10}]}`.'
                "\nIMPORTANT: DO NOT use Mermaid for charts (bar chart, pie chart, xychart); use the ` ```chart ` block instead."
                "\nIMPORTANT: For structural diagrams (workflows, architecture, mindmaps), use ` ```mermaid `."
                "\nIMPORTANT: Place all visuals (charts, diagrams, tables) INLINE, immediately after the text that describes them. DO NOT put them all at the bottom."
            )
        if response_directive:
            sys_prompt += f"\nIMPORTANT: {response_directive.strip()}"

        messages: list[dict[str, str]] = [{"role": "system", "content": sys_prompt}]
        if history:
            messages.extend(history[-MAX_STREAM_HISTORY_MESSAGES:])
        messages.append({"role": "user", "content": query})
        return messages

    @staticmethod
    def _open_chat_wants_structured_output(query: str) -> bool:
        normalized = query.strip()
        if not normalized:
            return False
        if _OPEN_CHAT_CODE_QUERY_RE.search(normalized):
            return False
        return bool(
            CircuitAndCacheMixin._build_structured_output_instruction(
                query=normalized,
                query_type=QueryType.FACTUAL,
            )
        )

    @staticmethod
    def _build_structured_output_instruction(*, query: str, query_type: QueryType) -> str:
        normalized = query.strip()
        if not normalized:
            return ""

        lowered = normalized.lower()
        wants_graph_canvas = bool(_GRAPH_CANVAS_QUERY_RE.search(normalized))
        wants_diagram = bool(_ARCHITECTURE_QUERY_RE.search(normalized)) or wants_graph_canvas
        wants_chart = bool(_CHART_QUERY_RE.search(normalized))
        wants_table = query_type == QueryType.COMPARISON or wants_chart
        wants_cards = query_type in {
            QueryType.SYNTHESIS,
            QueryType.SUMMARIZATION,
            QueryType.VERIFICATION,
        } or bool(_CARD_LAYOUT_QUERY_RE.search(normalized))
        wants_structured = (
            wants_cards or wants_graph_canvas or wants_diagram or wants_chart or wants_table
        )

        if not wants_structured:
            return ""

        preferred_diagram_type = "mermaid_flowchart"
        preferred_diagram_source = "mermaid"
        preferred_mermaid_starter = "flowchart TD"
        padded_lowered = f" {lowered} "
        if "sequence" in lowered or "handoff" in lowered or "interaction" in lowered:
            preferred_diagram_type = "mermaid_sequence"
            preferred_mermaid_starter = "sequenceDiagram"
        elif "state diagram" in lowered or "state machine" in lowered:
            preferred_diagram_type = "mermaid_state"
            preferred_mermaid_starter = "stateDiagram-v2"
        elif "class diagram" in lowered or "object model" in lowered:
            preferred_diagram_type = "mermaid_class"
            preferred_mermaid_starter = "classDiagram"
        elif "entity relationship" in lowered or "er diagram" in lowered:
            preferred_diagram_type = "mermaid_er"
            preferred_mermaid_starter = "erDiagram"
        elif "journey" in lowered:
            preferred_diagram_type = "mermaid_journey"
            preferred_mermaid_starter = "journey"
        elif "timeline" in lowered:
            preferred_diagram_type = "mermaid_timeline"
            preferred_mermaid_starter = "timeline"
        elif "gantt" in lowered:
            preferred_diagram_type = "mermaid_gantt"
            preferred_mermaid_starter = "gantt"
        elif "mind map" in lowered or "mindmap" in lowered or "hierarchy" in lowered:
            preferred_diagram_type = "mermaid_mindmap"
            preferred_mermaid_starter = "mindmap"
        elif (
            "pie chart" in lowered or lowered.startswith("pie ") or "distribution share" in lowered
        ):
            preferred_diagram_type = "mermaid_pie"
            preferred_mermaid_starter = "pie"
        elif "git graph" in lowered or "commit graph" in lowered or "branch history" in lowered:
            preferred_diagram_type = "mermaid_gitgraph"
            preferred_mermaid_starter = "gitGraph"
        elif "quadrant" in lowered:
            preferred_diagram_type = "mermaid_quadrant"
            preferred_mermaid_starter = "quadrantChart"
        elif "requirement diagram" in lowered or "requirements diagram" in lowered:
            preferred_diagram_type = "mermaid_requirement"
            preferred_mermaid_starter = "requirementDiagram"
        elif "xy chart" in lowered or "xychart" in lowered:
            preferred_diagram_type = "mermaid_xychart"
            preferred_mermaid_starter = "xychart-beta"
        elif "c4" in lowered or "container diagram" in lowered or "component diagram" in lowered:
            preferred_diagram_type = "mermaid_c4"
            preferred_mermaid_starter = "C4Context"
        elif "architecture-beta" in lowered or "architecture diagram" in lowered:
            preferred_diagram_type = "mermaid_architecture"
            preferred_mermaid_starter = "architecture-beta"
        elif "sankey" in lowered:
            preferred_diagram_type = "mermaid_sankey"
            preferred_mermaid_starter = "sankey-beta"
        elif "packet" in lowered:
            preferred_diagram_type = "mermaid_packet"
            preferred_mermaid_starter = "packet-beta"
        elif "kanban" in lowered:
            preferred_diagram_type = "mermaid_kanban"
            preferred_mermaid_starter = "kanban"
        elif " left-to-right " in padded_lowered or " lr " in padded_lowered:
            preferred_mermaid_starter = "flowchart LR"
        elif " right-to-left " in padded_lowered or " rl " in padded_lowered:
            preferred_mermaid_starter = "flowchart RL"
        elif " bottom-to-top " in padded_lowered or " bt " in padded_lowered:
            preferred_mermaid_starter = "flowchart BT"
        elif wants_graph_canvas:
            preferred_diagram_type = "graph_canvas"
            preferred_diagram_source = "graph_json"

        instructions = [
            "\nIMPORTANT: Respond as a single valid JSON object with these keys exactly:",
            "key_findings, detailed_analysis, limitations, conclusion, confidence_score, follow_up_suggestions, comparison_table, chart, diagram.",
            "\nIMPORTANT: Use null for comparison_table, chart, or diagram when they are not needed.",
            "\nIMPORTANT: detailed_analysis must read like a polished answer in markdown and should explain the result around any structured artifacts instead of duplicating them verbatim.",
            "\nCRITICAL: NEVER wrap the detailed_analysis string in triple-backticks (```). It is ALREADY rendered as markdown. Putting it in backticks forces it into a clumsy 'CODE' box which is a failure.",
        ]

        if wants_table:
            instructions.append(
                "\nIMPORTANT: comparison_table must be filled for meaningful side-by-side comparisons with title, headers, and rows. Use at least two headers and one data row when comparison data exists."
            )
        if wants_chart:
            chart_type_hint = "bar"
            # Priority: Specialized -> Generic
            if any(
                k in lowered
                for k in [
                    "scatter",
                    "correlation",
                    "relationship",
                    "distribution",
                    "bubble",
                ]
            ):
                chart_type_hint = "scatter"
            elif any(k in lowered for k in ["area", "volume", "stacked", "cumulative"]):
                chart_type_hint = "area"
            elif any(
                k in lowered
                for k in [
                    "pie",
                    "share",
                    "percentage",
                    "distribution",
                    "proportion",
                    "breakdown",
                    "composition",
                    "segments",
                    "market",
                ]
            ):
                chart_type_hint = "pie"
            elif any(
                k in lowered
                for k in [
                    "time",
                    "over years",
                    "trend",
                    "history",
                    "monthly",
                    "annually",
                    "growth",
                ]
            ):
                chart_type_hint = "line"

            instructions.append(
                f"\nIMPORTANT: chart must be filled for trends or numeric comparisons. Prefer `chart_type`: `{chart_type_hint}` for this query."
                '\nIMPORTANT: Use EXACT chart JSON schema: `{"chart_type": "...", "title": "...", "series": [{"label": "NAME", "value": 123.45}]}`.'
                "\nIMPORTANT: Support for `chart_type` includes: `line`, `bar`, `area`, `scatter`, `pie`."
                "\nIMPORTANT: For distribution, share, or market data, ALWAYS use `chart_type`: `pie`. NEVER use Mermaid `pie` diagram."
                "\nIMPORTANT: Use `scatter` for correlation analysis between two variables. Use the `z` field to represent a third numeric dimension (bubble size). DO NOT connect scatter points with lines."
                "\nIMPORTANT: Use `area` for CUMULATIVE growth, VOLUME increases, or aggregate metrics. Avoid using `line` for volume as it lacks depth; `area` is more premium for these cases."
                "\nIMPORTANT: The `label` field MUST be a readable name (e.g. 'Apple', 'Jan 2024', 'Stage 1'). NEVER use the raw number as the label."
                "\nIMPORTANT: Always provide at least 2 data points for a meaningful chart."
            )
        if wants_diagram:
            instructions.append(
                "\nIMPORTANT: diagram must be filled for architecture, workflow, sequence, or process questions. "
                "DO NOT write Mermaid code blocks inside `detailed_analysis` unless an inline placement is strictly better for the explanation."
                f"\nIMPORTANT: Prefer `{preferred_diagram_type}` for this question."
            )
            if preferred_diagram_source == "graph_json":
                instructions.append(
                    "\nIMPORTANT: For this question, prefer source=`graph_json` and diagram_type=`graph_canvas`. "
                    "Return diagram.graph with typed nodes and edges. Keep syntax as an empty string when using graph_json."
                )
            else:
                instructions.append(
                    "\nIMPORTANT: When source=`mermaid`, use Mermaid syntax only and keep diagram.graph as null."
                    "\nIMPORTANT: DO NOT use Mermaid 'bar chart', 'pie', 'xychart-beta', or 'gantt' for numeric data; use the native `chart` property instead."
                    "\nIMPORTANT: The first Mermaid line must be a real Mermaid starter, such as "
                    "`flowchart TD`, `flowchart LR`, `flowchart RL`, `flowchart BT`, `graph TD`, `graph LR`, "
                    "`sequenceDiagram`, `stateDiagram-v2`, `classDiagram`, `erDiagram`, `journey`, "
                    "`timeline`, `mindmap`, `gitGraph`, `quadrantChart`, `gantt`, `pie`, "
                    "`requirementDiagram`, `C4Context`, `architecture-beta`, `zenuml`, "
                    "`sankey-beta`, `packet-beta`, `kanban`, `block-beta`, or `xychart-beta`."
                    "\nIMPORTANT: Never invent wrappers like `diagram TD`, `diagram LR`, or prose before the Mermaid syntax."
                    f"\nIMPORTANT: For this question, prefer starting the Mermaid block with `{preferred_mermaid_starter}`."
                    "\nIMPORTANT: Keep Mermaid syntax valid for the requested diagram family."
                    '\nIMPORTANT: ALWAYS wrap node labels in double quotes: `A["Label"]` or `B["Data Flow"]`.'
                    "\nIMPORTANT: NEVER use curly braces `{}` for node labels in flowcharts; use `[]`, `(())`, or `> <`."
                    "\nIMPORTANT: Avoid punctuation like commas, dots, or parentheses in node IDs; keep IDs simple (e.g. `A`, `Node1`)."
                    "\nIMPORTANT: For `erDiagram`, use canonical Mermaid ER relationships like "
                    "`Document ||--o{ Chunk : contains` and put entity fields on indented lines below each entity."
                    "\nIMPORTANT: For `erDiagram`, never use pseudo-table pipes like `| USERS |`."
                    "\nIMPORTANT: For `classDiagram`, use Mermaid class syntax like `class Document { +string id }`."
                    "\nIMPORTANT: For `classDiagram`, prefer `direction TB` near the top unless a different direction is clearly better."
                    "\nIMPORTANT: For `classDiagram`, use valid multiplicities only: `1`, `0..1`, `*`, `0..*`, or `1..*`."
                    "\nIMPORTANT: For `classDiagram`, do not use words like `many` for multiplicity."
                    "\nIMPORTANT: For `classDiagram`, do not model associations as fields like `list<Document>` or `List<Chunk>`."
                    "\nIMPORTANT: For `classDiagram`, keep only primitive/scalar fields inside classes and express associations with relation lines."
                    "\nIMPORTANT: For `classDiagram`, keep relation labels very short and omit them if the diagram becomes crowded."
                    "\nIMPORTANT: For `classDiagram`, prefer at most 3 fields per class and keep field labels short."
                    "\nIMPORTANT: For `stateDiagram-v2`, use valid state transitions like `[*] --> Uploaded`."
                    "\nIMPORTANT: For `mindmap`, keep each node label short and plain. Avoid citations, commas, colons, parentheses, and long sentences inside nodes."
                    "\nIMPORTANT: For `journey`, keep section names and task labels short and plain."
                    "\nIMPORTANT: For `timeline`, keep event labels short and avoid citation-style punctuation."
                    "\nIMPORTANT: For `gantt`, include valid Mermaid gantt structure such as `dateFormat YYYY-MM-DD`, `section Ingestion`, and `Task :done, id1, 2025-01-01, 1d`."
                    "\nIMPORTANT: For `pie`, keep slice labels short and numeric values explicit."
                    "\nIMPORTANT: For `quadrantChart`, define `title`, axis labels, and concise quadrant points."
                    "\nIMPORTANT: For `xychart-beta`, include compact x-axis and one or more numeric series."
                    "\nIMPORTANT: For Mermaid C4 diagrams, keep aliases short and avoid HTML styling."
                )
        if wants_cards:
            instructions.append(
                "\nIMPORTANT: key_findings, limitations, and conclusion should be substantive when the question asks for synthesis, verification, executive takeaways, or risk framing."
            )
            instructions.append(
                "\nIMPORTANT: For sourced test evaluations or score summaries, use a card fence with layout evaluation, score {value, max, tone}, and supporting metrics [{label, value, detail?}]. For referral or promotion terms, use layout referral with primary_metric {label, value, detail?}, details [{label, value, href?}], an optional code, and a concise caveat in content. Use only values, caveats, and source URLs supported by context; do not invent them. Keep ordinary prose outside the card when useful."
            )
        return "".join(instructions)
