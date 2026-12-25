# `frontend/features/documents/`

Feature module for Documents Hub shared components, status polling, and detail-view types/helpers.

| Path | Responsibility |
| --- | --- |
| `components/QueryUploadActivity.tsx` | Surfaces active Grounded Query uploads inside the Documents Hub |
| `lib/status-polling.ts` | Status polling and stale-event reconciliation helpers |
| `detail/types.ts` | Document metadata, versions, chunks, status, quality, classification, and comment types |
| `detail/helpers.ts` | `CHUNK_PAGE_SIZE`, note HTML escaping, mention extraction, and API error message helper |
| `index.ts` | Public feature barrel export |

Route entries: [`../../app/dashboard/documents/`](../../app/dashboard/documents/page.tsx).
API client: [`../../lib/api/documents.ts`](../../lib/api/documents.ts).
