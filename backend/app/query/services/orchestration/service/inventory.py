"""QueryService inventory mixin (32 methods)."""

from __future__ import annotations

from app.query.services.orchestration.service.constants import (
    _BATCH_QUESTION_SPLIT_RE,
    _COLLECTION_ANALYSIS_QUERY_RE,
    _COLLECTION_FILTER_RE,
    _COLLECTION_QUERY_RE,
    _COMPARISON_QUERY_RE,
    _CONTENT_FILTER_QUERY_RE,
    _DOC_STATUS_RE,
    _DOCUMENT_CONTENT_INTENT_RE,
    _DOCUMENT_CONTENT_OVERRIDE_RE,
    _DOCUMENT_COUNT_QUERY_RE,
    _DOCUMENT_LIST_QUERY_RE,
    _DOCUMENT_METADATA_QUERY_RE,
    _DOCUMENT_OPERATIONAL_METADATA_RE,
    _DOCUMENT_OUTLINE_QUERY_RE,
    _EMBEDDING_MODEL_FILTER_RE,
    _FAILURE_DIAG_QUERY_RE,
    _NAMED_FILTER_RE,
    _OCR_VISION_QUERY_RE,
    _QUALITY_QUERY_RE,
    _QUOTED_TERM_RE,
    _SECTION_HEADING_LINE_RE,
    _TITLE_CANDIDATE_RE,
    UTC,
    Any,
    AuthContext,
    RetrievedChunk,
    SnippetService,
    datetime,
    generate_uuid7_with_fallback,
    re,
    timedelta,
    uuid,
)
from app.query.services.orchestration.service.formatting import QueryFormattingMixin
from app.query.services.orchestration.service.types import (
    DocumentWorkspaceRecord,
)


