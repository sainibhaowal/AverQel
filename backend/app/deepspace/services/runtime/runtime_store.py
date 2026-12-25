from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.deepspace.models.chat.conversation import Conversation
from app.deepspace.models.chat.message import Message
from app.deepspace.models.runtime.agent_runtime import DeepSpaceAgentRun, DeepSpaceAgentStep
from app.storage.services.storage_lifecycle import StorageLifecycleService
from app.storage.services.storage_quota import StorageQuotaService, ensure_capacity_if_supported

DEFAULT_RETAINED_STEPS = 10_000
ACTIVE_RUN_STATUSES = {"running", "awaiting_user", "awaiting_approval", "cancelling"}
WORKER_RUN_STATUSES = {"running", "cancelling"}
DEFAULT_RUN_STALE_AFTER = timedelta(minutes=30)


@dataclass(frozen=True)
class UserQuestionClaim:
    """Result of claiming a durable clarification exactly once."""

    run: DeepSpaceAgentRun
    pending: dict[str, object]
    claimed: bool


class DeepSpaceRuntimeStore:
    """Persistence and cancellation boundary for DeepSpace runs."""

    def __init__(self, db: Session, *, retained_steps: int = DEFAULT_RETAINED_STEPS) -> None:
        self.db = db
        self.retained_steps = max(100, min(int(retained_steps), DEFAULT_RETAINED_STEPS))

    def create_run(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        assistant_message_id: uuid.UUID,
        checkpoint: dict[str, object] | None = None,
    ) -> DeepSpaceAgentRun:
        run = DeepSpaceAgentRun(
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            assistant_message_id=assistant_message_id,
            status="running",
            checkpoint=dict(checkpoint or {}),
            heartbeat_at=datetime.now(UTC),
        )
        ensure_capacity_if_supported(
            self.db,
            tenant_id=tenant_id,
            user_id=user_id,
            additional_bytes=StorageQuotaService.estimate_bytes(run.checkpoint),
        )
        self.db.add(run)
        self.db.flush()
        StorageLifecycleService(self.db).record_activity(
            tenant_id=tenant_id,
            owner_user_id=user_id,
            category="activity_and_runs",
            source_type="conversation",
            source_id=str(conversation_id),
            activity_kind="run_started",
            size_bytes=StorageQuotaService.estimate_bytes(run.checkpoint),
        )
        self.db.commit()
        return run

    def update_checkpoint(
        self,
        *,
        run_id: uuid.UUID,
        status: str | None = None,
        checkpoint: dict[str, object] | None = None,
        last_error: str | None = None,
    ) -> None:
        now = datetime.now(UTC)
        run = self.db.execute(
            select(DeepSpaceAgentRun).where(DeepSpaceAgentRun.id == run_id)
        ).scalar_one()
        if checkpoint is not None or last_error is not None:
            old_payload = StorageQuotaService.estimate_bytes(run.checkpoint, run.last_error)
            new_payload = StorageQuotaService.estimate_bytes(
                checkpoint if checkpoint is not None else run.checkpoint,
                last_error if last_error is not None else run.last_error,
            )
            ensure_capacity_if_supported(
                self.db,
                tenant_id=run.tenant_id,
                user_id=run.user_id,
                additional_bytes=new_payload,
                replacing_bytes=old_payload,
            )
        values: dict[str, Any] = {"updated_at": now}
        if status is not None:
            values["status"] = status
        if checkpoint is not None:
            values["checkpoint"] = dict(checkpoint)
        if last_error is not None:
            values["last_error"] = last_error[:2000]
        if status in WORKER_RUN_STATUSES or status is None:
            values["heartbeat_at"] = now
        self.db.execute(
            update(DeepSpaceAgentRun).where(DeepSpaceAgentRun.id == run_id).values(**values)
        )
        StorageLifecycleService(self.db).record_activity(
            tenant_id=run.tenant_id,
            owner_user_id=run.user_id,
            category="activity_and_runs",
            source_type="conversation",
            source_id=str(run.conversation_id),
            activity_kind="run_checkpoint",
            size_bytes=StorageQuotaService.estimate_bytes(run.checkpoint, run.last_error),
        )
        self.db.commit()

    def heartbeat(self, *, run_id: uuid.UUID) -> bool:
        now = datetime.now(UTC)
        result = self.db.execute(
            update(DeepSpaceAgentRun)
            .where(
                DeepSpaceAgentRun.id == run_id,
                DeepSpaceAgentRun.status.in_(WORKER_RUN_STATUSES),
                DeepSpaceAgentRun.cancel_requested.is_(False),
            )
            .values(heartbeat_at=now, updated_at=now)
        )
        self.db.commit()
        return bool(getattr(result, "rowcount", 0))

    def live_worker_run_for_message(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        assistant_message_id: uuid.UUID,
        stale_after: timedelta = DEFAULT_RUN_STALE_AFTER,
    ) -> DeepSpaceAgentRun | None:
        cutoff = datetime.now(UTC) - stale_after
        return self.db.execute(
            select(DeepSpaceAgentRun)
            .where(
                DeepSpaceAgentRun.tenant_id == tenant_id,
                DeepSpaceAgentRun.user_id == user_id,
                DeepSpaceAgentRun.conversation_id == conversation_id,
                DeepSpaceAgentRun.assistant_message_id == assistant_message_id,
                DeepSpaceAgentRun.status.in_(WORKER_RUN_STATUSES),
                DeepSpaceAgentRun.cancel_requested.is_(False),
                DeepSpaceAgentRun.heartbeat_at.is_not(None),
                DeepSpaceAgentRun.heartbeat_at >= cutoff,
            )
            .order_by(DeepSpaceAgentRun.heartbeat_at.desc())
            .limit(1)
        ).scalar_one_or_none()

    def live_worker_runs_for_messages(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        assistant_message_ids: Sequence[uuid.UUID],
        stale_after: timedelta = DEFAULT_RUN_STALE_AFTER,
    ) -> dict[uuid.UUID, DeepSpaceAgentRun]:
        """Fetch the newest live run for each history message in one query."""
        if not assistant_message_ids:
            return {}
        cutoff = datetime.now(UTC) - stale_after
        rows = self.db.execute(
            select(DeepSpaceAgentRun)
            .where(
                DeepSpaceAgentRun.tenant_id == tenant_id,
                DeepSpaceAgentRun.user_id == user_id,
                DeepSpaceAgentRun.conversation_id == conversation_id,
                DeepSpaceAgentRun.assistant_message_id.in_(assistant_message_ids),
                DeepSpaceAgentRun.status.in_(WORKER_RUN_STATUSES),
                DeepSpaceAgentRun.cancel_requested.is_(False),
                DeepSpaceAgentRun.heartbeat_at.is_not(None),
                DeepSpaceAgentRun.heartbeat_at >= cutoff,
            )
            .order_by(DeepSpaceAgentRun.heartbeat_at.desc())
        ).scalars()
        result: dict[uuid.UUID, DeepSpaceAgentRun] = {}
        for run in rows:
            if run.assistant_message_id is not None:
                result.setdefault(run.assistant_message_id, run)
        return result

    def active_request_id(
        self, *, tenant_id: uuid.UUID, user_id: uuid.UUID, conversation_id: uuid.UUID
    ) -> str | None:
        """Return the request key for an active run, including first-turn runs."""
        return self.db.execute(
            select(Message.metadata_json["client_request_id"].astext)
            .select_from(DeepSpaceAgentRun)
            .join(Message, Message.id == DeepSpaceAgentRun.assistant_message_id)
            .where(
                DeepSpaceAgentRun.tenant_id == tenant_id,
                DeepSpaceAgentRun.user_id == user_id,
                DeepSpaceAgentRun.conversation_id == conversation_id,
                DeepSpaceAgentRun.status.in_(ACTIVE_RUN_STATUSES),
                Message.conversation_id == conversation_id,
                Message.metadata_json["client_request_id"].astext.is_not(None),
            )
            .order_by(DeepSpaceAgentRun.updated_at.desc())
            .limit(1)
        ).scalar_one_or_none()

    def record_step(
        self,
        *,
        run_id: uuid.UUID,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        step_type: str,
        status: str,
        tool_name: str | None = None,
        tool_call_id: str | None = None,
        input_json: dict[str, object] | None = None,
        result_json: dict[str, object] | None = None,
    ) -> int:
        run = self.db.execute(
            select(DeepSpaceAgentRun).where(DeepSpaceAgentRun.id == run_id)
        ).scalar_one()
        sequence = int(run.last_sequence or 0) + 1
        step = DeepSpaceAgentStep(
            run_id=run_id,
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            sequence=sequence,
            step_type=step_type[:40],
            tool_name=tool_name[:100] if tool_name else None,
            tool_call_id=tool_call_id[:255] if tool_call_id else None,
            status=status[:40],
            input_json=self._bounded_json(input_json),
            result_json=self._bounded_json(result_json),
        )
        ensure_capacity_if_supported(
            self.db,
            tenant_id=tenant_id,
            user_id=user_id,
            additional_bytes=StorageQuotaService.estimate_bytes(
                step.step_type,
                step.tool_name,
                step.tool_call_id,
                step.status,
                step.input_json,
                step.result_json,
            ),
        )
        self.db.add(step)
        run.last_sequence = sequence
        run.step_count = int(run.step_count or 0) + 1
        run.updated_at = datetime.now(UTC)
        if run.status in WORKER_RUN_STATUSES and not run.cancel_requested:
            run.heartbeat_at = run.updated_at
        self.db.flush()
        old_step_ids = (
            self.db.execute(
                select(DeepSpaceAgentStep.id)
                .where(DeepSpaceAgentStep.run_id == run_id)
                .order_by(DeepSpaceAgentStep.sequence.desc())
                .offset(self.retained_steps)
            )
            .scalars()
            .all()
        )
        if old_step_ids:
            self.db.execute(
                delete(DeepSpaceAgentStep).where(DeepSpaceAgentStep.id.in_(old_step_ids))
            )
        StorageLifecycleService(self.db).record_activity(
            tenant_id=tenant_id,
            owner_user_id=user_id,
            category="activity_and_runs",
            source_type="conversation",
            source_id=str(conversation_id),
            activity_kind="run_step",
            size_bytes=StorageQuotaService.estimate_bytes(
                step.step_type,
                step.tool_name,
                step.tool_call_id,
                step.status,
                step.input_json,
                step.result_json,
            ),
        )
        self.db.commit()
        return sequence

    def is_cancel_requested(self, *, run_id: uuid.UUID) -> bool:
        self.db.expire_all()
        run = self.db.execute(
            select(DeepSpaceAgentRun.cancel_requested).where(DeepSpaceAgentRun.id == run_id)
        ).scalar_one_or_none()
        return bool(run)

    def history_steps_for_message(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        assistant_message_id: uuid.UUID,
    ) -> list[dict[str, object]]:
        """Return UI-safe durable activity from every attempt for an assistant turn."""
        return self.history_steps_for_messages(
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            assistant_message_ids=[assistant_message_id],
        ).get(assistant_message_id, [])

    def history_steps_for_messages(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        assistant_message_ids: Sequence[uuid.UUID],
    ) -> dict[uuid.UUID, list[dict[str, object]]]:
        """Return UI-safe durable activity for a page of assistant turns in one query."""
        if not assistant_message_ids:
            return {}
        rows = self.db.execute(
            select(DeepSpaceAgentRun.assistant_message_id, DeepSpaceAgentStep)
            .join(DeepSpaceAgentRun, DeepSpaceAgentRun.id == DeepSpaceAgentStep.run_id)
            .where(
                DeepSpaceAgentRun.tenant_id == tenant_id,
                DeepSpaceAgentRun.user_id == user_id,
                DeepSpaceAgentRun.conversation_id == conversation_id,
                DeepSpaceAgentRun.assistant_message_id.in_(assistant_message_ids),
                DeepSpaceAgentStep.tenant_id == tenant_id,
                DeepSpaceAgentStep.user_id == user_id,
                DeepSpaceAgentStep.conversation_id == conversation_id,
            )
            .order_by(
                DeepSpaceAgentRun.created_at.asc(),
                DeepSpaceAgentRun.id.asc(),
                DeepSpaceAgentStep.sequence.asc(),
                DeepSpaceAgentStep.created_at.asc(),
            )
        ).all()
        grouped_steps: dict[uuid.UUID, list[DeepSpaceAgentStep]] = defaultdict(list)
        for message_id, step in rows:
            if message_id is not None:
                grouped_steps[message_id].append(step)
        return {
            message_id: self._serialize_history_steps(steps)
            for message_id, steps in grouped_steps.items()
        }

    @staticmethod
    def _serialize_history_steps(steps: Sequence[DeepSpaceAgentStep]) -> list[dict[str, object]]:
        result: list[dict[str, object]] = []
        for step in steps:
            if step.step_type == "model_message":
                payload = dict(step.result_json or {})
                result.append(
                    {
                        "type": "model_message",
                        "step_id": f"runtime_{step.run_id}_{step.sequence}",
                        "tool_id": None,
                        "tool_name": None,
                        "tool_input": {},
                        "output": str(payload.get("text") or ""),
                        "success": True,
                        "status": step.status,
                        "data": {
                            "text": str(payload.get("text") or ""),
                            "phase": "exploring",
                        },
                        "started_at": step.created_at.isoformat(),
                        "completed_at": (step.completed_at or step.created_at).isoformat(),
                        "turn_index": payload.get(
                            "turn_index", (step.input_json or {}).get("turn_index", 0)
                        ),
                    }
                )
                continue
            if step.step_type not in {
                "tool_start",
                "tool_result",
                "approval_requested",
                "research_step",
            }:
                continue
            payload = dict(step.result_json or {})
            success = bool(payload.get("success", step.status == "completed"))
            if step.step_type == "approval_requested":
                # Preserve the approval identity (and browser site/kind/expiry
                # when present) so history reload can rebuild the actionable
                # card from durable steps alone, not only message metadata.
                approval_step: dict[str, object] = {
                    "type": "permission_request",
                    "step_id": f"runtime_{step.run_id}_{step.sequence}",
                    "tool_id": step.tool_call_id,
                    "tool_name": step.tool_name,
                    "tool_input": dict(step.input_json or {}),
                    "approval_id": str(payload.get("approval_id") or ""),
                    "risk_level": str(payload.get("risk_level") or "protected"),
                    "message": str(payload.get("message") or ""),
                    "success": False,
                    "status": step.status,
                    "started_at": step.created_at.isoformat(),
                    "completed_at": (step.completed_at or step.created_at).isoformat(),
                }
                for approval_key in (
                    "mcp_server",
                    "mcp_tool",
                    "browser",
                    "approval_kind",
                    "site",
                    "expires_at",
                    "action",
                    "permission_level",
                ):
                    if payload.get(approval_key) is not None:
                        approval_step[approval_key] = payload[approval_key]
                result.append(approval_step)
                continue
            result.append(
                {
                    "type": (
                        "tool_start"
                        if step.step_type == "tool_start"
                        else ("tool_result" if success else "tool_error")
                    ),
                    "step_id": f"runtime_{step.run_id}_{step.sequence}",
                    "tool_id": step.tool_call_id,
                    "tool_name": step.tool_name,
                    "tool_input": dict(step.input_json or {}),
                    "output": str(payload.get("output") or ""),
                    "success": success,
                    "status": step.status,
                    "started_at": step.created_at.isoformat(),
                    "completed_at": (step.completed_at or step.created_at).isoformat(),
                }
            )
        return result

    def replayable_tool_results(self, *, run_id: uuid.UUID) -> list[dict[str, object]]:
        """Return successful tool results needed to continue a failed run safely."""
        steps = (
            self.db.execute(
                select(DeepSpaceAgentStep)
                .where(
                    DeepSpaceAgentStep.run_id == run_id,
                    DeepSpaceAgentStep.step_type == "tool_result",
                    DeepSpaceAgentStep.status == "completed",
                )
                .order_by(DeepSpaceAgentStep.sequence.asc())
            )
            .scalars()
            .all()
        )
        replay: list[dict[str, object]] = []
        for step in steps:
            payload = dict(step.result_json or {})
            output = payload.get("output")
            if not step.tool_name or not step.tool_call_id or not isinstance(output, str):
                continue
            replay.append(
                {
                    "tool_name": step.tool_name,
                    "tool_call_id": step.tool_call_id,
                    "arguments": dict(step.input_json or {}),
                    "output": output,
                    **(
                        {"turn_index": payload["turn_index"]}
                        if isinstance(payload.get("turn_index"), int)
                        else {}
                    ),
                }
            )
        return replay

    def get_run_for_approval(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        approval_id: str,
    ) -> DeepSpaceAgentRun | None:
        """Return only a user-owned run containing the requested approval."""
        runs = (
            self.db.execute(
                select(DeepSpaceAgentRun)
                .where(
                    DeepSpaceAgentRun.tenant_id == tenant_id,
                    DeepSpaceAgentRun.user_id == user_id,
                    DeepSpaceAgentRun.conversation_id == conversation_id,
                    DeepSpaceAgentRun.status.in_({"awaiting_approval", "running", "blocked"}),
                )
                .order_by(DeepSpaceAgentRun.updated_at.desc())
                .limit(25)
            )
            .scalars()
            .all()
        )
        for run in runs:
            checkpoint = run.checkpoint if isinstance(run.checkpoint, dict) else {}
            pending = checkpoint.get("pending_approval")
            if isinstance(pending, dict) and str(pending.get("approval_id") or "") == approval_id:
                return run
        return None

    def get_failed_run_for_request_id(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        request_id: str,
    ) -> DeepSpaceAgentRun | None:
        """Return a failed run that belongs to the requested durable turn."""
        return self.db.execute(
            select(DeepSpaceAgentRun)
            .join(Message, Message.id == DeepSpaceAgentRun.assistant_message_id)
            .where(
                DeepSpaceAgentRun.tenant_id == tenant_id,
                DeepSpaceAgentRun.user_id == user_id,
                DeepSpaceAgentRun.conversation_id == conversation_id,
                DeepSpaceAgentRun.status.in_({"failed", "blocked"}),
                Message.conversation_id == conversation_id,
                Message.metadata_json["client_request_id"].astext == request_id,
            )
            .order_by(DeepSpaceAgentRun.updated_at.desc())
            .limit(1)
        ).scalar_one_or_none()

    def get_run_for_user_question(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        question_id: str,
    ) -> DeepSpaceAgentRun | None:
        """Return only a user-owned run waiting for this clarification answer."""
        runs = (
            self.db.execute(
                select(DeepSpaceAgentRun)
                .where(
                    DeepSpaceAgentRun.tenant_id == tenant_id,
                    DeepSpaceAgentRun.user_id == user_id,
                    DeepSpaceAgentRun.conversation_id == conversation_id,
                    # A clarification can be answered exactly once.  Once a
                    # worker claims it, the run is switched to ``running``;
                    # rejecting a second answer prevents two workers from
                    # resuming the same provider turn concurrently.
                    DeepSpaceAgentRun.status == "awaiting_user",
                )
                .order_by(DeepSpaceAgentRun.updated_at.desc())
                .limit(25)
            )
            .scalars()
            .all()
        )
        for run in runs:
            checkpoint = run.checkpoint if isinstance(run.checkpoint, dict) else {}
            pending = checkpoint.get("pending_user_question")
            if isinstance(pending, dict) and str(pending.get("question_id") or "") == question_id:
                return run
        return None

    def claim_user_question(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        question_id: str,
        answer: str,
    ) -> UserQuestionClaim | None:
        """Atomically claim one question, or report that its accepted answer is in progress.

        The row lock is intentionally acquired before checking the JSON checkpoint.  A
        browser retry, a second tab, or an SSE reconnect can therefore never start a
        second provider continuation for the same question.
        """
        runs = (
            self.db.execute(
                select(DeepSpaceAgentRun)
                .where(
                    DeepSpaceAgentRun.tenant_id == tenant_id,
                    DeepSpaceAgentRun.user_id == user_id,
                    DeepSpaceAgentRun.conversation_id == conversation_id,
                    DeepSpaceAgentRun.status.in_({"awaiting_user", "running"}),
                )
                .order_by(DeepSpaceAgentRun.updated_at.desc())
                .with_for_update()
            )
            .scalars()
            .all()
        )
        for run in runs:
            checkpoint = dict(run.checkpoint) if isinstance(run.checkpoint, dict) else {}
            raw_pending = checkpoint.get("pending_user_question")
            if (
                not isinstance(raw_pending, dict)
                or str(raw_pending.get("question_id") or "") != question_id
            ):
                continue
            pending = dict(raw_pending)
            if run.status == "running" and checkpoint.get("phase") in {
                "question_claimed",
                "question_resumed",
            }:
                return UserQuestionClaim(run=run, pending=pending, claimed=False)
            if run.status != "awaiting_user":
                continue
            pending["answer"] = answer
            pending["answer_submitted_at"] = datetime.now(UTC).isoformat()
            checkpoint.update(
                {
                    "status": "running",
                    "phase": "question_claimed",
                    "pending_user_question": pending,
                }
            )
            run.status = "running"
            run.checkpoint = checkpoint
            run.updated_at = datetime.now(UTC)
            run.heartbeat_at = datetime.now(UTC)
            self.db.add(run)
            self.db.flush()
            return UserQuestionClaim(run=run, pending=pending, claimed=True)
        return None

    def get_claimed_user_question(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        question_id: str,
    ) -> DeepSpaceAgentRun | None:
        """Return the single continuation that was already claimed by the API."""
        runs = self.db.execute(
            select(DeepSpaceAgentRun)
            .where(
                DeepSpaceAgentRun.tenant_id == tenant_id,
                DeepSpaceAgentRun.user_id == user_id,
                DeepSpaceAgentRun.conversation_id == conversation_id,
                DeepSpaceAgentRun.status == "running",
            )
            .order_by(DeepSpaceAgentRun.updated_at.desc())
        ).scalars()
        for run in runs:
            checkpoint = run.checkpoint if isinstance(run.checkpoint, dict) else {}
            pending = checkpoint.get("pending_user_question")
            if (
                checkpoint.get("phase") in {"question_claimed", "question_resumed"}
                and isinstance(pending, dict)
                and str(pending.get("question_id") or "") == question_id
            ):
                return run
        return None

    def resolve_approval(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        approval_id: str,
        decision: str,
        note: str | None = None,
    ) -> dict[str, object] | None:
        """Persist an approval decision without executing the remote tool."""
        if decision not in {"approved", "denied"}:
            raise ValueError("Approval decision must be approved or denied.")
        run = self.get_run_for_approval(
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            approval_id=approval_id,
        )
        if run is None:
            return None
        raw_checkpoint = run.checkpoint
        checkpoint: dict[str, object] = (
            dict(raw_checkpoint) if isinstance(raw_checkpoint, dict) else {}
        )
        raw_pending = checkpoint.get("pending_approval")
        pending: dict[str, object] = dict(raw_pending) if isinstance(raw_pending, dict) else {}
        current_decision = str(pending.get("decision") or "")
        if current_decision and current_decision != "pending":
            return {**pending, "status": "already_resolved"}
        pending["decision"] = decision
        pending["resolved_at"] = datetime.now(UTC).isoformat()
        normalized_note = str(note or "").strip()[:1000]
        if normalized_note:
            pending["resolution_note"] = normalized_note
        checkpoint["pending_approval"] = pending
        checkpoint["phase"] = "approval_resolved"
        run.checkpoint = checkpoint
        run.status = "running" if decision == "approved" else "blocked"
        run.updated_at = datetime.now(UTC)
        self.db.add(run)
        self.db.commit()
        return pending

    def expire_approval(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        approval_id: str,
    ) -> dict[str, object] | None:
        """Expire a still-pending approval so its card does not look actionable.

        This is the runtime-side counterpart of expiring the browser approval
        row: the checkpoint decision becomes ``expired`` (never resumable as
        approved/denied) and the paused assistant message stops advertising a
        pending approval in durable history.
        """

        run = self.get_run_for_approval(
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            approval_id=approval_id,
        )
        if run is None:
            return None
        raw_checkpoint = run.checkpoint
        checkpoint: dict[str, object] = (
            dict(raw_checkpoint) if isinstance(raw_checkpoint, dict) else {}
        )
        raw_pending = checkpoint.get("pending_approval")
        pending: dict[str, object] = dict(raw_pending) if isinstance(raw_pending, dict) else {}
        current_decision = str(pending.get("decision") or "")
        if current_decision and current_decision != "pending":
            return {**pending, "status": "already_resolved"}
        now = datetime.now(UTC)
        pending["decision"] = "expired"
        pending["resolved_at"] = now.isoformat()
        checkpoint["pending_approval"] = pending
        checkpoint["phase"] = "approval_expired"
        run.checkpoint = checkpoint
        run.status = "blocked"
        run.updated_at = now
        run.heartbeat_at = None
        self.db.add(run)
        if run.assistant_message_id is not None:
            assistant = self.db.execute(
                select(Message)
                .join(Conversation, Conversation.id == Message.conversation_id)
                .where(
                    Message.id == run.assistant_message_id,
                    Message.conversation_id == conversation_id,
                    Conversation.tenant_id == tenant_id,
                    Conversation.user_id == user_id,
                )
            ).scalar_one_or_none()
            if assistant is not None:
                metadata = dict(assistant.metadata_json or {})
                metadata.pop("pending_approval", None)
                metadata["status"] = "blocked"
                metadata["runtime_active"] = False
                assistant.metadata_json = metadata
                active_version = getattr(assistant, "active_version", None)
                if active_version is not None:
                    version_metadata = dict(active_version.metadata_json or {})
                    version_metadata.pop("pending_approval", None)
                    version_metadata["status"] = "blocked"
                    version_metadata["runtime_active"] = False
                    active_version.metadata_json = version_metadata
        self.db.commit()
        return pending

    def clear_pending_approval(
        self, *, run_id: uuid.UUID, checkpoint: dict[str, object] | None = None
    ) -> None:
        """Remove a consumed approval while retaining the rest of the checkpoint."""
        values = dict(checkpoint or {})
        values.pop("pending_approval", None)
        values["phase"] = "tool"
        self.update_checkpoint(run_id=run_id, status="running", checkpoint=values)

    def request_cancel(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        commit: bool = True,
    ) -> bool:
        result = self.db.execute(
            update(DeepSpaceAgentRun)
            .where(
                DeepSpaceAgentRun.tenant_id == tenant_id,
                DeepSpaceAgentRun.user_id == user_id,
                DeepSpaceAgentRun.conversation_id == conversation_id,
                DeepSpaceAgentRun.status.in_(ACTIVE_RUN_STATUSES),
            )
            .values(cancel_requested=True, status="cancelling", updated_at=datetime.now(UTC))
        )
        if commit:
            self.db.commit()
        return bool(getattr(result, "rowcount", 0))

    def finish_requested_cancellations(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
    ) -> int:
        """Finalize cancellation requests that a worker has acknowledged.

        Cancellation is intentionally cooperative: the API marks a live run
        ``cancelling`` and the worker stops it at a safe boundary.  The worker
        must also close the durable run record.  Otherwise a completed queue
        cancellation leaves an active-looking run that blocks every later turn
        in the conversation.
        """
        result = self.db.execute(
            update(DeepSpaceAgentRun)
            .where(
                DeepSpaceAgentRun.tenant_id == tenant_id,
                DeepSpaceAgentRun.user_id == user_id,
                DeepSpaceAgentRun.conversation_id == conversation_id,
                DeepSpaceAgentRun.status == "cancelling",
                DeepSpaceAgentRun.cancel_requested.is_(True),
            )
            .values(
                status="cancelled",
                heartbeat_at=None,
                updated_at=datetime.now(UTC),
                last_error="user_cancelled",
            )
        )
        self.db.commit()
        return int(getattr(result, "rowcount", 0) or 0)

    def finish(self, *, run_id: uuid.UUID, status: str, error: str | None = None) -> None:
        run = self.db.execute(
            select(DeepSpaceAgentRun).where(DeepSpaceAgentRun.id == run_id)
        ).scalar_one_or_none()
        if run is None:
            return
        values: dict[str, Any] = {
            "status": status,
            "updated_at": datetime.now(UTC),
            "heartbeat_at": None,
        }
        if error:
            values["last_error"] = error[:2000]
        try:
            self.db.execute(
                update(DeepSpaceAgentRun).where(DeepSpaceAgentRun.id == run_id).values(**values)
            )
            StorageLifecycleService(self.db).record_activity(
                tenant_id=run.tenant_id,
                owner_user_id=run.user_id,
                category="activity_and_runs",
                source_type="conversation",
                source_id=str(run.conversation_id),
                activity_kind="run_finished",
                size_bytes=StorageQuotaService.estimate_bytes(error),
            )
            self.db.commit()
        except SQLAlchemyError:
            # A preceding policy/tool query may have aborted this transaction.
            # Cleanup must never mask the original stream error or leave the
            # run looking active forever.
            self.db.rollback()
            try:
                self.db.execute(
                    update(DeepSpaceAgentRun).where(DeepSpaceAgentRun.id == run_id).values(**values)
                )
                self.db.commit()
            except SQLAlchemyError:
                self.db.rollback()

    def finish_for_request(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        client_request_id: str,
        status: str,
        error: str | None = None,
    ) -> bool:
        """Close an active run from its worker's terminal stream outcome.

        The worker may observe a terminal SSE frame before the frame contains
        the run id, or the stream may end before it emits one. Resolve the run
        through its tenant-owned assistant message so neither case can leave
        an active run row behind.
        """
        if status not in {"ready", "completed", "failed", "cancelled", "blocked"}:
            return False

        run = self.db.execute(
            select(DeepSpaceAgentRun)
            .join(Message, Message.id == DeepSpaceAgentRun.assistant_message_id)
            .where(
                DeepSpaceAgentRun.tenant_id == tenant_id,
                DeepSpaceAgentRun.user_id == user_id,
                DeepSpaceAgentRun.conversation_id == conversation_id,
                Message.conversation_id == conversation_id,
                Message.metadata_json["client_request_id"].astext == client_request_id,
            )
            .order_by(DeepSpaceAgentRun.updated_at.desc())
            .limit(1)
            .with_for_update()
        ).scalar_one_or_none()
        if run is None:
            return False

        target_status = "ready" if status == "completed" else status
        if run.status in ACTIVE_RUN_STATUSES:
            run.status = target_status
            run.updated_at = datetime.now(UTC)
            run.heartbeat_at = None
            if error:
                run.last_error = error[:2000]
            StorageLifecycleService(self.db).record_activity(
                tenant_id=tenant_id,
                owner_user_id=user_id,
                category="activity_and_runs",
                source_type="conversation",
                source_id=str(conversation_id),
                activity_kind="run_finished",
                size_bytes=StorageQuotaService.estimate_bytes(error),
            )

        assistant = self.db.execute(
            select(Message).where(
                Message.id == run.assistant_message_id,
                Message.conversation_id == conversation_id,
                Message.role == "assistant",
            )
        ).scalar_one_or_none()
        if assistant is not None:
            metadata = dict(assistant.metadata_json or {})
            metadata["runtime_active"] = False
            if metadata.get("status") == "streaming":
                if target_status == "failed":
                    metadata["status"] = "error"
                elif target_status == "blocked":
                    metadata["status"] = "blocked"
                else:
                    metadata["status"] = "ready"
            if target_status == "failed" and metadata.get("status") == "error":
                metadata.setdefault("error_code", "DEEPSPACE_WORKER_FAILED")
                if error:
                    metadata.setdefault("error_message", error[:2000])
            assistant.metadata_json = metadata

        self.db.commit()
        return True

    @staticmethod
    def _bounded_json(value: dict[str, object] | None) -> dict[str, object]:
        if not isinstance(value, dict):
            return {}
        # Inputs/results are audit data, not a second transcript. Keep step rows
        # bounded even when a provider returns a very large payload.
        encoded = str(value)
        if len(encoded) <= 20_000:
            return value
        return {"truncated": True, "preview": encoded[:19_500]}
