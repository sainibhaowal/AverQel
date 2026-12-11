# Documents Hub previews, versions, comments and AI actions

Read, preview, export, and AI routes operate on a source document only after
the caller passes the document's current access check. The original source
object remains private; browser-visible previews are produced through bounded
authenticated APIs.

## Read and preview path

```mermaid
flowchart TD
  Client[Authenticated user or scoped share link] --> Access[Resolve source and verify access]
  Access --> Kind{Requested representation}
  Kind -->|Text| FullText[Reconstruct stored chunks]
  Kind -->|PDF/Office/image page| Render[Render page from private source]
  Kind -->|CSV/TSV| Table[Read bounded row window]
  Kind -->|Original download| Download[Stream original object]
  Render --> Office{Office format?}
  Office -->|Yes, renderer available| LibreOffice[Convert to PDF then render page]
  Office -->|No| Fallback[Use supported fallback representation]
  FullText --> Result[Authorized response]
  LibreOffice --> Result
  Fallback --> Result
  Table --> Result
  Download --> Result
```

Key read routes include `GET /documents/{id}`, `/full-text`, `/download`,
`/view`, `/pages/{page}`, `/pages/{page}/thumbnail`, and `/csv-page`. Full-text
reconstructs indexed chunks; it is not guaranteed to reproduce original
formatting. CSV/TSV preview enforces row/column and page limits rather than
transmitting the complete dataset. Page rendering reads private bytes only
after authorization and uses configured render/conversion services.

Share-link download and page routes are separate bearer-authorized endpoints.
They validate the link hash/status/expiry and do not inherit an authenticated
user session. See [access and sharing](05-tenant-access-and-sharing.md).

## Immutable document versions

Versions use the filename lineage and parent/version metadata. Version diff
compares stored chunk text. Restore creates a new ingestion version from the
private source object; it does not mutate historical bytes/index records in
place. A restore therefore re-enters upload/ingestion security and processing
rules appropriate to that operation. Verify access, version ownership, and
source availability before queueing restore.

## Grounded document AI actions

`POST /documents/{id}/actions` supports the action types defined in the route
schema (currently summarize, extract, FAQs, and compare where compatible).
Actions use the Query/answer provider stack with the selected document's
authorized evidence, persist status/confidence/citations/trace, and can be read
through `GET /documents/actions/{action_id}`. An action record is not a
permission grant. A model-generated response should remain grounded in its
persisted citations and show failure/partial states accurately.

## Comments and direct sharing

Document comments are tenant/document scoped; parent threads are validated and
mutation is limited to the owning author or permitted role. Direct sharing
creates an explicit same-tenant reader grant. Owner-only rules control grant
and revocation, and repository access reflects the current grant. A comment or
share link must not expose the original bytes beyond the read route's checks.

## Quality and inspection

`GET /documents/{id}/quality` reports persisted extraction method, coverage,
OCR/vision use, warnings, chunk quality and page gaps. `GET /documents/{id}/status`
is the status inspector for source, job, checkpoint and indexing evidence. Do
not replace missing evidence with configured model names or current service
health.

## Source references

- `backend/app/documents/api/documents.py`
- `backend/app/documents/services/pdf_render_service.py`
- `backend/app/documents/models/organization.py`
- `backend/app/documents/repositories/documents.py`
- `frontend/app/dashboard/documents/[id]/DocumentDetailClient.tsx`
- `frontend/components/dashboard/documents/DocumentInspector.tsx`
- [Detailed production route and behavior contract](../library/05-documents-production.md)
