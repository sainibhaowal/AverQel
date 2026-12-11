# Query streaming lifecycle

This document covers the browser-to-backend SSE path for `POST /queries/stream`
and the final answer persistence performed by `QueryService.stream_execute`.
The stream is an event transport for one deterministic retrieval-and-answer
turn; it is not a multi-step agent loop.

## End-to-end sequence

```mermaid
sequenceDiagram
  autonumber
  participant UI as QueryPageClient / useQueryStream
  participant API as FastAPI /queries/stream
  participant QS as QueryService.stream_execute
  participant DB as PostgreSQL and Redis
  participant RET as RetrievalService
  participant LLM as AnswerService / selected chat provider
  UI->>API: POST JSON + auth headers + Accept text/event-stream
  API->>API: Auth, queries:run, tenant, payload and top_k checks
  API->>QS: Start async event generator
  QS->>DB: Resolve/create conversation; persist user message
  QS-->>UI: start, context and dataset status events
  QS->>RET: Retrieve only accessible document evidence
  RET->>DB: Query chunks, vectors, FTS and metadata
  RET-->>QS: Ranked chunks and trace
  QS-->>UI: retrieval/grounding status, citations metadata, trace, meta
  QS->>LLM: Query + conversation context + evidence + citations
  loop Provider stream chunks
    LLM-->>QS: delta, optional thinking and structured blocks
    QS-->>UI: SSE frame
  end
  QS->>DB: Persist assistant message and stream metadata
  QS-->>UI: followups, done, terminal status
  UI->>UI: Parse frames, reduce message state, render answer and sources
```

## Transport behavior

The API authenticates before sending the stream response. It returns
`text/event-stream` with `Cache-Control: no-cache, no-transform`,
`Connection: keep-alive`, and `X-Accel-Buffering: no`. The async generator
checks `request.is_disconnected()` between yielded frames; a disconnect stops
future sends, but does not provide a resumable Query cursor. The React hook
uses `fetchWithAuth`, an `AbortController`, a streaming `TextDecoder`, and the
shared `parseSseFrames` parser. It retries an initial retryable transport
failure once before any event was received. It does not restart a partially
delivered answer.

## Event catalogue

Event shapes are shared between `backend/app/query/schemas/stream_events.py`
and `frontend/app/dashboard/query/_lib/stream-protocol.ts`.

| Event | Meaning |
| --- | --- |
| `start` | Turn/message and conversation IDs, start time, and operation |
| `status` | Named pipeline stage, state, detail, timestamp, optional duration |
| `meta` | Conversation/trace IDs, confidence, query type, source count, selected model/provider metadata |
| `trace` | Retrieval trace summary and counts/timings |
| `citation` | One citation item; the common path emits these after retrieval and before answer tokens |
| `delta` | Append answer text chunk |
| `replace` | Replace accumulated answer with canonical Markdown or structured response |
| `thinking` | Optional provider reasoning channel when requested and supported |
| `table`, `chart`, `diagram` | Typed structured output emitted when the answer contains a recognized block |
| `card`, `files`, `output` | Defined in stream/frontend contracts, but not emitted by the common answer synthesis path |
| `followups` | Suggested next questions |
| `error` | Terminal stream-stage failure code and message |
| `done` | Normal stream completion marker |

Not every successful turn emits every optional event. The canonical message is
persisted with the final text or structured answer, citations, trace,
status history, blocks, files, outputs, and follow-up suggestions. `delta`
frames are incremental UI material; a later `replace` frame supersedes their
accumulated text when present.

## Current stage order

The common new-turn stream emits a start event, conversation-context status,
attached-table check, retrieval status, grounding/trace status, metadata and
trace, synthesis status, citation frames, provider events and follow-ups, then
`done` and terminal completion status. Errors may terminate earlier. Direct
inventory/outline routes and regeneration have specialized stage sequences.
Status detail strings are explanatory UI data; consumers should key behavior
off the event name and stable status code, not exact prose.

## Client state and cancellation

- `useQueryStream` aborts the active fetch when a new stream starts or the user
  cancels.
- `parseSseFrames` handles chunk boundaries and keeps an incomplete frame until
  the next read; final buffered data is flushed when the body closes.
- `query-thread-reducer.ts` applies text, replacement, citations, structured
  blocks, trace, statuses, and completion to the active assistant message.
- A transport error before any event can be retried once. An application
  `error` event is not a transport retry signal.
- On cancellation or network interruption, the server may have persisted the
  user turn but not an assistant result. The UI should show an interrupted
  state and let the user retry/regenerate through the owned conversation APIs.

## Persistence and event completion

`QueryService` accumulates answer text and structured blocks while it yields
frames. After synthesis it computes final text, records completion status,
generates follow-ups, writes the assistant message and metadata, and commits
through the service's transaction helper. A persistence exception is logged;
the stream may still complete, so callers should reload conversation history
if the final assistant message is missing. `done` indicates the stream
generator reached its normal terminal path; the final status event follows in
the current implementation.

## Frontend integration points

- `frontend/app/dashboard/query/_hooks/useQueryStream.ts` — request, decoding,
  one initial retry, cancellation, and transport failures.
- `frontend/app/dashboard/query/_lib/stream-protocol.ts` — event union and SSE
  parser.
- `frontend/app/dashboard/query/_lib/query-thread-reducer.ts` — event to
  message-state transitions.
- `frontend/app/dashboard/query/_components/QueryPageClient.tsx` and
  `AssistantMessage.tsx` — submit and render integration.

## Change checklist

When adding or changing an event, update the backend Pydantic payload, stream
producer, frontend TypeScript union, parser/reducer, UI, and both backend and
frontend tests. Preserve structured output validation and never stream secrets,
provider credentials, or unauthorized source content.
