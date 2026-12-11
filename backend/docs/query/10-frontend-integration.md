# Query frontend integration

This guide documents how the Query browser surface submits a turn, consumes
SSE, updates its message model, and renders the answer. The browser does not
perform retrieval or decide document authorization; the backend remains
authoritative for both.

## Browser request and state flow

```mermaid
sequenceDiagram
  participant User
  participant Page as QueryPageClient
  participant Hook as useQueryStream
  participant API as POST /queries/stream
  participant Parser as parseSseFrames
  participant Reducer as queryThreadReducer
  participant View as AssistantMessage and renderers
  User->>Page: Submit question and selected document IDs
  Page->>Page: Validate UI limits and prepare request
  Page->>Hook: Start one active turn
  Hook->>API: Authenticated fetch + AbortController
  API-->>Hook: text/event-stream frames
  Hook->>Parser: Decode byte chunks and frame boundaries
  Parser-->>Hook: Typed QueryStreamEvent values
  Hook->>Reducer: Dispatch each event
  Reducer-->>View: Update assistant message state
  View-->>User: Render status, answer, citations and blocks
  User->>Hook: Cancel or navigate away
  Hook->>API: Abort active request
```

## Ownership and main modules

| Responsibility | Frontend source |
| --- | --- |
| Route and page composition | `frontend/app/dashboard/query/page.tsx`, `_components/QueryPageClient.tsx` |
| Composer, attachments, options and pending queue | `_components/QueryComposer.tsx`, `_lib/query-uploads.ts`, `_lib/query-limits.ts` |
| Authenticated stream lifecycle, retry and cancellation | `_hooks/useQueryStream.ts` |
| SSE frame parser and event TypeScript union | `_lib/stream-protocol.ts` |
| Normalized message/thread state | `_lib/query-thread-reducer.ts` |
| Turn history, send/edit/regenerate integration | `_components/QueryPageClient.tsx`, `_components/MessageThread.tsx` |
| Answer, status, citation and trace rendering | `_components/AssistantMessage.tsx`, `StatusHistoryPanel.tsx`, `ThinkingPanel.tsx` |
| Markdown and structured visualization rendering | `_components/MarkdownRenderer.tsx`, `StructuredBlockRenderer.tsx`, `TableBlock.tsx`, `ChartBlock.tsx`, `CardBlock.tsx`, `DiagramBlock.tsx`, `GraphBlock.tsx` |
| Source preview | `frontend/components/query/PDFPreviewModal.tsx`, authenticated Documents Hub routes |

Paths beginning with `_` in the table are relative to
`frontend/app/dashboard/query/` unless the complete `frontend/` path is shown.
The longer-lived UI surface contract is
[`frontend/app/dashboard/query/README.md`](../../../frontend/app/dashboard/query/README.md).

## Request composition and client-only queue

`QueryPageClient` owns page state and uses `queryThreadReducer` for message
state. It carries the selected conversation, search mode, optional document or
collection scope, thinking preference, and attachment IDs into the existing
Query API contract. Attached documents are references to Documents Hub records;
the browser's selection is not evidence that the caller has access. The API
rechecks tenant, user, indexed state, and document permissions.

When a turn is active, subsequent composer submissions are held in a bounded
in-memory queue and sent sequentially. The queue is page state, not durable
server storage. Conversation changes clear or re-scope the queue according to
the page logic; refresh loses pending prompts. A failed prompt remains visible
for explicit retry. The upload tracker is a separate browser-store used to
show file ingestion progress across Query and Documents Hub views in the same
tab.

The Query page uses provider assignment APIs for model selection. Selected
answer provider/model metadata is resolved on the server and reported to the
client; the browser never receives provider credentials.

## SSE parser and reducer contract

`useQueryStream` reads the response body as a byte stream, decodes UTF-8 while
preserving partial code points, and passes buffered text to `parseSseFrames`.
The parser tolerates frames split across network chunks and flushes its final
buffer when the response closes. The hook retries one retryable transport
failure only before receiving the first application event. It does not replay
a partial answer. `AbortController` cancellation stops the browser request;
it cannot roll back a user message already committed by the backend.

The reducer applies events by the active message/conversation identity:

| Event | UI state effect |
| --- | --- |
| `start` | Create or identify the assistant turn and active version |
| `status` | Append/update pipeline stage history |
| `meta`, `trace` | Attach confidence, trace, model summary, and source counts |
| `citation` | Add an authorized source reference for citation rendering |
| `delta` | Append streamed Markdown text |
| `replace` | Replace accumulated text with canonical final/structured content |
| `thinking` | Append optional reasoning text when enabled and supported |
| `table`, `chart`, `diagram` | Merge typed structured output blocks |
| `followups` | Replace suggested next questions |
| `done`, `error` | Mark the turn complete or failed |

The backend event contract and frontend union must evolve together. Frontend
interfaces may contain compatibility or future-shaped variants; only backend
producers documented in [the streaming lifecycle](03-streaming-lifecycle.md)
are authoritative for events emitted today.

## Rendering, citations and history replay

The finalized assistant text is rendered through the Markdown path. The UI
avoids rendering the same table/chart/diagram twice when it is already present
in canonical Markdown. Citation selection opens a protected preview through
Documents Hub APIs; browser links do not bypass authentication or resource
checks. Conversation history reload reconstructs the same visible message
surfaces from persisted content and metadata rather than replaying old SSE.

The existing Query UI README documents advanced visual editing and export
behavior shared with other workspaces. Query backend changes must not
accidentally import DeepSpace chat transport, history ownership, or tool
registry behavior into this surface.

## Frontend change and verification map

| Change | Relevant frontend tests |
| --- | --- |
| SSE frame parser and event mapping | `frontend/tests/unit/features/query/query-stream-protocol.test.ts` |
| Reducer, completion, citations and blocks | `frontend/tests/unit/features/query/query-thread-reducer.test.ts` |
| Stream hook retry, abort and error handling | `frontend/tests/unit/features/query/query-stream-hook.test.tsx` |
| Page submission and live stream integration | `frontend/tests/unit/features/query/query-page-streaming.test.tsx`, `query-page-composer-flow.test.tsx` |
| Markdown/visual output | `frontend/tests/unit/features/query/query-markdown-streaming-mode.test.tsx`, `query-rich-block-order.test.tsx`, visual renderer suites |

Run tests using repository frontend instructions and an isolated browser target
for browser E2E. Do not target a signed-in user's active workspace as a test
environment. For backend and frontend contract checks, see
[`08-testing-and-evaluation.md`](08-testing-and-evaluation.md).
