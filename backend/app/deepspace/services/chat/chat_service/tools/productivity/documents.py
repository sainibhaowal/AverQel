"""Tool handlers for document_read, document_compare, and document_query."""

from __future__ import annotations

from app.deepspace.services.chat.chat_service.constants import (
    Any,
    AuthContext,
    DeepSpaceMCPTool,
    EmbeddingService,
    RerankerService,
    RetrievedChunkRow,
    difflib,
    itertools,
    uuid,
)


async def handle_document_tool(
    self: Any,
    *,
    tool_name: str,
    arguments: dict[str, Any],
    auth: AuthContext,
    conversation_id: uuid.UUID,
    web_provider: Any | None,
    web_candidate: Any | None,
    request: Any | None,
    mcp_binding: DeepSpaceMCPTool | None = None,
    mcp_bindings: dict[str, DeepSpaceMCPTool] | None = None,
    mcp_approval_granted: bool = False,
    assistant_message_id: uuid.UUID | None = None,
    ignore_existing_tasks: bool = False,
    user_prompt: str | None = None,
    native_tool_names: set[str] | None = None,
) -> dict[str, Any] | None:
    if tool_name == "document_read":
        file_id = str(arguments.get("file_id") or "").strip() or None
        filename = str(arguments.get("filename") or "").strip() or None
        # Models occasionally place an exact filename in ``file_id``
        # after a Library inventory call.  Treat a non-UUID value as the
        # filename lookup it clearly represents; authorization still
        # happens inside read_workspace_file against this conversation.
        if file_id and not filename:
            try:
                uuid.UUID(file_id)
            except ValueError:
                filename, file_id = file_id, None
        if not file_id and not filename:
            raise ValueError("document_read requires file_id or filename.")
        result = self.task_store.read_workspace_file(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            conversation_id=conversation_id,
            file_id=file_id,
            filename=filename,
        )
        # Keep a direct read bounded enough for the smallest production
        # context windows. Larger documents should use document_query or
        # sandbox file access; returning 200k characters here can make the
        # next provider round fail before it can answer.
        limit = min(32_000, max(100, int(arguments.get("max_characters") or 16_000)))
        text = str(result.get("extracted_text") or result.get("content") or "")
        return {
            "file": {
                key: result.get(key)
                for key in ("id", "name", "content_type", "size_bytes", "version")
            },
            "text": text[:limit],
            "truncated": len(text) > limit,
            "extraction_status": result.get("extraction_status"),
            "citation": {
                "file_id": result.get("id"),
                "filename": result.get("name"),
            },
        }
    if tool_name == "document_compare":
        raw_file_ids = arguments.get("file_ids")
        if isinstance(raw_file_ids, list):
            file_ids = [str(item or "").strip() for item in raw_file_ids]
        else:
            file_ids = [
                str(arguments.get("left_file_id") or "").strip(),
                str(arguments.get("right_file_id") or "").strip(),
            ]
        # Keep caller order while refusing ambiguous duplicate comparisons.
        file_ids = list(dict.fromkeys(file_id for file_id in file_ids if file_id))
        if len(file_ids) < 2 or len(file_ids) > 5:
            raise ValueError("document_compare requires 2 to 5 different file ids.")
        documents = [
            self.task_store.read_workspace_file(
                tenant_id=auth.tenant_id,
                user_id=auth.user_id,
                conversation_id=conversation_id,
                file_id=file_id,
            )
            for file_id in file_ids
        ]
        limit = min(100_000, max(100, int(arguments.get("max_characters") or 30_000)))
        pairs = list(itertools.combinations(documents, 2))
        comparison_limit = max(100, limit // len(pairs))

        def compare_pair(left: dict[str, Any], right: dict[str, Any]) -> dict[str, Any]:
            raw_left = str(left.get("extracted_text") or left.get("content") or "")
            raw_right = str(right.get("extracted_text") or right.get("content") or "")
            left_text = raw_left[:limit]
            right_text = raw_right[:limit]
            left_lines = left_text.splitlines()
            right_lines = right_text.splitlines()
            rendered = "\n".join(difflib.unified_diff(left_lines, right_lines, lineterm=""))
            matcher = difflib.SequenceMatcher(a=left_lines, b=right_lines, autojunk=False)
            equal_blocks = [opcode for opcode in matcher.get_opcodes() if opcode[0] == "equal"]
            unchanged_lines = sum(
                end_left - start_left for _, start_left, end_left, _, _ in equal_blocks
            )
            samples = []
            for _, start_left, end_left, start_right, _end_right in equal_blocks[:3]:
                samples.append(
                    {
                        "left_line_start": start_left + 1,
                        "right_line_start": start_right + 1,
                        "line_count": end_left - start_left,
                        "text": "\n".join(left_lines[start_left : min(end_left, start_left + 3)]),
                    }
                )
            return {
                "left": {"id": left.get("id"), "name": left.get("name")},
                "right": {"id": right.get("id"), "name": right.get("name")},
                "comparison_method": "exact_line_diff",
                "source_truncated": len(raw_left) > limit or len(raw_right) > limit,
                "diff": rendered[:comparison_limit],
                "truncated": len(rendered) > comparison_limit,
                "unchanged": {
                    "exact_line_count": unchanged_lines,
                    "matching_blocks": len(equal_blocks),
                    "samples": samples,
                },
                "citation": {
                    "left_file_id": left.get("id"),
                    "right_file_id": right.get("id"),
                },
            }

        comparisons = [compare_pair(left, right) for left, right in pairs]
        if len(comparisons) == 1:
            # Retain the established two-file response shape for existing
            # clients and model prompts, while adding accurate method and
            # unchanged-line metadata.
            return comparisons[0]
        return {
            "comparison_method": "exact_line_diff_pairwise",
            "file_count": len(documents),
            "comparisons": comparisons,
            "citation": {"file_ids": [document.get("id") for document in documents]},
        }
    if tool_name == "document_query":
        query = str(arguments.get("query") or "").strip()
        if not query:
            raise ValueError("document_query requires query.")
        limit = min(20, max(1, int(arguments.get("limit") or 8)))
        file_id = str(arguments.get("file_id") or "").strip() or None
        if file_id:
            candidates = [
                self.task_store.read_workspace_file(
                    tenant_id=auth.tenant_id,
                    user_id=auth.user_id,
                    conversation_id=conversation_id,
                    file_id=file_id,
                )
            ]
        else:
            entries = self.task_store.list_workspace_entries(
                tenant_id=auth.tenant_id,
                user_id=auth.user_id,
                conversation_id=conversation_id,
            )
            candidates = [
                self.task_store.read_workspace_file(
                    tenant_id=auth.tenant_id,
                    user_id=auth.user_id,
                    conversation_id=conversation_id,
                    file_id=str(item["id"]),
                )
                for item in entries.get("files", [])[:50]
            ]
        needle = query.casefold()
        passages: list[dict[str, Any]] = []
        ranked_candidates: list[RetrievedChunkRow] = []
        source_file_ids: dict[uuid.UUID, str] = {}
        # Workspace uploads are intentionally separate from canonical
        # indexed documents (they are conversation-scoped).  Build a
        # bounded hybrid index over their extracted/OCR text for this
        # query, then use the same embedding and reranker services as the
        # canonical RAG path.  This keeps Library authorization unchanged
        # while avoiding a second durable vector store for ephemeral files.
        workspace_chunks: list[tuple[RetrievedChunkRow, str, bool]] = []
        max_chunks = 240
        max_file_chars = 200_000
        for candidate in candidates:
            content = str(candidate.get("content") or candidate.get("extracted_text") or "")
            content = content[:max_file_chars]
            lines = content.splitlines()
            for start in range(0, len(lines), 8):
                if len(workspace_chunks) >= max_chunks:
                    break
                passage_text = "\n".join(lines[start : start + 8])[:4000].strip()
                if not passage_text:
                    continue
                chunk_id = uuid.uuid5(
                    uuid.NAMESPACE_URL,
                    f"workspace:{candidate.get('id')}:{start}",
                )
                row = RetrievedChunkRow(
                    document_id=uuid.uuid5(uuid.NAMESPACE_URL, f"workspace:{candidate.get('id')}"),
                    chunk_id=chunk_id,
                    filename=str(candidate.get("name") or "Library file"),
                    content=passage_text,
                    similarity_score=0.0,
                    source_type="workspace",
                    chunk_index=start,
                    page_number=None,
                )
                source_file_ids[chunk_id] = str(candidate.get("id") or "")
                workspace_chunks.append((row, passage_text, needle in passage_text.casefold()))

        embedding_metadata: dict[str, Any] = {
            "applied": False,
            "reason": "no_chunks",
        }
        if workspace_chunks:
            try:
                embedding_service = EmbeddingService(self.settings, self.db)
                embedding_result = embedding_service.embed_many_with_metadata(
                    [query, *(item[1] for item in workspace_chunks)],
                    tenant_id=auth.tenant_id,
                    actor_user_id=auth.user_id,
                )
                query_vector = embedding_result.vectors[0]
                if embedding_result.metadata.provider == "nvidia-nim":
                    # NIM embedding models that require input_type need a
                    # query vector distinct from the passage vectors.
                    query_vector = embedding_service.embed_many_with_metadata(
                        [query],
                        tenant_id=auth.tenant_id,
                        actor_user_id=auth.user_id,
                        input_type="query",
                    ).vectors[0]
                query_norm = sum(value * value for value in query_vector) ** 0.5
                for index, (row, _text, lexical_match) in enumerate(workspace_chunks, start=1):
                    vector = embedding_result.vectors[index]
                    vector_norm = sum(value * value for value in vector) ** 0.5
                    cosine = (
                        sum(left * right for left, right in zip(query_vector, vector, strict=False))
                        / (query_norm * vector_norm)
                        if query_norm and vector_norm
                        else 0.0
                    )
                    # Exact lexical hits remain a useful precision boost,
                    # while semantic similarity finds paraphrases and OCR
                    # variants that do not contain the query verbatim.
                    row.similarity_score = max(0.0, cosine) + (0.25 if lexical_match else 0.0)
                embedding_metadata = {
                    "applied": True,
                    "provider": embedding_result.metadata.provider,
                    "model": embedding_result.metadata.model,
                    "fallback_used": embedding_result.metadata.fallback_used,
                    "chunks_considered": len(workspace_chunks),
                }
            except Exception:  # noqa: BLE001
                # Provider outages must not turn an authorized Library
                # read into an error.  Preserve deterministic lexical
                # retrieval as the documented fallback.
                for row, _text, lexical_match in workspace_chunks:
                    row.similarity_score = 1.0 if lexical_match else 0.0
                embedding_metadata = {
                    "applied": False,
                    "reason": "embedding_unavailable",
                    "chunks_considered": len(workspace_chunks),
                }
        ranked_candidates = [
            row
            for row, _text, _lexical in sorted(
                workspace_chunks,
                key=lambda item: item[0].similarity_score,
                reverse=True,
            )
            if row.similarity_score > 0
        ]
        rerank_metadata: dict[str, Any] = {"applied": False, "reason": "no_matches"}
        if ranked_candidates:
            try:
                reranked = RerankerService(self.db, self.settings).rerank_chunks(
                    tenant_id=auth.tenant_id,
                    workspace_id=None,
                    actor_user_id=auth.user_id,
                    query=query,
                    chunks=ranked_candidates[: min(20, len(ranked_candidates))],
                    top_n=limit,
                )
                ranked_candidates = reranked.chunks
                rerank_metadata = {
                    "applied": reranked.metadata.applied,
                    "provider": reranked.metadata.provider,
                    "model": reranked.metadata.model,
                    "failure_reason": reranked.metadata.failure_reason,
                }
            except Exception:  # noqa: BLE001
                # Workspace files may not have provider configuration; the
                # deterministic lexical order remains a safe fallback.
                rerank_metadata = {
                    "applied": False,
                    "reason": "reranker_unavailable",
                }
        for row in ranked_candidates[:limit]:
            line_number = row.chunk_index + 1
            passages.append(
                {
                    "file_id": source_file_ids.get(row.chunk_id),
                    "filename": row.filename,
                    "line_start": line_number,
                    "line_end": row.chunk_index + 8,
                    "text": row.content,
                    "citation": f"file:{source_file_ids.get(row.chunk_id)}#L{line_number}",
                }
            )
        return {
            "query": query,
            "passages": passages,
            "total_matches": len(ranked_candidates),
            "retrieval": {
                "strategy": "workspace_hybrid",
                "reranker": rerank_metadata,
                "embeddings": embedding_metadata,
            },
        }
    return None
