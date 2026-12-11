# Documents Hub tenant access and sharing

Every document operation derives tenant and user identity from `AuthContext`.
Tenant row-level security and per-document accessibility are separate layers:
both must remain enforced for reads, previews, downloads, Query citations,
organization changes, sharing, and deletion.

## Access-resolution map

```mermaid
flowchart TD
  Request[Authenticated request] --> Tenant[Validate request tenant equals AuthContext tenant]
  Tenant --> Role[Check route permission / role]
  Role --> RLS[Set DB role and tenant RLS context]
  RLS --> Scope[DocumentsRepository accessible IDs]
  Scope --> Owner[Uploaded-by-user ownership]
  Scope --> Coll[Accessible collection grants]
  Scope --> Share[Active direct document shares]
  Owner --> Filter[Exclude deleted; apply quarantine policy]
  Coll --> Filter
  Share --> Filter
  Filter --> Route[Read/preview/download/query operation]
  Route --> Recheck[Route-specific resource and operation authorization]
```

The exact accessible-source policy is implemented in
`DocumentsRepository`; do not recreate it in frontend filters or rely on
`tenant_id` supplied by a caller. RLS context is established in the request or
worker session. Cross-tenant IDs should fail with generic not-found/denial
responses that do not confirm another tenant's resource exists.

## Access types

| Access path | What it grants | Important boundary |
| --- | --- | --- |
| Uploader/owner | Normal document operations permitted by route | User must still hold the route permission |
| Collection membership | Access to documents within the collection under member role | Membership/collection role is checked per operation |
| Direct document share | Read access for an active same-tenant recipient | Owner controls grant and revocation; grant does not transfer ownership |
| Share link | Limited bearer access to one document and allowed read/preview operations | Store only a one-way digest; enforce expiry and revocation; the link is not a user session |
| Platform admin | Only explicit operations protected by administrative permissions | Do not treat platform role as an implicit tenant bypass |

Collection CRUD and document sharing routes have route-specific requirements.
The UI role labels are explanatory only; backend permission dependencies and
service-level ownership checks are authoritative.

## Share-link handling

Share-link creation validates document ownership/access and stores a hash, not
the raw bearer token. The raw token is returned at creation according to the
API contract. Resolve, download, and page-render routes use the bearer proof
for that link and enforce link expiry, revocation, and resource state. Never
log link tokens or include them in analytics. A share link is not equivalent to
a direct user grant and must not broaden Query's user-scoped document access.

## Collection chat security distinction

Collections include document membership and a separate collaboration chat.
That chat has device registration, blocking, reports, moderation, push
notifications, optional sealed-chat mode, and a security epoch. The presence of
client-side encryption or optional sealed mode does not justify a blanket
“zero-knowledge” or “server-blind end-to-end encryption” claim. Use the custody
and threat model in
[`../library/10-collection-chat-encryption.md`](../library/10-collection-chat-encryption.md)
and the beta boundary in
[`../library/11-collection-chat.md`](../library/11-collection-chat.md).

## Query and preview integration

Query retrieves only IDs returned by the accessible-document repository and
rechecks scope before search. Citation previews call the authenticated
Documents Hub routes; a citation's document ID is not a capability. CSV/TSV
row preview is bounded and returns private/no-store responses. Share-link page
preview is explicitly bearer-authorized and separate from authenticated
user-specific preview.

## Security review checklist

- Change tenant comparisons, database context, RLS policy, and repository
  scoping as one reviewed boundary.
- Test owner, collection member, direct-share recipient, revoked/expired link,
  inaccessible user, and cross-tenant access.
- Avoid distinct error text that reveals foreign document existence.
- Keep private storage keys inaccessible from public routes.
- Encrypt webhook/connector secrets and avoid logging credentials or bearer
  share tokens.
- Verify revocation takes effect on every read path, including Query and
  previews.

## Source references

- `backend/app/documents/repositories/documents.py`
- `backend/app/documents/api/documents.py`
- `backend/app/documents/api/collections.py`
- `backend/app/documents/api/collection_security.py`
- `backend/app/auth/rbac.py`
- `backend/app/platform/database/session.py`
- [Documents Hub workflow contract](../library/07-documents-hub-workflows.md)
