# VPS deployment workflow

## Source and image selection

The manual deployment workflow accepts runs from protected `main` only and has
no dispatch inputs. It records the exact `main` HEAD commit SHA and waits up to
120 minutes for that commit's `CI Passed` check to complete successfully. A
failed check or timeout stops the workflow before image publication. It checks
that the selected commit is still the current `main` head before building, and
checks again after image publication before connecting to the VPS. If `main`
moved during a long build, the workflow stops and requires a fresh run.

Release tags are not required for deployment. When a canonical `vX.Y.Z` tag
points at the selected commit, the images use that version. For an untagged
commit, the workflow uses the highest canonical release tag reachable from the
commit as the base and appends `-main.<sha12>` (for example,
`v1.8.0-main.499c769da616`). If the commit has no earlier canonical release
tag, it falls back to `v0.0.0-main.<sha12>`. These immutable identifiers are
deployment build IDs, not published product releases. The dashboard badge
shows the base release, `main`, and the short commit SHA; images, API readiness,
and the deployment manifest retain the full build ID and full SHA. Release
Please tag and GitHub Release creation and desktop package publication remain
separate from VPS deployment.

GitHub builds, tests, scans, signs, and publishes the API, worker, and frontend
images with the selected main-commit version and SHA. The VPS pulls those
same SHA-tagged images and the Compose file from that commit. Local
uncommitted changes and commits that have not reached `main` are not part of
the deployment. Desktop release publication does not automatically deploy the
VPS; this workflow must be started separately.

The workflow sends a temporary copy of the checked-out Compose file to the
VPS for the deployment. `/opt/averqel/backend/docker-compose.prod.yml` on the
VPS may therefore lag behind the checked-in file. Do not use that on-disk copy
to determine which Compose configuration was used for the most recent
workflow run.

For the `minio` service, `backend/docker-compose.prod.yml` (and local
`backend/docker-compose.yml`) pins `pgsty/silo:RELEASE.2026-10-26T00-00-00Z`
rather than the removed `minio/minio` Docker Hub repository. It preserves the
`/data` mount (`minio_data:/data`), `root` volume ownership,
`server /data --console-address ":9001"` command, and
`http://localhost:9000/minio/health/live` health check, unlike the isolated
test stack's Bitnami-layout `soldevelo/minio` image (`/bitnami/minio/data`, UID
`1001`).

## Readiness, rollback, and cleanup

Compose waits for the API and frontend health checks. The workflow also checks
the running frontend image ID and metadata, API readiness/version and SHA, and
the public frontend deployment manifest at `/dashboard/deployment/<sha>.json`.
That immutable manifest is baked into the frontend image and confirms the
public route serves the expected version and commit. The public `/` route
belongs to the separate landing site and is not used as the Docker app
deployment check. If deployment fails, it attempts to restore the previous
image versions when their metadata is available. Orphan containers and unused
AverQel image tags are removed only after health checks pass. The cleanup is
scoped to AverQel; it does not run Docker system, builder, image, or volume
prune commands and does not remove PostgreSQL, Redis, MinIO, or runtime data
volumes.

Before SSH deployment, the workflow starts the built frontend image in an
isolated container and requires its homepage to return HTTP 2xx through both
the published port and the container's loopback listener. If production
readiness fails, the workflow reports the frontend container state and recent
health-probe status/error before attempting rollback. It reports rollback
health separately; a failed rollback means the previous service was not
restored and requires operator recovery. These checks improve detection and
diagnosis but do not preserve traffic during the fixed-name container swap.

The frontend explicitly sets `HOSTNAME=0.0.0.0`. Next's standalone server uses
that variable as its bind address, while Docker otherwise provides the
container IP. Binding to all interfaces keeps the frontend reachable through
the gateway and through its `127.0.0.1:1030` health probe.

## Availability limitation

The deployment currently updates fixed-name Compose services in place. Docker
Compose replaces the old API and frontend containers before the post-deploy
checks complete. Health checks and rollback improve failure detection and
recovery, but they do not guarantee uninterrupted requests.

The public gateway is managed separately at `/opt/gateway` on the VPS. Its
current Caddy configuration routes to the fixed `averqel-api` and
`averqel-frontend` container names. A no-downtime blue/green deployment needs
an approved gateway switch/drain hook, parallel API/frontend slots, and
backward-compatible database migrations while both API versions run. Do not
describe the current workflow as zero-downtime.
