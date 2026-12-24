# observability - Health, metrics, telemetry, quality, and vitals

## Purpose
Owns operational observability endpoints and services: liveness/readiness health checks, Prometheus
metrics, OpenTelemetry instrumentation, quality checks, and system vitals (split out from `app/system/`).

## Layout
```
observability/
├── __init__.py
├── api/
│   ├── __init__.py
│   ├── health.py            Health/readiness routes
│   └── metrics.py           Metrics endpoints and summary stream
├── schemas/
│   ├── __init__.py
│   └── metrics_summary.py   Pydantic schemas for metrics summaries
└── services/
    ├── __init__.py
    ├── metrics_service.py   Prometheus/runtime metrics helpers
    ├── otel.py              OpenTelemetry setup and SQLAlchemy instrumentation
    ├── quality_service.py   Quality evaluation helpers
    └── vitals_service.py    System/provider vitals service
```

## Public API / entry points
Registered in `app/main.py`:
- `health.router` and `metrics.router` under `settings.api_prefix`
- `configure_telemetry`, `instrument_sqlalchemy`, `telemetry_span` from `app.observability.services.otel`

## Data models
None.

## Background jobs / workers
None.

## Dependencies
- Core/infra: `app.core`, `app.infra.database`.

## Security & tenancy notes
- Metrics auth controls preserved from `app/system/` (`test_metrics_capabilities_auth.py`).

## Tests
- `backend/tests/unit/test_runtime_metrics_store.py`
- `backend/tests/unit/test_metrics_summary_stream.py`
- `backend/tests/security/test_metrics_capabilities_auth.py`

## Related docs
- [backend/docs/architecture/app-layout.md](../../docs/architecture/app-layout.md)
- [backend/docs/platform/01-api-reliability.md](../../docs/platform/01-api-reliability.md)
