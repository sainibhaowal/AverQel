from __future__ import annotations

import json
import os
import socket
import threading
import time
from io import BytesIO
from pathlib import Path
from typing import Any

import httpx
import pytest
import uvicorn
from PIL import Image, ImageDraw
from sqlalchemy import text

from app.core.ids import generate_uuid7_with_fallback
from app.documents.models.chunk_embedding import ChunkEmbedding
from app.documents.models.document import Document
from app.documents.models.document_chunk import DocumentChunk
from app.documents.repositories.chunks import ChunksRepository
from app.infra.database.session import get_session_factory, set_db_tenant_context
from app.ingestion.services.pipeline.embedding_service import EmbeddingService
from app.ingestion.services.vision.ocr_service import OcrService
from app.providers.models.config import ProviderConfig
from app.providers.services.core import registry as provider_registry
from app.providers.services.management.selection_service import ProviderSelectionService
from app.query.services.orchestration.service import QueryService
from app.query.services.orchestration.trace_service import TraceCollector
from app.query.services.retrieval.retrieval_service import RetrievalService

pytestmark = [
    pytest.mark.db,
    pytest.mark.skipif(
        os.environ.get("AKS_RUN_CPU_MODEL_E2E") != "1",
        reason="set AKS_RUN_CPU_MODEL_E2E=1 to run real local ONNX weights end to end",
    ),
]