class QueryInventoryMixin(QueryFormattingMixin):
    def _maybe_build_document_inventory_answer(
        self,
        *,
        auth: AuthContext,
        query_text: str,
        document_ids: list[uuid.UUID] | None,
        created_at_from: datetime | None,
        created_at_to: datetime | None,
    ) -> str | None:
        normalized = query_text.strip().lower()
        if not self._should_route_to_document_inventory(
            query_text=normalized,
            document_ids=document_ids,
        ):
            return None

        batch_answer = self._maybe_build_batched_inventory_answer(
            auth=auth,
            query_text=query_text,
            document_ids=document_ids,
            created_at_from=created_at_from,
            created_at_to=created_at_to,
        )
        if batch_answer is not None:
            return batch_answer

        accessible_ids = self.documents.get_accessible_document_ids_global(
            user_id=auth.user_id,
            include_quarantined=True,
        )
        if document_ids is not None:
            scoped_ids = [doc_id for doc_id in document_ids if doc_id in accessible_ids]
        else:
            scoped_ids = list(accessible_ids)

        documents = self.documents.list_by_ids_global(document_ids=scoped_ids)
        if created_at_from is not None:
            documents = [doc for doc in documents if doc.created_at >= created_at_from]
        if created_at_to is not None:
            documents = [doc for doc in documents if doc.created_at <= created_at_to]

        workspace_records = self._build_workspace_records(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            documents=documents,
        )
        workspace_records = self._apply_metadata_question_filters(
            records=workspace_records,
            query_text=normalized,
        )

        if not workspace_records:
            return self._format_empty_inventory_result(
                query_text=normalized,
                all_records=self._build_workspace_records(
                    tenant_id=auth.tenant_id,
                    user_id=auth.user_id,
                    documents=documents,
                ),
            )

        content_filtered_answer = self._maybe_answer_metadata_content_query(
            auth=auth,
            query_text=normalized,
            records=workspace_records,
        )
        if content_filtered_answer is not None:
            return content_filtered_answer

        if _COMPARISON_QUERY_RE.search(normalized):
            comparison_answer = self._maybe_build_document_comparison_answer(
                query_text=normalized,
                records=workspace_records,
                tenant_id=auth.tenant_id,
            )
            if comparison_answer is not None:
                return comparison_answer

        if _COLLECTION_ANALYSIS_QUERY_RE.search(normalized):
            collection_analysis_answer = self._maybe_build_collection_analysis_answer(
                query_text=normalized,
                records=workspace_records,
            )
            if collection_analysis_answer is not None:
                return collection_analysis_answer

        embedding_model_filter = self._extract_embedding_model_filter(normalized)
        if embedding_model_filter and (
            normalized.startswith("which ")
            or normalized.startswith("show ")
            or normalized.startswith("list ")
        ):
            if "indexed" in normalized or "failed" in normalized or "queued" in normalized:
                return self._format_status_answer(records=workspace_records)
            return self._format_inventory_list_answer(records=workspace_records)

        if "embedding model" in normalized or "embedder" in normalized:
            return self._format_embedding_model_answer(records=workspace_records)

        if "total storage" in normalized or "storage used" in normalized:
            total_size = sum(record.document.size_bytes for record in workspace_records)
            return self._format_storage_answer(records=workspace_records, total_size=total_size)

        if "size" in normalized or "sizes" in normalized:
            return self._format_storage_answer(
                records=workspace_records,
                total_size=sum(record.document.size_bytes for record in workspace_records),
                include_per_document=True,
            )

        if "latest" in normalized or "last uploaded" in normalized or "most recent" in normalized:
            latest = max(workspace_records, key=lambda item: item.document.created_at).document
            return (
                f"The latest uploaded document is {latest.filename}.\n"
                f"Status: {latest.status}\n"
                f"Uploaded: {latest.created_at.astimezone(UTC).strftime('%Y-%m-%d %H:%M UTC')}\n"
                f"Size: {self._format_bytes(latest.size_bytes)}"
            )

        if _FAILURE_DIAG_QUERY_RE.search(normalized):
            return self._format_failure_diagnosis_answer(records=workspace_records)

        if _OCR_VISION_QUERY_RE.search(normalized):
            return self._format_ocr_vision_answer(records=workspace_records, query_text=normalized)

        if _QUALITY_QUERY_RE.search(normalized):
            return self._format_quality_answer(records=workspace_records)

        if _COLLECTION_QUERY_RE.search(normalized):
            return self._format_collection_answer(records=workspace_records, query_text=normalized)

        if "indexed" in normalized or "failed" in normalized or "queued" in normalized:
            return self._format_status_answer(records=workspace_records)

        indexed_count = sum(
            1 for record in workspace_records if record.document.status == "indexed"
        )
        return self._format_inventory_list_answer(
            records=workspace_records,
            indexed_count=indexed_count,
        )

    def _maybe_build_document_outline_grounding(
        self,
        *,
        auth: AuthContext,
        query_text: str,
        document_ids: list[uuid.UUID] | None,
        created_at_from: datetime | None,
        created_at_to: datetime | None,
    ) -> str | None:
        normalized = query_text.strip().lower()
        if not self._is_document_outline_query(normalized):
            return None

        accessible_ids = self.documents.get_accessible_document_ids_global(
            user_id=auth.user_id,
            include_quarantined=True,
        )
        if document_ids is not None:
            scoped_ids = [doc_id for doc_id in document_ids if doc_id in accessible_ids]
        else:
            scoped_ids = list(accessible_ids)

        documents = self.documents.list_by_ids_global(document_ids=scoped_ids)
        if created_at_from is not None:
            documents = [doc for doc in documents if doc.created_at >= created_at_from]
        if created_at_to is not None:
            documents = [doc for doc in documents if doc.created_at <= created_at_to]
        if not documents:
            return None

        lines = [
            "Document content outline snapshot. Treat this as extracted structure from the uploaded files.",
            "- Answer naturally from this outline snapshot only.",
            "- If the user asks for headings or subheadings, return the extracted titles and section hierarchy.",
            "",
        ]
        found_any = False
        for document in sorted(documents, key=lambda item: item.created_at, reverse=True):
            chunks = self.chunks.get_by_document_id(
                tenant_id=auth.tenant_id,
                document_id=document.id,
                limit=80,
                offset=0,
            )
            title, headings = self._extract_document_outline_from_chunks(
                [chunk.content for chunk in chunks]
            )
            if title is None and not headings:
                continue
            found_any = True
            lines.append(f"Document: {document.filename}")
            if title:
                lines.append(f"Title: {title}")
            if headings:
                lines.append("Headings:")
                for heading in headings[:20]:
                    lines.append(f"- {heading}")
            lines.append("")

        if not found_any:
            return None
        return "\n".join(lines).strip()

    def _maybe_build_batched_inventory_answer(
        self,
        *,
        auth: AuthContext,
        query_text: str,
        document_ids: list[uuid.UUID] | None,
        created_at_from: datetime | None,
        created_at_to: datetime | None,
    ) -> str | None:
        raw_lines = [
            line.strip() for line in _BATCH_QUESTION_SPLIT_RE.split(query_text) if line.strip()
        ]
        if len(raw_lines) < 2:
            return None

        inventory_lines = [
            line
            for line in raw_lines
            if self._should_route_to_document_inventory(
                query_text=line.lower(),
                document_ids=document_ids,
            )
        ]
        if len(inventory_lines) < 2:
            return None

        responses: list[str] = []
        for line in inventory_lines:
            answer = self._build_single_inventory_answer(
                auth=auth,
                query_text=line,
                document_ids=document_ids,
                created_at_from=created_at_from,
                created_at_to=created_at_to,
            )
            if answer is None:
                continue
            responses.append(f"Q: {line}\n{answer}")

        if not responses:
            return None
        return "\n\n".join(responses)

    def _build_single_inventory_answer(
        self,
        *,
        auth: AuthContext,
        query_text: str,
        document_ids: list[uuid.UUID] | None,
        created_at_from: datetime | None,
        created_at_to: datetime | None,
    ) -> str | None:
        normalized = query_text.strip().lower()
        if not self._should_route_to_document_inventory(
            query_text=normalized,
            document_ids=document_ids,
        ):
            return None

        accessible_ids = self.documents.get_accessible_document_ids_global(
            user_id=auth.user_id,
            include_quarantined=True,
        )
        if document_ids is not None:
            scoped_ids = [doc_id for doc_id in document_ids if doc_id in accessible_ids]
        else:
            scoped_ids = list(accessible_ids)

        documents = self.documents.list_by_ids_global(document_ids=scoped_ids)
        if created_at_from is not None:
            documents = [doc for doc in documents if doc.created_at >= created_at_from]
        if created_at_to is not None:
            documents = [doc for doc in documents if doc.created_at <= created_at_to]

        workspace_records = self._build_workspace_records(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            documents=documents,
        )
        workspace_records = self._apply_metadata_question_filters(
            records=workspace_records,
            query_text=normalized,
        )

        if not workspace_records:
            return self._format_empty_inventory_result(
                query_text=normalized,
                all_records=self._build_workspace_records(
                    tenant_id=auth.tenant_id,
                    user_id=auth.user_id,
                    documents=documents,
                ),
            )

        content_filtered_answer = self._maybe_answer_metadata_content_query(
            auth=auth,
            query_text=normalized,
            records=workspace_records,
        )
        if content_filtered_answer is not None:
            return content_filtered_answer

        if _COMPARISON_QUERY_RE.search(normalized):
            comparison_answer = self._maybe_build_document_comparison_answer(
                query_text=normalized,
                records=workspace_records,
                tenant_id=auth.tenant_id,
            )
            if comparison_answer is not None:
                return comparison_answer

        if _COLLECTION_ANALYSIS_QUERY_RE.search(normalized):
            collection_analysis_answer = self._maybe_build_collection_analysis_answer(
                query_text=normalized,
                records=workspace_records,
            )
            if collection_analysis_answer is not None:
                return collection_analysis_answer

        embedding_model_filter = self._extract_embedding_model_filter(normalized)
        if embedding_model_filter and (
            normalized.startswith("which ")
            or normalized.startswith("show ")
            or normalized.startswith("list ")
        ):
            if "indexed" in normalized or "failed" in normalized or "queued" in normalized:
                return self._format_status_answer(records=workspace_records)
            return self._format_inventory_list_answer(records=workspace_records)

        if "embedding model" in normalized or "embedder" in normalized:
            return self._format_embedding_model_answer(records=workspace_records)

        if "total storage" in normalized or "storage used" in normalized:
            total_size = sum(record.document.size_bytes for record in workspace_records)
            return self._format_storage_answer(records=workspace_records, total_size=total_size)

        if "size" in normalized or "sizes" in normalized:
            return self._format_storage_answer(
                records=workspace_records,
                total_size=sum(record.document.size_bytes for record in workspace_records),
                include_per_document=True,
            )

        if "latest" in normalized or "last uploaded" in normalized or "most recent" in normalized:
            latest = max(workspace_records, key=lambda item: item.document.created_at).document
            return (
                f"The latest uploaded document is {latest.filename}.\n"
                f"Status: {latest.status}\n"
                f"Uploaded: {latest.created_at.astimezone(UTC).strftime('%Y-%m-%d %H:%M UTC')}\n"
                f"Size: {self._format_bytes(latest.size_bytes)}"
            )

        if _FAILURE_DIAG_QUERY_RE.search(normalized):
            return self._format_failure_diagnosis_answer(records=workspace_records)

        if _OCR_VISION_QUERY_RE.search(normalized):
            return self._format_ocr_vision_answer(records=workspace_records, query_text=normalized)

        if _QUALITY_QUERY_RE.search(normalized):
            return self._format_quality_answer(records=workspace_records)

        if _COLLECTION_QUERY_RE.search(normalized):
            return self._format_collection_answer(records=workspace_records, query_text=normalized)

        if "indexed" in normalized or "failed" in normalized or "queued" in normalized:
            return self._format_status_answer(records=workspace_records)

        indexed_count = sum(
            1 for record in workspace_records if record.document.status == "indexed"
        )
        return self._format_inventory_list_answer(
            records=workspace_records,
            indexed_count=indexed_count,
        )

    @staticmethod
    def _is_document_inventory_query(query_text: str) -> bool:
        if _DOCUMENT_CONTENT_OVERRIDE_RE.search(query_text):
            return False
        return bool(
            _DOCUMENT_COUNT_QUERY_RE.search(query_text)
            or _DOCUMENT_LIST_QUERY_RE.search(query_text)
            or _DOCUMENT_METADATA_QUERY_RE.search(query_text)
            or _COLLECTION_QUERY_RE.search(query_text)
            or _COLLECTION_ANALYSIS_QUERY_RE.search(query_text)
            or _QUALITY_QUERY_RE.search(query_text)
            or _OCR_VISION_QUERY_RE.search(query_text)
            or _FAILURE_DIAG_QUERY_RE.search(query_text)
            or _COMPARISON_QUERY_RE.search(query_text)
        )

    @classmethod
    def _should_route_to_document_inventory(
        cls,
        *,
        query_text: str,
        document_ids: list[uuid.UUID] | None,
    ) -> bool:
        if not cls._is_document_inventory_query(query_text):
            return False
        if not document_ids:
            return True
        if cls._is_explicit_document_metadata_query(query_text):
            return True
        if cls._is_selected_document_content_query(query_text):
            return False
        return False

    @staticmethod
    def _is_explicit_document_metadata_query(query_text: str) -> bool:
        normalized = query_text.strip().lower()
        if _DOCUMENT_CONTENT_OVERRIDE_RE.search(normalized):
            return False
        if _DOCUMENT_CONTENT_INTENT_RE.search(normalized):
            return False
        if _DOCUMENT_OPERATIONAL_METADATA_RE.search(normalized):
            return True
        return bool(
            _DOCUMENT_COUNT_QUERY_RE.search(normalized)
            or _DOCUMENT_LIST_QUERY_RE.search(normalized)
            or _DOCUMENT_METADATA_QUERY_RE.search(normalized)
        )

    @staticmethod
    def _is_selected_document_content_query(query_text: str) -> bool:
        normalized = query_text.strip().lower()
        if _DOCUMENT_CONTENT_OVERRIDE_RE.search(normalized):
            return True
        if _DOCUMENT_OUTLINE_QUERY_RE.search(normalized):
            return True
        if _DOCUMENT_CONTENT_INTENT_RE.search(normalized):
            return True
        if _QUOTED_TERM_RE.search(normalized) and _CONTENT_FILTER_QUERY_RE.search(normalized):
            return True
        return ":" in normalized and any(
            token in normalized for token in ("table", "figure", "diagram", "chart", "section")
        )

    @staticmethod
    def _is_document_outline_query(query_text: str) -> bool:
        return bool(_DOCUMENT_OUTLINE_QUERY_RE.search(query_text))

    def _build_workspace_records(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        documents: list[Any],
    ) -> list[DocumentWorkspaceRecord]:
        if not documents:
            return []

        document_ids = [doc.id for doc in documents]
        embedding_summaries = self.chunks.get_embedding_summaries_by_document_ids(
            tenant_id=tenant_id,
            document_ids=document_ids,
        )
        chunk_stats = self.chunks.get_chunk_stats_by_document_ids(
            tenant_id=tenant_id,
            document_ids=document_ids,
        )
        ingestion_jobs = self.jobs.get_by_document_ids(
            tenant_id=tenant_id,
            document_ids=document_ids,
        )
        collection_names = self.collections.get_document_collection_names_global(
            user_id=user_id,
            document_ids=document_ids,
        )

        results = []
        for doc in documents:
            summary = embedding_summaries.get(doc.id)
            stats = chunk_stats.get(doc.id)
            results.append(
                DocumentWorkspaceRecord(
                    document=doc,
                    embedding_provider=summary.provider if summary else None,
                    embedding_model=summary.model if summary else None,
                    embedded_chunk_count=summary.embedded_chunk_count if summary else 0,
                    chunk_count=stats.chunk_count if stats else 0,
                    avg_chunk_quality=stats.avg_quality_score if stats else None,
                    ingestion_job=ingestion_jobs.get(doc.id),
                    collections=collection_names.get(doc.id, []),
                )
            )
        return results

    def _apply_metadata_question_filters(
        self,
        *,
        records: list[DocumentWorkspaceRecord],
        query_text: str,
    ) -> list[DocumentWorkspaceRecord]:
        next_documents = list(records)

        status_matches = [
            match.group(1).lower().replace(" ", "_").replace("-", "_")
            for match in _DOC_STATUS_RE.finditer(query_text)
        ]
        if any(token in query_text for token in ("embedding model", "embedder")):
            status_matches = [status for status in status_matches if status != "embedding"]
        if (
            len(set(status_matches)) == 1
            and (
                query_text.startswith("show ")
                or query_text.startswith("list ")
                or query_text.startswith("which ")
            )
            and " vs " not in query_text
            and " or " not in query_text
        ):
            requested = status_matches[0]
            next_documents = [
                record for record in next_documents if record.document.status == requested
            ]

        named_match = _NAMED_FILTER_RE.search(query_text)
        if named_match:
            raw = named_match.group(1) or named_match.group(2) or ""
            needle = raw.strip().strip("?").strip().lower()
            if needle:
                next_documents = [
                    record
                    for record in next_documents
                    if needle in record.document.filename.lower()
                ]

        collection_name = self._extract_collection_filter(query_text, next_documents)
        if collection_name:
            collection_needle = collection_name.lower()
            next_documents = [
                record
                for record in next_documents
                if any(collection_needle in collection.lower() for collection in record.collections)
            ]

        embedding_model = self._extract_embedding_model_filter(query_text)
        if embedding_model:
            embedding_needle = embedding_model.lower()
            next_documents = [
                record
                for record in next_documents
                if record.embedding_model is not None
                and embedding_needle in record.embedding_model.lower()
            ]

        now = datetime.now(tz=UTC)
        if "uploaded today" in query_text or re.search(r"(?i)\btoday\b", query_text):
            today = now.date()
            next_documents = [
                record
                for record in next_documents
                if record.document.created_at.astimezone(UTC).date() == today
            ]
        elif "uploaded yesterday" in query_text or re.search(r"(?i)\byesterday\b", query_text):
            yesterday = (now - timedelta(days=1)).date()
            next_documents = [
                record
                for record in next_documents
                if record.document.created_at.astimezone(UTC).date() == yesterday
            ]
        elif "this week" in query_text:
            week_start = (now - timedelta(days=now.weekday())).date()
            next_documents = [
                record
                for record in next_documents
                if record.document.created_at.astimezone(UTC).date() >= week_start
            ]
        elif "this month" in query_text:
            next_documents = [
                record
                for record in next_documents
                if (
                    record.document.created_at.astimezone(UTC).year == now.year
                    and record.document.created_at.astimezone(UTC).month == now.month
                )
            ]

        return next_documents

    def _build_inventory_grounding_chunks(
        self,
        *,
        query_text: str,
        grounding_text: str,
    ) -> list[RetrievedChunk]:
        metadata_content = (
            "Workspace metadata snapshot. Treat this as the source of truth for the current question.\n"
            "Rules:\n"
            "- Answer naturally, but only from the metadata in this snapshot.\n"
            "- Use fluent prose instead of copying the snapshot labels verbatim.\n"
            "- If the user asks for each document separately, organize the answer by document with clear sections.\n"
            "- Prefer complete sentences, direct wording, and concrete detail from the snapshot.\n"
            "- Never claim the workspace is empty unless the snapshot explicitly says there are no documents.\n"
            "- If a requested filename or filter has no match, say that clearly.\n"
            "- If the user asks what documents are available instead, list the available documents from this snapshot.\n\n"
            f"User request:\n{query_text}\n\n"
            f"Grounded workspace facts:\n{grounding_text}"
        )
        return [
            RetrievedChunk(
                document_id=generate_uuid7_with_fallback(),
                chunk_id=generate_uuid7_with_fallback(),
                filename="workspace-metadata",
                content=metadata_content,
                similarity_score=1.0,
                source_type="workspace",
                section_header="document_inventory",
                page_number=None,
            )
        ]

    @staticmethod
    def _build_inventory_llm_query(query_text: str) -> str:
        return (
            f"{query_text}\n\n"
            "Answer from the workspace metadata snapshot only. "
            "Keep the wording natural, direct, and non-template-like. "
            "Write like an intelligent assistant, not like a status dump. "
            "When the user asks for detailed information separately, break the answer into per-document sections. "
            "If no filename/filter matches, say that explicitly instead of saying the workspace is empty."
        )

    def _build_outline_grounding_chunks(
        self,
        *,
        query_text: str,
        grounding_text: str,
    ) -> list[RetrievedChunk]:
        outline_content = (
            "Document outline snapshot. Treat this as the source of truth for the current question.\n"
            "- Answer naturally, but only from the outline in this snapshot.\n"
            "- If the user asks for document titles or section headings, state them directly.\n\n"
            f"User request:\n{query_text}\n\n"
            f"Grounded outline facts:\n{grounding_text}"
        )
        return [
            RetrievedChunk(
                document_id=generate_uuid7_with_fallback(),
                chunk_id=generate_uuid7_with_fallback(),
                filename="document-outline",
                content=outline_content,
                similarity_score=1.0,
                source_type="workspace",
                section_header="document_outline",
                page_number=None,
            )
        ]

    @staticmethod
    def _build_outline_llm_query(query_text: str) -> str:
        return (
            f"{query_text}\n\n"
            "Answer from the document outline snapshot only. "
            "If titles or section headings are available, present them clearly and naturally."
        )

    def _extract_document_outline_from_chunks(
        self,
        chunk_contents: list[str],
    ) -> tuple[str | None, list[str]]:
        title: str | None = None
        headings: list[str] = []
        seen: set[str] = set()

        for chunk in chunk_contents[:12]:
            for raw_line in chunk.splitlines():
                line = " ".join(raw_line.split()).strip(" -\t")
                if not line or len(line) < 3:
                    continue
                if title is None and self._looks_like_document_title(line):
                    title = line
                    continue
                if self._looks_like_section_heading(line):
                    normalized = line.rstrip(".")
                    if normalized.lower() in seen:
                        continue
                    seen.add(normalized.lower())
                    headings.append(normalized)
        return title, headings

    @staticmethod
    def _looks_like_document_title(line: str) -> bool:
        lowered = line.lower()
        if any(
            token in lowered
            for token in (
                "published as",
                "conference paper",
                "cornell university",
                "{",
                "@",
                "arxiv",
            )
        ):
            return False
        if line.endswith("."):
            return False
        if _SECTION_HEADING_LINE_RE.match(line):
            return False
        return bool(_TITLE_CANDIDATE_RE.match(line))

    @staticmethod
    def _looks_like_section_heading(line: str) -> bool:
        compact = line.strip()
        if len(compact) > 120:
            return False
        if compact.endswith(".") and len(compact.split()) > 6:
            return False
        if _SECTION_HEADING_LINE_RE.match(compact):
            return True
        return bool(re.match(r"^\d+(?:\.\d+)*\s+[A-Z][A-Za-z0-9 ,:/()'\-]{2,80}$", compact))

    def _maybe_build_document_comparison_answer(
        self,
        *,
        query_text: str,
        records: list[DocumentWorkspaceRecord],
        tenant_id: uuid.UUID,
    ) -> str | None:
        explicit_needles = self._extract_named_comparison_needles(query_text)
        if not self._has_explicit_comparison_intent(
            query_text=query_text,
            records=records,
            explicit_needles=explicit_needles,
        ):
            return None

        comparison_records = self._select_records_for_comparison(
            query_text=query_text,
            records=records,
            explicit_needles=explicit_needles,
        )
        if len(comparison_records) < 2:
            return None

        evidence_term = self._extract_content_filter_term(query_text)
        evidence_hits = self._collect_evidence_hits(
            tenant_id=tenant_id,
            records=comparison_records,
            evidence_term=evidence_term,
        )
        scored = [
            (record, self._compute_document_health(record)) for record in comparison_records[:5]
        ]
        healthiest = max(scored, key=lambda item: item[1]["score"])
        weakest = min(scored, key=lambda item: item[1]["score"])

        lines = [
            f"Compared {len(scored)} documents across content evidence, ingestion health, extraction quality, and runtime setup.",
            f"Healthiest overall: {healthiest[0].document.filename} ({healthiest[1]['score']}/100).",
            f"Most at risk: {weakest[0].document.filename} ({weakest[1]['score']}/100).",
            "",
        ]
        for record, health in scored:
            doc = record.document
            extraction_bits = self._describe_extraction(record)
            runtime_bits = self._describe_runtime(record)
            lines.append(
                f"- {doc.filename}: status {doc.status}, health {health['score']}/100 ({health['band']})"
            )
            lines.append(f"  Extraction: {extraction_bits}")
            lines.append(f"  Runtime: {runtime_bits}")
            if health["reasons"]:
                lines.append(f"  Signals: {', '.join(health['reasons'])}")
            for evidence in evidence_hits.get(doc.id, []):
                lines.append(f"  Evidence: {evidence}")
        return "\n".join(lines)

    def _maybe_build_collection_analysis_answer(
        self,
        *,
        query_text: str,
        records: list[DocumentWorkspaceRecord],
    ) -> str | None:
        collection_index: dict[str, list[DocumentWorkspaceRecord]] = {}
        for record in records:
            for name in record.collections:
                collection_index.setdefault(name, []).append(record)

        if not collection_index:
            return None

        collection_name = self._extract_collection_filter(query_text, records)
        if collection_name and (
            "summary" in query_text or "summarize" in query_text or "overview" in query_text
        ):
            return self._format_collection_summary(
                collection_name=collection_name,
                records=collection_index.get(collection_name, []),
            )

        coverage_term = self._extract_collection_topic(query_text)
        if coverage_term:
            ranked_collections = sorted(
                (
                    (
                        name,
                        self._score_collection_coverage(
                            records=collection_records,
                            query_term=coverage_term,
                        ),
                    )
                    for name, collection_records in collection_index.items()
                ),
                key=lambda item: item[1]["score"],
                reverse=True,
            )
            best_name, best_payload = ranked_collections[0]
            lines = [
                f'The strongest Qel Connect space for "{coverage_term}" is {best_name}.',
                f"Coverage score: {best_payload['score']:.1f}",
                f"Matching documents: {best_payload['matched_docs']}/{best_payload['document_count']}",
            ]
            if best_payload["evidence"]:
                lines.append("Evidence:")
                for evidence in best_payload["evidence"][:3]:
                    lines.append(f"- {evidence}")
            if len(ranked_collections) > 1:
                runner_up_name, runner_up_payload = ranked_collections[1]
                lines.append(f"Runner-up: {runner_up_name} ({runner_up_payload['score']:.1f})")
            return "\n".join(lines)

        return None

    def _maybe_answer_metadata_content_query(
        self,
        *,
        auth: AuthContext,
        query_text: str,
        records: list[DocumentWorkspaceRecord],
    ) -> str | None:
        if not self._is_explicit_metadata_content_filter_query(query_text):
            return None

        term = self._extract_content_filter_term(query_text)
        if not term:
            return None

        retrieved = self.chunks.search_document_text(
            tenant_id=auth.tenant_id,
            query=term,
            document_ids=[record.document.id for record in records],
            limit=min(max(len(records) * 3, 6), 30),
        )
        if not retrieved:
            return f'No documents in the current filtered set matched "{term}".'

        matched: dict[uuid.UUID, DocumentWorkspaceRecord] = {
            record.document.id: record
            for record in records
            if any(hit.document_id == record.document.id for hit in retrieved)
        }
        if not matched:
            return f'No documents in the current filtered set matched "{term}".'

        scope = self._describe_filter_scope(records=records, query_text=query_text)
        lines = [f'Documents matching "{term}" {scope}:']
        hits_by_document: dict[uuid.UUID, list[Any]] = {}
        for hit in retrieved:
            hits_by_document.setdefault(hit.document_id, []).append(hit)

        for record in matched.values():
            doc = record.document
            lines.append(f"- {doc.filename} ({doc.status})")
            for hit in hits_by_document.get(doc.id, [])[:2]:
                snippet = SnippetService.clean(hit.content, max_chars=180)
                page = f" p.{hit.page_number}" if hit.page_number is not None else ""
                lines.append(f"  Evidence{page}: {snippet}")
        return "\n".join(lines)

    @staticmethod
    def _extract_content_filter_term(query_text: str) -> str | None:
        quoted = _QUOTED_TERM_RE.search(query_text)
        if quoted:
            return quoted.group(1).strip()

        for marker in (
            "mention ",
            "mentions ",
            "contains ",
            "contain ",
            "about ",
            "discuss ",
        ):
            if marker in query_text:
                term = query_text.split(marker, 1)[1].strip().strip("?").strip()
                return term or None
        return None

    @staticmethod
    def _is_explicit_metadata_content_filter_query(query_text: str) -> bool:
        normalized = query_text.strip().lower()
        if not _CONTENT_FILTER_QUERY_RE.search(normalized):
            return False
        if _QUOTED_TERM_RE.search(normalized):
            return True
        explicit_prefixes = (
            "which documents mention ",
            "which documents mentions ",
            "which documents contain ",
            "which documents contains ",
            "which documents talk about ",
            "which documents discuss ",
            "which documents are about ",
            "show documents that mention ",
            "show documents containing ",
            "show documents about ",
            "list documents that mention ",
            "list documents containing ",
            "list documents about ",
            "what documents mention ",
            "what documents contain ",
            "what documents are about ",
            "which files mention ",
            "which files contain ",
            "which pdfs mention ",
            "which pdfs contain ",
        )
        return any(prefix in normalized for prefix in explicit_prefixes)

    def _extract_collection_filter(
        self,
        query_text: str,
        records: list[DocumentWorkspaceRecord],
    ) -> str | None:
        available_collections = {
            collection.lower(): collection
            for record in records
            for collection in record.collections
        }
        if not available_collections:
            return None

        explicit_match = _COLLECTION_FILTER_RE.search(query_text)
        if explicit_match:
            raw_value = next((group for group in explicit_match.groups() if group), "")
            candidate = raw_value.strip().strip("?").strip()
            if candidate and candidate.lower() not in {
                "do you have",
                "contains",
                "membership",
            }:
                for lowered, original in available_collections.items():
                    if candidate.lower() in lowered or lowered in candidate.lower():
                        return original

        for lowered, original in available_collections.items():
            if lowered in query_text:
                return original
        return None

    @staticmethod
    def _extract_embedding_model_filter(query_text: str) -> str | None:
        explicit_match = _EMBEDDING_MODEL_FILTER_RE.search(query_text)
        if explicit_match:
            candidate = next((group for group in explicit_match.groups() if group), "")
            candidate = candidate.strip().strip("?").strip()
            if candidate and candidate.lower() not in {
                "per",
                "per document",
                "used",
                "was used",
            }:
                return candidate
        return None

    def _quality_signals(self, record: DocumentWorkspaceRecord) -> list[str]:
        doc = record.document
        quality_reasons: list[str] = []
        if doc.quarantined:
            quality_reasons.append("quarantined")
        if doc.information_yield is not None and doc.information_yield < 70:
            quality_reasons.append(f"yield {round(doc.information_yield)}%")
        if doc.extraction_coverage_score is not None and doc.extraction_coverage_score < 0.5:
            quality_reasons.append(f"coverage {round(doc.extraction_coverage_score * 100)}%")
        if record.embedded_chunk_count == 0 and doc.status != "indexed":
            quality_reasons.append("no embedded chunks")
        if not quality_reasons:
            quality_reasons.append("no major low-quality signal recorded")
        return quality_reasons

    def _select_records_for_comparison(
        self,
        *,
        query_text: str,
        records: list[DocumentWorkspaceRecord],
        explicit_needles: list[str] | None = None,
    ) -> list[DocumentWorkspaceRecord]:
        resolved_needles = explicit_needles or self._extract_named_comparison_needles(query_text)
        matched = []
        for record in records:
            filename = record.document.filename.lower()
            basename = filename.rsplit(".", 1)[0]
            if filename in query_text or basename in query_text:
                matched.append(record)
                continue
            if any(needle in filename or needle in basename for needle in resolved_needles):
                matched.append(record)

        if len(matched) >= 2:
            deduped: dict[uuid.UUID, DocumentWorkspaceRecord] = {}
            for record in matched:
                deduped[record.document.id] = record
            return list(deduped.values())

        return records[: min(len(records), 5)]

    @staticmethod
    def _extract_named_comparison_needles(query_text: str) -> list[str]:
        return [match.group(1).strip().lower() for match in _QUOTED_TERM_RE.finditer(query_text)]

    def _has_explicit_comparison_intent(
        self,
        *,
        query_text: str,
        records: list[DocumentWorkspaceRecord],
        explicit_needles: list[str],
    ) -> bool:
        if any(
            token in query_text for token in ("compare", "comparison", "difference", "side by side")
        ):
            return True

        if any(token in query_text for token in ("versus", " vs ", " vs.", " vs?")):
            return (
                any(
                    record.document.filename.lower() in query_text
                    or record.document.filename.lower().rsplit(".", 1)[0] in query_text
                    for record in records
                )
                or len(explicit_needles) >= 2
            )

        return False

    def _collect_evidence_hits(
        self,
        *,
        tenant_id: uuid.UUID,
        records: list[DocumentWorkspaceRecord],
        evidence_term: str | None,
    ) -> dict[uuid.UUID, list[str]]:
        if evidence_term:
            hits = self.chunks.search_document_text(
                tenant_id=tenant_id,
                document_ids=[record.document.id for record in records],
                query=evidence_term,
                limit=min(max(len(records) * 2, 4), 20),
            )
            grouped: dict[uuid.UUID, list[str]] = {}
            for hit in hits:
                snippet = SnippetService.clean(hit.content, max_chars=170)
                page = f"p.{hit.page_number}" if hit.page_number is not None else "snippet"
                grouped.setdefault(hit.document_id, []).append(f"{page}: {snippet}")
            return grouped

        grouped = {}
        for record in records:
            preview_chunks = self.chunks.get_by_document_id(
                tenant_id=tenant_id,
                document_id=record.document.id,
                limit=1,
            )
            if not preview_chunks:
                continue
            grouped[record.document.id] = [
                SnippetService.clean(preview_chunks[0].content, max_chars=170)
            ]
        return grouped

    @staticmethod
    def _extract_collection_topic(query_text: str) -> str | None:
        for marker in (
            "best collection for ",
            "best collection to answer ",
            "strongest coverage for ",
            "which collection has the strongest coverage for ",
            "which collection is best for ",
        ):
            if marker in query_text:
                term = (
                    query_text.split(marker, 1)[1].strip().strip("?").strip().strip('"').strip("'")
                )
                return term or None
        return None

    def _score_collection_coverage(
        self,
        *,
        records: list[DocumentWorkspaceRecord],
        query_term: str,
    ) -> dict[str, Any]:
        hits = self.chunks.search_document_text(
            tenant_id=records[0].document.tenant_id,
            document_ids=[record.document.id for record in records],
            query=query_term,
            limit=min(max(len(records) * 4, 8), 30),
        )
        matched_doc_ids = {hit.document_id for hit in hits}
        avg_health = (
            sum(self._compute_document_health(record)["score"] for record in records) / len(records)
            if records
            else 0.0
        )
        evidence = []
        for hit in hits[:4]:
            snippet = SnippetService.clean(hit.content, max_chars=160)
            evidence.append(f"{hit.filename}: {snippet}")
        score = (len(matched_doc_ids) * 10.0) + (len(hits) * 2.0) + (avg_health * 0.1)
        return {
            "score": score,
            "matched_docs": len(matched_doc_ids),
            "document_count": len(records),
            "evidence": evidence,
        }
