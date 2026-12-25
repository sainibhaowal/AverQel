# Backend Monitoring (`backend/monitoring/`)

Observability configuration files used by AverQel's telemetry and alerting stack.

## Layout

| Path | Purpose |
| --- | --- |
| `otel-collector-config.yaml` | OpenTelemetry Collector pipeline configuration |
| `prometheus/deepspace-alerts.yml` | Prometheus alerting rules for DeepSpace runtime and queues |

## Notes

- Referenced by `docker-compose.yml`, `docker-compose.prod.yml`, and deployment scripts.
- Application-level telemetry, metrics, and tracing code lives in [`backend/app/observability/`](../app/observability/README.md).

## Related docs

- [backend/app/observability/README.md](../app/observability/README.md)
- [backend/docs/architecture/app-layout.md](../docs/architecture/app-layout.md)