def _free_local_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _start_inference_server(*, models_root: Path, port: int, monkeypatch: Any):
    from app.inference import main as inference_main

    monkeypatch.setattr(inference_main.settings, "local_models_root", str(models_root))
    monkeypatch.setattr(
        inference_main.settings,
        "ocr_model_root",
        str(models_root / "ocr" / "rapidocr-ppocrv5"),
    )
    monkeypatch.setattr(inference_main.settings, "local_model_warmup_enabled", False)
    # Bound CPU load on developers' hosts while verifying actual ONNX models.
    monkeypatch.setattr(
        inference_main,
        "runtime",
        inference_main.LocalInferenceRuntime(
            inference_main.settings,
            intra_op_num_threads=2,
        ),
    )
    server = uvicorn.Server(
        uvicorn.Config(
            inference_main.app,
            host="0.0.0.0",
            port=port,
            log_level="error",
            lifespan="on",
        )
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{port}"
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if not thread.is_alive():
            raise RuntimeError("isolated local inference server exited during startup")
        try:
            if httpx.get(f"{base_url}/health/live", timeout=0.5).status_code == 200:
                return server, thread, base_url
        except httpx.HTTPError:
            time.sleep(0.1)
    server.should_exit = True
    thread.join(timeout=5)
    raise RuntimeError("isolated local inference server did not become ready")


def _synthetic_scan_image() -> bytes:
    image = Image.new("RGB", (900, 180), "white")
    ImageDraw.Draw(image).text((24, 55), "Referenznummer AB-2048", fill="black")
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def test_cpu_onnx_index_and_query_path(seed_user, settings, monkeypatch, record_property) -> None:
    """Exercise OCR, model-backed indexing, PostgreSQL, Query retrieval, and citations."""
    seeded = seed_user(
        "CPU Model E2E Tenant",
        "cpu-model-e2e@example.com",
        "StrongPass!1234",
        ("reader",),
    )
    backend_root = Path(__file__).resolve().parents[2]
    models_root = backend_root / "models"
    required_assets = (
        models_root / "embeddings/granite-embedding-97m-multilingual-r2/model.onnx",
        models_root / "embeddings/Qwen3-Embedding-0.6B/model_quantized.onnx",
        models_root / "rerankers/Qwen3-Reranker-0.6B/model_q4.onnx",
        models_root / "ocr/rapidocr-ppocrv5/det/ch_PP-OCRv5_det_mobile.onnx",
    )
    missing_assets = [asset.name for asset in required_assets if not asset.is_file()]
    if missing_assets:
        pytest.skip(f"CPU model assets are unavailable: {', '.join(missing_assets)}")

    port = _free_local_port()
    provider_base_url = f"http://127.0.0.1:{port}"
    monkeypatch.setenv("NO_PROXY", "localhost,127.0.0.1")
    monkeypatch.setenv("no_proxy", "localhost,127.0.0.1")
    for proxy_var in (
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "ALL_PROXY",
        "http_proxy",
        "https_proxy",
        "all_proxy",
    ):
        monkeypatch.delenv(proxy_var, raising=False)
    # Query normally rewrites loopback provider URLs inside Docker so the
    # backend can reach a model server on the host. This test server runs in
    # the same disposable test container, so keep its provider URL on loopback.
    monkeypatch.setattr(
        ProviderSelectionService,
        "_dockerize_url",
        lambda _self, url: url,
    )
    monkeypatch.setattr(provider_registry, "resolve_provider_base_url", lambda url, **_kwargs: url)
    inference_server, inference_thread, inference_url = _start_inference_server(
        models_root=models_root,
        port=port,
        monkeypatch=monkeypatch,
    )
    try:
        for field, value in {
            "embedding_provider": "sentence-transformers",
            "embedding_dimension": 384,
            "embedding_batch_size": 4,
            "embedding_timeout_seconds": 60,
            "reranking_enabled": True,
            "reranking_provider": "sentence-transformers",
            "reranking_model": "Qwen/Qwen3-Reranker-0.6B",
            "reranking_timeout_seconds": 60,
            "local_inference_base_url": inference_url,
            "local_inference_timeout_seconds": 60,
            "ocr_enabled": True,
            "ocr_model_root": str(models_root / "ocr" / "rapidocr-ppocrv5"),
            "ocr_languages": ["de"],
        }.items():
            monkeypatch.setattr(settings, field, value)

        image_bytes = _synthetic_scan_image()
        ocr_result = OcrService(settings).extract_image_text(image_bytes, "scan.png")
        assert "AB-2048" in ocr_result.text

        session = get_session_factory()()
        try:
            session.execute(text("SET ROLE aks_app"))
            set_db_tenant_context(session, seeded.tenant_id)
            provider = ProviderConfig(
                id=generate_uuid7_with_fallback(),
                tenant_id=seeded.tenant_id,
                workspace_id=None,
                owner_user_id=seeded.user_id,
                visibility_scope="user",
                provider_type="sentence-transformers",
                display_name="Isolated CPU ONNX provider",
                api_base_url=provider_base_url,
                auth_mode="local_no_key",
                enabled=True,
                is_local=True,
                supports_chat=False,
                supports_embeddings=True,
                supports_reranking=True,
                supports_model_listing=False,
                supports_model_install=False,
                default_chat_model=None,
                default_embedding_model="ibm-granite/granite-embedding-97m-multilingual-r2",
                default_reranker_model="Qwen/Qwen3-Reranker-0.6B",
                timeout_seconds=60,
                priority=1,
                metadata_json={},
            )
            session.add(provider)
            document_id = generate_uuid7_with_fallback()
            session.add(
                Document(
                    id=document_id,
                    tenant_id=seeded.tenant_id,
                    uploaded_by_user_id=seeded.user_id,
                    filename="synthetic-scan.png",
                    content_type="image/png",
                    size_bytes=len(image_bytes),
                    sha256_hash="c" * 64,
                    storage_bucket="cpu-model-e2e",
                    storage_object_key="synthetic-scan.png",
                    status="indexed",
                    processing_progress=100,
                    extraction_method="rapidocr-onnxruntime",
                    extraction_ocr_used=True,
                    extraction_coverage_score=1.0,
                    language="de",
                )
            )
            session.flush()
            chunk = DocumentChunk(
                id=generate_uuid7_with_fallback(),
                tenant_id=seeded.tenant_id,
                document_id=document_id,
                chunk_index=0,
                content=ocr_result.text,
                char_start=0,
                char_end=len(ocr_result.text),
                chunk_metadata={"mode": "ocr"},
            )
            chunks = ChunksRepository(session)
            chunks.replace_document_chunks(
                tenant_id=seeded.tenant_id,
                document_id=document_id,
                chunks=[chunk],
            )

            results_by_model = {}
            for model_name in (
                "ibm-granite/granite-embedding-97m-multilingual-r2",
                "Qwen/Qwen3-Embedding-0.6B",
            ):
                monkeypatch.setattr(settings, "embedding_model", model_name)
                provider.default_embedding_model = model_name
                set_db_tenant_context(session, seeded.tenant_id)
                session.flush()
                started = time.perf_counter()
                passage_vector = EmbeddingService(settings, db=session).embed_many(
                    [ocr_result.text],
                    tenant_id=seeded.tenant_id,
                    actor_user_id=seeded.user_id,
                    input_type="passage",
                )[0]
                chunks.replace_chunk_embeddings(
                    tenant_id=seeded.tenant_id,
                    document_id=document_id,
                    embeddings=[
                        ChunkEmbedding(
                            id=generate_uuid7_with_fallback(),
                            tenant_id=seeded.tenant_id,
                            document_id=document_id,
                            chunk_id=chunk.id,
                            embedding=passage_vector,
                            provider="sentence-transformers",
                            model=model_name,
                        )
                    ],
                )
                session.commit()

                trace = TraceCollector()
                retrieved = RetrievalService(session, settings).retrieve(
                    tenant_id=seeded.tenant_id,
                    user_id=seeded.user_id,
                    query="Welche Referenznummer steht auf dem gescannten Formular?",
                    top_k=5,
                    document_ids=[document_id],
                    created_at_from=None,
                    created_at_to=None,
                    source_types=None,
                    min_extraction_coverage=None,
                    max_extraction_coverage=None,
                    search_mode="hybrid",
                    trace=trace,
                )
                elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
                citations = QueryService(session, settings)._build_citation_dicts(retrieved)
                assert retrieved and "AB-2048" in retrieved[0].content
                assert citations and citations[0]["document_id"] == str(document_id)
                assert trace.metadata.get("reranking_applied") is True
                results_by_model[model_name] = {
                    "retrieved_chunks": len(retrieved),
                    "citations": len(citations),
                    "reranked": trace.metadata.get("reranking_applied"),
                    "latency_ms": elapsed_ms,
                }

            benchmark_evidence = {
                "ocr_engine": ocr_result.engine,
                "ocr_confidence": ocr_result.confidence,
                "results_by_embedding_model": results_by_model,
                "inference_server": "isolated loopback process",
            }
            record_property("cpu_model_query_e2e", json.dumps(benchmark_evidence))
            print(f"CPU_MODEL_QUERY_E2E {json.dumps(benchmark_evidence)}", flush=True)
        finally:
            session.rollback()
            session.close()
    finally:
        inference_server.should_exit = True
        inference_thread.join(timeout=10)
        if inference_thread.is_alive():
            raise RuntimeError("isolated local inference server did not stop")
