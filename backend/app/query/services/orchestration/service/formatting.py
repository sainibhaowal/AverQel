"""QueryService formatting mixin (16 methods)."""

from __future__ import annotations

from app.query.services.orchestration.service._base import QueryServiceMixinBase
from app.query.services.orchestration.service.constants import (
    _DOC_STATUS_RE,
    _FALLBACK_LIST_RE,
    _NAMED_FILTER_RE,
    _OCR_VISION_QUERY_RE,
    _QUALITY_QUERY_RE,
    Any,
)
from app.query.services.orchestration.service.types import (
    DocumentWorkspaceRecord,
)


class QueryFormattingMixin(QueryServiceMixinBase):
    def _format_embedding_model_answer(self, *, records: list[DocumentWorkspaceRecord]) -> str:
        lines = ["Embedding runtime by document:"]
        for record in records:
            doc = record.document
            if record.embedding_model is None:
                lines.append(f"- {doc.filename}: not embedded yet")
                continue
            lines.append(
                f"- {doc.filename}: {record.embedding_provider} / {record.embedding_model} "
                f"({record.embedded_chunk_count} chunks)"
            )
        return "\n".join(lines)

    def _format_status_answer(self, *, records: list[DocumentWorkspaceRecord]) -> str:
        by_status: dict[str, list[Any]] = {}
        for record in records:
            by_status.setdefault(record.document.status, []).append(record.document)

        lines = [f"Document status summary for {len(records)} documents:"]
        for status in sorted(by_status):
            lines.append(f"- {status}: {len(by_status[status])}")

        lines.append("")
        lines.append("Documents:")
        for record in records:
            doc = record.document
            lines.append(f"- {doc.filename} ({doc.status})")
        return "\n".join(lines)

    def _format_storage_answer(
        self,
        *,
        records: list[DocumentWorkspaceRecord],
        total_size: int,
        include_per_document: bool = False,
    ) -> str:
        lines = [
            f"Total storage used by {len(records)} documents: {self._format_bytes(total_size)}"
        ]
        if include_per_document:
            lines.append("")
            lines.append("Per-document sizes:")
            for record in records:
                doc = record.document
                lines.append(f"- {doc.filename}: {self._format_bytes(doc.size_bytes)}")
        return "\n".join(lines)

    def _format_inventory_list_answer(
        self,
        *,
        records: list[DocumentWorkspaceRecord],
        indexed_count: int | None = None,
    ) -> str:
        resolved_indexed = indexed_count
        if resolved_indexed is None:
            resolved_indexed = sum(1 for record in records if record.document.status == "indexed")

        lines = [f"You currently have {len(records)} documents in this workspace."]
        if resolved_indexed == len(records):
            lines.append("All of them are indexed and ready for querying.")
        else:
            lines.append(f"{resolved_indexed} of them are indexed and query-ready.")
        lines.append("")
        lines.append("Available documents:")
        for record in records:
            doc = record.document
            lines.append(f"- {doc.filename} ({doc.status})")
        return "\n".join(lines)

    def _format_empty_inventory_result(
        self,
        *,
        query_text: str,
        all_records: list[DocumentWorkspaceRecord],
    ) -> str:
        if not all_records:
            return "You currently have no available documents in this workspace."

        named_match = _NAMED_FILTER_RE.search(query_text)
        if named_match:
            raw = named_match.group(1) or named_match.group(2) or ""
            needle = raw.strip().strip("?").strip()
            if needle:
                lines = [f'No documents matched the filename filter "{needle}".']
                if _FALLBACK_LIST_RE.search(query_text) or "what documents" in query_text:
                    lines.append("")
                    lines.append(self._format_inventory_list_answer(records=all_records))
                return "\n".join(lines)

        collection_name = self._extract_collection_filter(query_text, all_records)
        if collection_name:
            return f'No documents matched Qel Connect space "{collection_name}" in the current workspace slice.'

        embedding_model = self._extract_embedding_model_filter(query_text)
        if embedding_model:
            return f'No documents matched embedding model "{embedding_model}" in the current workspace slice.'

        status_matches = [
            match.group(1).lower().replace(" ", "_").replace("-", "_")
            for match in _DOC_STATUS_RE.finditer(query_text)
        ]
        if status_matches:
            requested = status_matches[0]
            return f'No documents matched the requested status filter "{requested}".'

        return "No documents matched the requested workspace filters."

    def _format_failure_diagnosis_answer(self, *, records: list[DocumentWorkspaceRecord]) -> str:
        failures = [
            record
            for record in records
            if record.document.status in {"failed", "dead_lettered"}
            or (record.ingestion_job is not None and record.ingestion_job.last_error_message)
        ]
        if not failures:
            return "No failed or dead-lettered documents were found in this workspace."

        lines = ["Failed ingestion diagnostics:"]
        for record in failures:
            lines.extend(self._render_failure_record(record))
        return "\n".join(lines)

    def _format_ocr_vision_answer(
        self,
        *,
        records: list[DocumentWorkspaceRecord],
        query_text: str,
    ) -> str:
        target = (
            "ocr"
            if "ocr" in query_text and "vision" not in query_text
            else ("vision" if "vision" in query_text and "ocr" not in query_text else "both")
        )
        if target == "ocr":
            filtered = [record for record in records if record.document.extraction_ocr_used]
            label = "OCR"
        elif target == "vision":
            filtered = [record for record in records if record.document.extraction_vision_used]
            label = "Vision"
        else:
            filtered = [
                record
                for record in records
                if record.document.extraction_ocr_used or record.document.extraction_vision_used
            ]
            label = "OCR/Vision"

        if not filtered:
            return f"No documents using {label} were found."

        lines = [f"Documents using {label}:"]
        for record in filtered:
            doc = record.document
            details: list[str] = []
            if doc.extraction_ocr_used:
                details.append("OCR")
            if doc.extraction_vision_used:
                details.append("Vision")
            extra: list[str] = []
            if doc.extraction_method:
                extra.append(doc.extraction_method)
            if doc.extraction_coverage_score is not None:
                extra.append(f"coverage {round(doc.extraction_coverage_score * 100)}%")
            suffix = f" | {', '.join(extra)}" if extra else ""
            lines.append(f"- {doc.filename} ({', '.join(details)}){suffix}")
        return "\n".join(lines)

    def _format_quality_answer(self, *, records: list[DocumentWorkspaceRecord]) -> str:
        low_quality = [
            record
            for record in records
            if record.document.quarantined
            or (
                record.document.information_yield is not None
                and record.document.information_yield < 70
            )
            or (
                record.document.extraction_coverage_score is not None
                and record.document.extraction_coverage_score < 0.5
            )
        ]
        if not low_quality:
            return "No low-quality documents were detected in the current workspace."

        lines = ["Low-quality document signals:"]
        for record in low_quality:
            doc = record.document
            quality_reasons = self._quality_signals(record)
            lines.append(f"- {doc.filename}: {', '.join(quality_reasons)}")
            if doc.extraction_warnings:
                lines.append(f"  Warnings: {', '.join(doc.extraction_warnings)}")
        return "\n".join(lines)

    def _format_collection_answer(
        self,
        *,
        records: list[DocumentWorkspaceRecord],
        query_text: str,
    ) -> str:
        collection_name = self._extract_collection_filter(query_text, records)
        if collection_name:
            filtered = [
                record
                for record in records
                if any(
                    collection_name.lower() in collection.lower()
                    for collection in record.collections
                )
            ]
            if not filtered:
                return f'No documents were found in Qel Connect space "{collection_name}".'

            lines = [f'Documents in Qel Connect space "{collection_name}":']
            for record in filtered:
                lines.append(f"- {record.document.filename} ({record.document.status})")
            return "\n".join(lines)

        if "which collection" in query_text or "what collection" in query_text:
            lines = ["Qel Connect membership by document:"]
            for record in records:
                doc = record.document
                if record.collections:
                    lines.append(f"- {doc.filename}: {', '.join(record.collections)}")
                else:
                    lines.append(f"- {doc.filename}: no Qel Connect space")
            return "\n".join(lines)

        collection_index: dict[str, list[str]] = {}
        for record in records:
            for name in record.collections:
                collection_index.setdefault(name, []).append(record.document.filename)
        if not collection_index:
            return "No Qel Connect memberships were found for the current document set."

        lines = ["Qel Connect spaces in this workspace slice:"]
        for name in sorted(collection_index):
            lines.append(f"- {name}: {len(collection_index[name])} documents")
        return "\n".join(lines)

    def _render_failure_record(self, record: DocumentWorkspaceRecord) -> list[str]:
        doc = record.document
        job = record.ingestion_job
        reason = (
            getattr(job, "last_error_message", None)
            or getattr(job, "dead_letter_reason", None)
            or getattr(job, "last_error_code", None)
            or "No explicit error message recorded."
        )
        code = getattr(job, "last_error_code", None) if job is not None else None
        attempts = (
            f"{job.attempt_count}/{job.max_attempts}"
            if job is not None and getattr(job, "max_attempts", None)
            else None
        )
        stage = getattr(job, "status", None) if job is not None else None

        lines = [f"- {doc.filename} ({doc.status})"]
        if stage:
            lines.append(f"  Stage: {stage}")
        lines.append(f"  Progress: {doc.processing_progress}%")
        if attempts:
            lines.append(f"  Attempts: {attempts}")
        if code:
            lines.append(f"  Error code: {code}")
        lines.append(f"  Reason: {reason}")
        if doc.extraction_warnings:
            lines.append(f"  Extraction warnings: {', '.join(doc.extraction_warnings)}")
        return lines

    def _describe_filter_scope(
        self,
        *,
        records: list[DocumentWorkspaceRecord],
        query_text: str,
    ) -> str:
        scope_parts: list[str] = []
        status_matches = {
            match.group(1).lower().replace(" ", "_").replace("-", "_")
            for match in _DOC_STATUS_RE.finditer(query_text)
        }
        if len(status_matches) == 1:
            scope_parts.append(f"within {next(iter(status_matches))} documents")

        collection_name = self._extract_collection_filter(query_text, records)
        if collection_name:
            scope_parts.append(f'in collection "{collection_name}"')

        embedding_model = self._extract_embedding_model_filter(query_text)
        if embedding_model:
            scope_parts.append(f'using embedding model "{embedding_model}"')

        if _OCR_VISION_QUERY_RE.search(query_text):
            if "ocr" in query_text and "vision" not in query_text:
                scope_parts.append("using OCR")
            elif "vision" in query_text and "ocr" not in query_text:
                scope_parts.append("using vision extraction")

        if _QUALITY_QUERY_RE.search(query_text):
            scope_parts.append("within the low-quality slice")

        if not scope_parts:
            return "after metadata filtering"
        return "in the filtered workspace slice (" + ", ".join(scope_parts) + ")"

    def _format_collection_summary(
        self,
        *,
        collection_name: str,
        records: list[DocumentWorkspaceRecord],
    ) -> str:
        if not records:
            return f'No documents were found in Qel Connect space "{collection_name}".'

        total_size = sum(record.document.size_bytes for record in records)
        avg_health = sum(
            self._compute_document_health(record)["score"] for record in records
        ) / len(records)
        statuses: dict[str, int] = {}
        for record in records:
            statuses[record.document.status] = statuses.get(record.document.status, 0) + 1

        lines = [
            f'Qel Connect summary for "{collection_name}":',
            f"- Documents: {len(records)}",
            f"- Total storage: {self._format_bytes(total_size)}",
            f"- Average document health: {avg_health:.1f}/100",
            f"- Status mix: {', '.join(f'{status}={count}' for status, count in sorted(statuses.items()))}",
            "Documents:",
        ]
        for record in records[:6]:
            health = self._compute_document_health(record)
            lines.append(
                f"- {record.document.filename}: {record.document.status}, health {health['score']}/100, "
                f"embedding {record.embedding_model or 'not embedded'}"
            )
        return "\n".join(lines)

    def _compute_document_health(self, record: DocumentWorkspaceRecord) -> dict[str, Any]:
        doc = record.document
        score = 100.0
        reasons: list[str] = []

        if doc.status in {"failed", "dead_lettered"}:
            score -= 40
            reasons.append("failed ingestion")
        elif doc.status in {
            "queued",
            "downloading",
            "parsing",
            "chunking",
            "embedding",
        }:
            score -= 15
            reasons.append(f"in-progress ({doc.status})")
        elif doc.status == "needs_reingestion":
            score -= 25
            reasons.append("needs re-ingestion")

        if doc.quarantined:
            score -= 20
            reasons.append("quarantined")
        if doc.information_yield is not None:
            if doc.information_yield < 70:
                score -= min(25.0, (70 - doc.information_yield) * 0.5)
                reasons.append(f"low yield {round(doc.information_yield)}%")
        else:
            score -= 8
            reasons.append("missing yield score")
        if doc.extraction_coverage_score is not None:
            if doc.extraction_coverage_score < 0.5:
                score -= min(20.0, (0.5 - doc.extraction_coverage_score) * 40)
                reasons.append(f"low coverage {round(doc.extraction_coverage_score * 100)}%")
        else:
            score -= 6
            reasons.append("missing coverage score")

        if doc.extraction_warnings:
            score -= min(12.0, len(doc.extraction_warnings) * 4.0)
            reasons.append(f"{len(doc.extraction_warnings)} extraction warning(s)")
        if record.embedded_chunk_count == 0:
            score -= 18
            reasons.append("no embedded chunks")
        if record.chunk_count == 0:
            score -= 12
            reasons.append("no text chunks")
        if record.avg_chunk_quality is not None and record.avg_chunk_quality < 0:
            score -= min(10.0, abs(record.avg_chunk_quality) * 10.0)
            reasons.append(f"negative citation feedback ({record.avg_chunk_quality:.2f})")

        final_score = max(0, min(100, int(round(score))))
        if final_score >= 85:
            band = "strong"
        elif final_score >= 70:
            band = "healthy"
        elif final_score >= 50:
            band = "watch"
        elif final_score >= 30:
            band = "at-risk"
        else:
            band = "critical"
        return {"score": final_score, "band": band, "reasons": reasons}

    def _describe_extraction(self, record: DocumentWorkspaceRecord) -> str:
        doc = record.document
        method = doc.extraction_method or "unknown method"
        coverage = (
            f"coverage {round(doc.extraction_coverage_score * 100)}%"
            if doc.extraction_coverage_score is not None
            else "coverage n/a"
        )
        yield_text = (
            f"yield {round(doc.information_yield)}%"
            if doc.information_yield is not None
            else "yield n/a"
        )
        modality = []
        if doc.extraction_ocr_used:
            modality.append("OCR")
        if doc.extraction_vision_used:
            modality.append("Vision")
        if not modality:
            modality.append("native text")
        return f"{method}, {coverage}, {yield_text}, {', '.join(modality)}"

    def _describe_runtime(self, record: DocumentWorkspaceRecord) -> str:
        embedding = (
            f"{record.embedding_provider} / {record.embedding_model}"
            if record.embedding_model
            else "not embedded"
        )
        collections = (
            ", ".join(record.collections) if record.collections else "no Qel Connect space"
        )
        quality = (
            f", avg chunk quality {record.avg_chunk_quality:.2f}"
            if record.avg_chunk_quality is not None
            else ""
        )
        return (
            f"{embedding}, chunks {record.chunk_count}, embedded {record.embedded_chunk_count}, "
            f"Qel Connect spaces {collections}{quality}"
        )

    @staticmethod
    def _format_bytes(size_bytes: int) -> str:
        value = float(size_bytes)
        units = ["B", "KB", "MB", "GB", "TB"]
        for unit in units:
            if value < 1024 or unit == units[-1]:
                if unit == "B":
                    return f"{int(value)} {unit}"
                return f"{value:.2f} {unit}"
            value /= 1024
        return f"{size_bytes} B"
