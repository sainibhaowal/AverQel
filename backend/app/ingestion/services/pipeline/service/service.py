"""Core IngestionService class composing split mixins."""

from __future__ import annotations

from app.ingestion.services.pipeline.service.constants import (
    ChunkingService,
    ChunksRepository,
    DocumentsRepository,
    EmbeddingService,
    ExtractorRouter,
    IdempotencyKeysRepository,
    IdempotencyService,
    IngestionJobsRepository,
    MalwareScanService,
    ParserService,
    Session,
    Settings,
    StorageQuotaService,
    StorageService,
    cast,
    redis,
    timedelta,
)
from app.ingestion.services.pipeline.service.processing import ProcessingMixin
from app.ingestion.services.pipeline.service.status_and_recovery import StatusAndRecoveryMixin
from app.ingestion.services.pipeline.service.upload import UploadMixin


class IngestionService(
    UploadMixin,
    ProcessingMixin,
    StatusAndRecoveryMixin,
):
    STALE_QUEUE_RECOVERY_AFTER = timedelta(minutes=2)
    _TEXT_LIKE_EXTENSIONS = frozenset({".txt", ".md"})
    _CODE_LIKE_EXTENSIONS = frozenset(
        {
            ".py",
            ".js",
            ".ts",
            ".java",
            ".go",
            ".rs",
            ".c",
            ".cpp",
            ".cs",
            ".php",
            ".rb",
            ".swift",
            ".kt",
            ".scala",
            ".sql",
            ".yaml",
            ".yml",
            ".json",
            ".xml",
            ".html",
            ".css",
            ".sh",
            ".toml",
            ".ini",
            ".cfg",
            ".log",
            ".csv",
            ".tsv",
            ".ipynb",
        }
    )
    _IMAGE_EXTENSIONS = frozenset(
        {".png", ".jpg", ".jpeg", ".tiff", ".tif", ".webp", ".bmp", ".gif"}
    )
    _OOXML_EXTENSIONS = frozenset({".docx", ".pptx", ".xlsx"})
    _OOXML_EXTENSION_MIME_TYPES = {
        ".docx": frozenset(
            {"application/vnd.openxmlformats-officedocument.wordprocessingml.document"}
        ),
        ".pptx": frozenset(
            {"application/vnd.openxmlformats-officedocument.presentationml.presentation"}
        ),
        ".xlsx": frozenset({"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}),
    }
    _LEGACY_OFFICE_EXTENSIONS = frozenset({".doc", ".ppt", ".xls"})
    _DOWNLOAD_TEXT_FALLBACK_EXTENSIONS = frozenset(
        {".pages", ".numbers", ".key", ".wps", ".dps", ".et"}
    )
    _ZIP_MIME_TYPES = frozenset(
        {"application/zip", "application/x-zip-compressed", "application/octet-stream"}
    )
    _GENERIC_BINARY_MIME_TYPES = frozenset(
        {
            "application/octet-stream",
            "application/x-empty",
            "application/x-ole-storage",
            "application/vnd.ms-office",
            "application/CDFV2",
            "application/x-cdf",
            "application/x-composite-document-file",
        }
    )
    _STAGE_PROGRESS_RANGES: dict[str, tuple[int, int]] = {
        "queued": (0, 5),
        "downloading": (5, 10),
        "parsing": (10, 30),
        "chunking": (30, 60),
        "embedding": (60, 95),
        "indexed": (95, 100),
        "completed": (95, 100),
        "failed": (0, 0),
        "dead_lettered": (0, 0),
    }

    def __init__(
        self,
        db: Session,
        settings: Settings,
        *,
        storage_service: StorageService | None = None,
        malware_scan_service: MalwareScanService | None = None,
        parser_service: ParserService | None = None,
        extractor_router: ExtractorRouter | None = None,
        chunking_service: ChunkingService | None = None,
        embedding_service: EmbeddingService | None = None,
    ) -> None:
        self.db = db
        self.settings = settings
        self.documents = DocumentsRepository(db)
        self.jobs = IngestionJobsRepository(db)
        self.chunks = ChunksRepository(db)
        self.idempotency = IdempotencyService(IdempotencyKeysRepository(db))
        self.storage = storage_service or StorageService(settings)
        self.storage_quota = StorageQuotaService(db)
        self.malware = malware_scan_service or MalwareScanService(settings)
        self.parser = parser_service or ParserService()
        self.extractor_router = extractor_router or ExtractorRouter(settings=settings)
        self.chunking = chunking_service or ChunkingService()
        self.embedding = embedding_service or EmbeddingService(settings, db=db)
        self.redis = cast(redis.Redis, redis.from_url(settings.redis_url))  # type: ignore[no-untyped-call]
