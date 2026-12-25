# Backend Scripts (`backend/scripts/`)

Operational, runtime entrypoint, testing, seeding, benchmark, and maintenance scripts for the AverQel backend.

## Categories

| Category | Examples |
| --- | --- |
| **Process entrypoints** | `start_api.sh`, `start_worker.sh`, `start_scheduler.sh`, `start_inference.sh` |
| **Testing & quality** | `test-isolated.sh`, `init-test-storage.py`, `test-aevora-quality.sh` |
| **Deployment & env validation** | `deploy_prod.sh`, `validate_deployment_config.sh`, `validate_prod_env.sh`, `harden_env_file.sh`, `release_build_images.sh`, `release_verify.sh` |
| **Backups & restore** | `backup_postgres.sh`, `restore_postgres.sh`, `backup_minio.sh`, `restore_minio.sh`, `backup_prod_config.sh`, `prune_backups.py` |
| **Bootstrap, seeding & backfills** | `bootstrap_averqel.py`, `seed_integrations.py`, `seed_mcp_catalog.py`, `add_avatar_column.py`, `backfill_chunk_metadata.py`, `backfill_query_search_vectors.py` |
| **Local models & HTTPS** | `download_local_onnx_models.py`, `download-local-tts-models.sh`, `smoke_local_onnx.py`, `setup_local_https.sh` |
| **Diagnostics & checks** | `check_assignments.py`, `check_configs.py`, `check_connectors.py`, `check_providers.py`, `smoke_connectors.py`, `monitor_security_snapshot.sh`, `replay_deepspace_trace.py` |
| **Benchmarks & load tests** | `benchmark_deepspace_latency.py`, `benchmark_library_concurrency.py`, `benchmark_ocr_vision.py`, `benchmark_week3_queries.py`, `benchmark_week5_ingestion.py`, `build_week5_benchmark_dataset.py`, `generate_test_dataset.py`, `staging_durable_load.py`, `staging_mock_provider.py` |
| **One-off helpers** | `debug/` |

## Important

- Always run database-backed backend tests via `./backend/scripts/test-isolated.sh`.
- Do not run backup, restore, backfill, or deployment scripts against active environments unless explicitly requested.

## Related docs

- [backend/docs/platform/03-testing.md](../docs/platform/03-testing.md)
- [backend/docs/security/isolated-test-runs.md](../docs/security/isolated-test-runs.md)
