# 08. Ingestion recovery, security, and observability

This document describes the durable operational contract behind Documents Hub
processing. It is intentionally separate from the UI capability catalog so
operators can diagnose a stalled or failed document without guessing.

## State model

The authoritative document status is persisted in PostgreSQL. Worker progress
is represented by the document status, ingestion job, stage progress,
checkpoint, attempt count, last error code/message, and terminal timestamps.
The frontend may receive faster SSE updates, but a REST refresh always wins
after reconnect or a missed event.

Typical stages are:

```text
queued -> security_scan -> downloading -> parsing -> chunking -> embedding -> indexed
                         \-> quarantined
                         \-> failed/dead_lettered
```

The exact stage names are backend-owned. Clients must treat unknown stages as
non-terminal and display the server-provided message rather than inventing a
healthy state.

## Recovery contract

1. A worker writes a checkpoint only after the stage's durable output is safe.
2. A retry increments the attempt count and preserves the prior error.
3. A resume starts at `recovery_stage` or the next incomplete unit, not at
   upload.
4. A repeated failure becomes terminal/dead-lettered according to configured
   attempt limits.
5. Authorized users can resume one document or use bulk retry/resume.
6. Every action remains tenant-scoped and idempotency-aware.

## Worker isolation and resource bounds

The light ingestion worker consumes only `ingestion_light`. PDF, image, and
Office extraction jobs consume `ingestion_heavy` and run in the separate
`ingestion-heavy-worker` container. The two workers each default to one task at
a time. Compose also applies container limits: light work defaults to 1 GiB
and 1 CPU; heavy work defaults to 4 GiB, 2 CPUs, and 256 processes. Tune these
limits in the deployment environment file to match host capacity while leaving
resources for the API, database, Redis, and other services. These are upper
bounds, not reserved capacity, and shared database or storage pressure still
needs monitoring.

If a heavy worker reaches its memory limit, the worker may be terminated. A
checkpointed embedding job remains resumable from its last committed batch;
work that failed before a durable checkpoint may need an operator retry. Keep
the existing checkpoint/recovery path available and inspect the worker logs,
last error, attempt count, and checkpoint before repeating a large extraction.
Do not increase worker concurrency as the first response to a queue backlog;
check host headroom and processing latency first.

The recovery UI must show the reason, last checkpoint, remaining work, and a
clear action. “Processing” must never be shown when the API reports a terminal
failure or an unavailable recovery checkpoint.

## Security scan behavior

Uploads are scanned before they become available for normal retrieval. Scan
receipts contain the result, scanner metadata, and timestamp without storing
the file contents in logs. If ClamAV is unavailable, the configured policy
determines whether the document is quarantined or the upload fails; the system
must not silently mark an unscanned file healthy.

The security boundary includes:

- authenticated tenant and user context;
- tenant-scoped database queries and object-storage keys;
- encrypted provider/webhook secrets;
- path-safe filenames and bounded upload size;
- no prompt, file body, token, or bearer share token in logs;
- explicit authorization for download, preview, sharing, comments, and bulk
  operations.

## Quality and page diagnostics

The quality report exposes extraction method, coverage score, OCR/vision usage,
warning codes, total chunks, low-quality chunks, detected page numbers, and
missing pages. These are observations, not invented confidence claims. A low
score or fallback warning remains visible after embedding and indexing.

Operators should inspect, in order:

1. security result and quarantine reason;
2. extraction method and warning codes;
3. OCR confidence/page coverage;
4. chunk count and low-quality chunks;
5. embedding/indexing terminal state;
6. provider, queue, and storage health.

## Observability

`GET /api/v1/documents/ops/observability` returns tenant-safe aggregate counts
for status, active jobs, failures, quarantine, indexed documents, total
documents, and storage bytes. `GET /api/v1/documents/duplicates` returns
duplicate-group information without exposing another tenant's content.

The global JSON admin metrics endpoint and its live SSE stream are restricted
to allowlisted platform administrators. API and instrumented worker processes
write service-wide counters to Redis; snapshots identify their tracking start
time and whether all observed writes succeeded. A missing Redis counter or
invalid stored value is unavailable, not zero. The database-operation total
covers explicitly instrumented repository operations rather than every SQL
statement. Totals are cumulative and reset if the Redis metrics hash is lost or
cleared. The authenticated summary and live stream use interactive request
priority so operators can still inspect telemetry during system pressure; the
raw Prometheus endpoint is excluded from the middleware's global rate limiter
and is unauthenticated inside the API process. Deployment routing must keep it
internal: the production Caddy gateway returns 403 for the public metrics
route and the API port is only exposed on the Docker network. Development binds
the API port to loopback.
Metrics may contain low-cardinality operational labels, but must not contain
prompts, answers, extracted text, filenames, secrets, or raw provider
reasoning.

## Operational checklist

- Confirm `alembic current` is at `20261009_0001` or later.
- Confirm API, worker, ingestion-worker, maintenance-worker, and scheduler
  use the same release and environment configuration.
- Confirm `ingestion-worker` consumes `ingestion_light` and
  `ingestion-heavy-worker` consumes `ingestion_heavy`; review both containers'
  CPU and memory limits before scaling heavy-job concurrency.
- Check `/api/v1/health/live` and `/api/v1/health/ready`.
- Inspect failed/dead-lettered jobs and recovery checkpoints.
- Confirm ClamAV, PostgreSQL, Redis, and object storage are reachable.
- Check queue depth, failure rate, processing latency, and storage quota.
- Re-run the affected document with resume/retry before deleting it.
- Preserve the document ID, trace ID, error code, and checkpoint time for
  support; never copy file contents or credentials into an incident ticket.
