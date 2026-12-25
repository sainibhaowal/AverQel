from __future__ import annotations

from io import BytesIO
from typing import cast

from pypdf import PdfReader

from app.core.config import Settings
from app.core.errors import ApiError
from app.documents.services.pdf_render_service import PdfRenderService
from app.ingestion.services.extractors.base import (
    BaseExtractor,
    ExtractionRequest,
    ExtractionResult,
)
from app.ingestion.services.extractors.layout_vision_extractor import (
    LayoutVisionExtractor,
)
from app.ingestion.services.parsing.parser_service import sanitize_document_text
from app.ingestion.services.vision.ocr_service import OcrPageResult, OcrService


class PdfExtractor(BaseExtractor):
    extraction_method = "pdf_text"
    supported_extensions = frozenset({".pdf"})
    supported_mime_types = frozenset({"application/pdf"})

    def __init__(
        self,
        *,
        max_pdf_pages: int,
        max_text_chars: int,
        settings: Settings,
        ocr_service: OcrService | None = None,
        pdf_render_service: PdfRenderService | None = None,
        vision_extractor: LayoutVisionExtractor | None = None,
    ) -> None:
        self.max_pdf_pages = max_pdf_pages
        self.max_text_chars = max_text_chars
        self.settings = settings
        self.ocr_service = ocr_service or OcrService(settings)
        self.pdf_render = pdf_render_service or PdfRenderService(settings)
        self.vision_extractor = vision_extractor or LayoutVisionExtractor(
            settings=settings,
            ocr_service=cast(OcrService | None, self.ocr_service),
            pdf_render_service=cast(PdfRenderService | None, self.pdf_render),
        )

    def extract(self, request: ExtractionRequest) -> ExtractionResult:
        try:
            reader = PdfReader(BytesIO(request.payload))
        except Exception as exc:  # noqa: BLE001
            raise ApiError(
                code="PDF_PARSE_FAILED",
                message="Failed to parse PDF document.",
                status_code=422,
            ) from exc

        if len(reader.pages) > self.max_pdf_pages:
            raise ApiError(
                code="PDF_PAGE_LIMIT_EXCEEDED",
                message="PDF exceeds page processing limit.",
                status_code=422,
                details={"max_pages": self.max_pdf_pages},
            )

        extracted: list[str] = []
        page_parse_failures = 0
        low_coverage_pages: list[int] = []
        for index, page in enumerate(reader.pages, start=1):
            try:
                text = page.extract_text() or ""
            except Exception:  # noqa: BLE001
                text = ""
                page_parse_failures += 1
            cleaned = sanitize_document_text(text).strip()
            extracted.append(cleaned)
            # A page may contain a scanned/image layer plus a small amount of
            # native text (a caption, footer, or hidden OCR layer). Treat those
            # pages as OCR candidates too, while keeping normal born-digital
            # pages on the more accurate native-text path.
            if len(cleaned) < 30 or (self._page_contains_images(page) and len(cleaned) < 120):
                low_coverage_pages.append(index)

        if page_parse_failures == len(reader.pages) and reader.pages:
            raise ApiError(
                code="PDF_PARSE_FAILED",
                message="Failed to parse PDF document.",
                status_code=422,
            )

        ocr_used = False
        warnings: list[str] = []
        if page_parse_failures:
            warnings.append("pdf_page_extract_partial_failure")

        if low_coverage_pages and self.settings.ocr_enabled:
            ocr_pages = self._ocr_low_coverage_pages(
                payload=request.payload, page_numbers=low_coverage_pages
            )
            successful_ocr_pages: list[int] = []
            for ocr_page in ocr_pages:
                page_idx = ocr_page.page_number - 1
                if ocr_page.text.strip():
                    native_text = extracted[page_idx]
                    ocr_text = sanitize_document_text(ocr_page.text).strip()
                    extracted[page_idx] = self._merge_page_text(native_text, ocr_text)
                    successful_ocr_pages.append(ocr_page.page_number)
                warnings.extend(ocr_page.warnings)
            ocr_used = bool(successful_ocr_pages)
            if ocr_used:
                warnings.append("pdf_ocr_fallback_used")
            elif low_coverage_pages:
                warnings.append("pdf_ocr_no_text_extracted")

        full_text = sanitize_document_text("\n".join(extracted)).strip()
        # The ingestion pipeline chunks and embeds incrementally after extraction.
        # Do not reject an otherwise valid PDF merely because its combined text is
        # larger than the per-extraction safety threshold; retain all page text and
        # expose the condition as a quality warning for the inspector.
        if len(full_text) > self.max_text_chars:
            warnings.append("large_text_processed_in_batches")

        score = min(len(full_text) / 1500.0, 1.0) if full_text else 0.0
        if page_parse_failures:
            score = max(
                0.05,
                (len(reader.pages) - page_parse_failures) / max(len(reader.pages), 1),
            )
        if ocr_used:
            score = max(score, min(len(full_text) / 1200.0, 1.0))

        result = ExtractionResult(
            text=full_text,
            page_count=len(reader.pages),
            extraction_method=self.extraction_method,
            coverage_score=round(score, 4),
            ocr_used=ocr_used,
            warnings=warnings,
        )
        if (
            self.settings.vision_enabled
            and result.coverage_score < self.settings.extraction_low_coverage_threshold
        ):
            return self.vision_extractor.extract_with_primary(request, result)
        return result

    @staticmethod
    def _page_contains_images(page: object) -> bool:
        try:
            images = getattr(page, "images", None)
            return bool(images)
        except Exception:  # noqa: BLE001
            return False

    @staticmethod
    def _merge_page_text(native_text: str, ocr_text: str) -> str:
        """Keep native text while adding OCR-only image text without duplication."""
        if not native_text:
            return ocr_text
        if not ocr_text or ocr_text in native_text:
            return native_text
        if native_text in ocr_text:
            return ocr_text
        return f"{native_text}\n{ocr_text}"

    def _ocr_low_coverage_pages(
        self, *, payload: bytes, page_numbers: list[int]
    ) -> list[OcrPageResult]:
        try:
            rendered_pages = self.pdf_render.render_pdf_pages(
                payload=payload, page_numbers=page_numbers
            )
        except ApiError as exc:
            if exc.code in {"OCR_UNAVAILABLE", "OCR_PAGE_LIMIT_EXCEEDED"}:
                return []
            raise

        images = [item.image_bytes for item in rendered_pages]
        indices = [item.page_number for item in rendered_pages]
        try:
            return self.ocr_service.extract_pdf_page_text(images, page_numbers=indices)
        except ApiError as exc:
            if exc.code in {"OCR_UNAVAILABLE", "OCR_TIMEOUT", "OCR_FAILED"}:
                return []
            raise
