"""DeepSpaceTurnQueueStore queue editing, reorder, cancel, and state (13 methods)."""

from __future__ import annotations

from app.deepspace.services.chat.turn_queue._base import TurnQueueMixinBase
from app.deepspace.services.chat.turn_queue.constants import (
    ACTIVE_QUEUE_STATUSES,
    PAUSED_QUEUE_STATUSES,
    QUEUEABLE_STATUSES,
    STALE_DISPATCH_AFTER,
    TERMINAL_QUEUE_STATUSES,
    UTC,
    ClaimedTurn,
    Conversation,
    DeepSpaceAgentRun,
    DeepSpaceQueueControl,
    DeepSpaceQueuedTurn,
    DeepSpaceRunEvent,
    Message,
    datetime,
    func,
    json,
    or_,
    select,
    timedelta,
    uuid,
)


class EditingAndStateMixin(TurnQueueMixinBase):
    def request_cancel_by_request_id(
        self, *, tenant_id: uuid.UUID, user_id: uuid.UUID, client_request_id: str
    ) -> bool:
        turn = self.db.execute(
            select(DeepSpaceQueuedTurn)
            .where(
                DeepSpaceQueuedTurn.tenant_id == tenant_id,
                DeepSpaceQueuedTurn.user_id == user_id,
                DeepSpaceQueuedTurn.client_request_id == client_request_id,
                DeepSpaceQueuedTurn.status.in_(QUEUEABLE_STATUSES),
            )
            .with_for_update()
        ).scalar_one_or_none()
        if turn is None:
            return False
        if turn.status == "queued" or turn.status in PAUSED_QUEUE_STATUSES:
            turn.status = "cancelled"
            turn.completed_at = datetime.now(UTC)
        else:
            turn.status = "cancelling"
        self.db.commit()
        self._publish_queue_event(
            tenant_id=tenant_id, user_id=user_id, conversation_id=turn.conversation_id
        )
        return True

    def conversation_id_for_request_id(
        self, *, tenant_id: uuid.UUID, user_id: uuid.UUID, client_request_id: str
    ) -> uuid.UUID | None:
        """Find a cancellable queued request without exposing another tenant's row."""
        return self.db.execute(
            select(DeepSpaceQueuedTurn.conversation_id)
            .where(
                DeepSpaceQueuedTurn.tenant_id == tenant_id,
                DeepSpaceQueuedTurn.user_id == user_id,
                DeepSpaceQueuedTurn.client_request_id == client_request_id,
                DeepSpaceQueuedTurn.status.in_(QUEUEABLE_STATUSES),
            )
            .limit(1)
        ).scalar_one_or_none()

    def cancel_all_for_conversation(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        commit: bool = True,
    ) -> int:
        """Cancel all pending, paused, or running queued turns for a conversation."""
        turns = list(
            self.db.execute(
                select(DeepSpaceQueuedTurn)
                .where(
                    DeepSpaceQueuedTurn.tenant_id == tenant_id,
                    DeepSpaceQueuedTurn.user_id == user_id,
                    DeepSpaceQueuedTurn.conversation_id == conversation_id,
                    DeepSpaceQueuedTurn.status.in_(QUEUEABLE_STATUSES),
                )
                .with_for_update()
            )
            .scalars()
            .all()
        )
        if not turns:
            return 0
        now = datetime.now(UTC)
        for turn in turns:
            if turn.status == "queued" or turn.status in PAUSED_QUEUE_STATUSES:
                turn.status = "cancelled"
                turn.completed_at = now
            else:
                turn.status = "cancelling"
        if commit:
            self.db.commit()
            self._publish_queue_event(
                tenant_id=tenant_id, user_id=user_id, conversation_id=conversation_id
            )
        return len(turns)

    def clear_for_conversation(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        commit: bool = True,
    ) -> int:
        """Clear visible queue work while preserving chat/checkpoint history.

        Failed attempts are terminal checkpoint records, not queue messages, but
        they are included here so an explicit user "clear queue" action also
        clears a previously paused queue's retry state. Nothing is deleted.
        Active work is marked cancelling so the worker can finish safely.
        """
        turns = list(
            self.db.execute(
                select(DeepSpaceQueuedTurn)
                .where(
                    DeepSpaceQueuedTurn.tenant_id == tenant_id,
                    DeepSpaceQueuedTurn.user_id == user_id,
                    DeepSpaceQueuedTurn.conversation_id == conversation_id,
                    DeepSpaceQueuedTurn.status.in_(QUEUEABLE_STATUSES | {"failed"}),
                )
                .with_for_update()
            )
            .scalars()
            .all()
        )
        now = datetime.now(UTC)
        for turn in turns:
            if turn.status in ACTIVE_QUEUE_STATUSES:
                turn.status = "cancelling"
            else:
                turn.status = "cancelled"
                turn.completed_at = now

        control = self.db.execute(
            select(DeepSpaceQueueControl)
            .where(
                DeepSpaceQueueControl.tenant_id == tenant_id,
                DeepSpaceQueueControl.user_id == user_id,
                DeepSpaceQueueControl.conversation_id == conversation_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if control is not None:
            control.paused = False
            control.reason = None
            control.failed_request_id = None
            control.paused_at = None
        if commit:
            self.db.commit()
            self._publish_queue_event(
                tenant_id=tenant_id, user_id=user_id, conversation_id=conversation_id
            )
        return len(turns)

    def promote(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        client_request_id: str,
    ) -> DeepSpaceQueuedTurn | None:
        """Move one still-pending follow-up ahead of other queued turns."""
        turn = self.db.execute(
            select(DeepSpaceQueuedTurn)
            .where(
                DeepSpaceQueuedTurn.tenant_id == tenant_id,
                DeepSpaceQueuedTurn.user_id == user_id,
                DeepSpaceQueuedTurn.conversation_id == conversation_id,
                DeepSpaceQueuedTurn.client_request_id == client_request_id,
                DeepSpaceQueuedTurn.status == "queued",
            )
            .with_for_update()
        ).scalar_one_or_none()
        if turn is None:
            return None
        priority = self.db.execute(
            select(func.coalesce(func.max(DeepSpaceQueuedTurn.priority), 0)).where(
                DeepSpaceQueuedTurn.tenant_id == tenant_id,
                DeepSpaceQueuedTurn.user_id == user_id,
                DeepSpaceQueuedTurn.conversation_id == conversation_id,
                DeepSpaceQueuedTurn.status == "queued",
            )
        ).scalar_one()
        turn.priority = int(priority or 0) + 1
        self.db.commit()
        self.db.refresh(turn)
        self._publish_queue_event(
            tenant_id=tenant_id, user_id=user_id, conversation_id=conversation_id
        )
        return turn

    def release_claim(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        client_request_id: str,
    ) -> bool:
        """Return a claimed turn to the queue if Celery dispatch failed."""
        turn = self.db.execute(
            select(DeepSpaceQueuedTurn)
            .where(
                DeepSpaceQueuedTurn.tenant_id == tenant_id,
                DeepSpaceQueuedTurn.user_id == user_id,
                DeepSpaceQueuedTurn.conversation_id == conversation_id,
                DeepSpaceQueuedTurn.client_request_id == client_request_id,
                DeepSpaceQueuedTurn.status == "running",
            )
            .with_for_update()
        ).scalar_one_or_none()
        if turn is None:
            return False
        turn.status = "queued"
        turn.started_at = None
        self.db.commit()
        self._publish_queue_event(
            tenant_id=tenant_id, user_id=user_id, conversation_id=conversation_id
        )
        return True

    def recover_stale_claims(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        stale_after: timedelta = STALE_DISPATCH_AFTER,
    ) -> int:
        """Recover stale queue claims and finalize interrupted cancellations.

        A normal active worker has a live agent-run row. A claimed queue row
        without that row after the grace period means the dispatcher died
        between the queue commit and Celery submission. Re-queue it instead
        of leaving the conversation blocked forever. A stale ``cancelling``
        row can also outlive a worker lease; reconcile it from the durable run
        and close its stream rather than leaving the browser in a running state.
        """
        cutoff = datetime.now(UTC) - stale_after
        recovered_terminal_runs = self._recover_stale_runs_for_terminal_turns(
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            cutoff=cutoff,
        )
        turns = list(
            self.db.execute(
                select(DeepSpaceQueuedTurn)
                .where(
                    DeepSpaceQueuedTurn.tenant_id == tenant_id,
                    DeepSpaceQueuedTurn.user_id == user_id,
                    DeepSpaceQueuedTurn.conversation_id == conversation_id,
                    DeepSpaceQueuedTurn.status.in_({"running", "cancelling"}),
                    DeepSpaceQueuedTurn.started_at.is_not(None),
                    DeepSpaceQueuedTurn.started_at < cutoff,
                )
                .with_for_update()
            )
            .scalars()
            .all()
        )
        if not turns:
            return recovered_terminal_runs

        active_run = (
            self.db.execute(
                select(DeepSpaceAgentRun.id).where(
                    DeepSpaceAgentRun.tenant_id == tenant_id,
                    DeepSpaceAgentRun.user_id == user_id,
                    DeepSpaceAgentRun.conversation_id == conversation_id,
                    DeepSpaceAgentRun.status.in_(ACTIVE_QUEUE_STATUSES),
                )
            )
            .scalars()
            .first()
        )
        if active_run is not None:
            return recovered_terminal_runs

        expired_runs: list[tuple[DeepSpaceQueuedTurn, DeepSpaceAgentRun]] = []
        for turn in turns:
            # If a worker did start and completed before the process died in
            # its final queue update, preserve that durable outcome. Only a
            # claim with no matching runtime is the dispatcher gap and may be
            # safely returned to ``queued``.
            run = self.db.execute(
                select(DeepSpaceAgentRun)
                .join(Message, Message.id == DeepSpaceAgentRun.assistant_message_id)
                .where(
                    DeepSpaceAgentRun.tenant_id == tenant_id,
                    DeepSpaceAgentRun.user_id == user_id,
                    DeepSpaceAgentRun.conversation_id == conversation_id,
                    Message.conversation_id == conversation_id,
                    Message.metadata_json["client_request_id"].astext == turn.client_request_id,
                )
                .order_by(DeepSpaceAgentRun.updated_at.desc())
                .limit(1)
            ).scalar_one_or_none()
            if run is None:
                turn.status = "queued"
                turn.started_at = None
                continue
            if run.status in {"failed", "blocked"}:
                turn.status = "failed"
                turn.error = (run.last_error or "DeepSpace agent run failed.")[:2000]
                turn.completed_at = datetime.now(UTC)
                expired_runs.append((turn, run))
            elif run.status in {"completed", "cancelled"}:
                turn.status = run.status
                turn.completed_at = datetime.now(UTC)
                if (
                    run.status == "cancelled"
                    and run.last_error == "cancelled_after_worker_lease_expired"
                ):
                    expired_runs.append((turn, run))
            else:
                turn.status = "queued"
                turn.started_at = None
        self.db.commit()
        for turn, run in expired_runs:
            self._close_expired_worker_stream(turn=turn, run=run)
        self._publish_queue_event(
            tenant_id=tenant_id, user_id=user_id, conversation_id=conversation_id
        )
        return len(turns) + recovered_terminal_runs

    def _recover_stale_runs_for_terminal_turns(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        cutoff: datetime,
    ) -> int:
        """Reconcile old active runs whose queue turn has already ended."""
        runs = list(
            self.db.execute(
                select(DeepSpaceAgentRun)
                .where(
                    DeepSpaceAgentRun.tenant_id == tenant_id,
                    DeepSpaceAgentRun.user_id == user_id,
                    DeepSpaceAgentRun.conversation_id == conversation_id,
                    DeepSpaceAgentRun.status.in_({"running", "cancelling"}),
                    or_(
                        DeepSpaceAgentRun.heartbeat_at.is_(None),
                        DeepSpaceAgentRun.heartbeat_at < cutoff,
                    ),
                )
                .with_for_update(skip_locked=True)
            )
            .scalars()
            .all()
        )
        changed = 0
        interrupted: list[tuple[DeepSpaceQueuedTurn, DeepSpaceAgentRun]] = []
        now = datetime.now(UTC)

        for run in runs:
            if run.assistant_message_id is None:
                continue
            assistant = self.db.execute(
                select(Message).where(
                    Message.id == run.assistant_message_id,
                    Message.conversation_id == conversation_id,
                    Message.role == "assistant",
                )
            ).scalar_one_or_none()
            if assistant is None:
                continue
            metadata = dict(assistant.metadata_json or {})
            request_id = str(metadata.get("client_request_id") or "").strip()
            if not request_id:
                continue
            turn = self.db.execute(
                select(DeepSpaceQueuedTurn)
                .where(
                    DeepSpaceQueuedTurn.tenant_id == tenant_id,
                    DeepSpaceQueuedTurn.user_id == user_id,
                    DeepSpaceQueuedTurn.conversation_id == conversation_id,
                    DeepSpaceQueuedTurn.client_request_id == request_id,
                    DeepSpaceQueuedTurn.status.in_(TERMINAL_QUEUE_STATUSES),
                    DeepSpaceQueuedTurn.completed_at.is_not(None),
                    DeepSpaceQueuedTurn.completed_at < cutoff,
                )
                .with_for_update(skip_locked=True)
            ).scalar_one_or_none()
            if turn is None:
                continue

            terminal_event = self.db.execute(
                select(DeepSpaceRunEvent)
                .where(
                    DeepSpaceRunEvent.tenant_id == tenant_id,
                    DeepSpaceRunEvent.user_id == user_id,
                    DeepSpaceRunEvent.conversation_id == conversation_id,
                    DeepSpaceRunEvent.client_request_id == request_id,
                    DeepSpaceRunEvent.event_name.in_({"done", "error"}),
                )
                .order_by(DeepSpaceRunEvent.created_at.desc())
                .limit(1)
            ).scalar_one_or_none()

            if terminal_event is None:
                cancelled = run.cancel_requested or turn.status == "cancelled"
                run.status = "cancelled" if cancelled else "failed"
                run.last_error = (
                    "cancelled_after_worker_lease_expired" if cancelled else "worker_lease_expired"
                )
                if cancelled:
                    turn.status = "cancelled"
                    turn.error = None
                else:
                    turn.status = "failed"
                    turn.error = (
                        "DeepSpace stopped before this response finished. "
                        "The saved prompt is available to retry."
                    )
                turn.completed_at = now
                interrupted.append((turn, run))
            elif terminal_event.event_name == "error":
                run.status = "failed"
                run.last_error = run.last_error or "terminal_error_event_persisted"
                turn.status = "failed"
                turn.error = turn.error or "DeepSpace could not complete this response."
                turn.completed_at = now
                if metadata.get("status") == "streaming":
                    metadata["status"] = "error"
                    metadata["error_code"] = "DEEPSPACE_WORKER_FAILED"
                    metadata["error_message"] = turn.error
                metadata["runtime_active"] = False
                assistant.metadata_json = metadata
            else:
                try:
                    frame_data = terminal_event.frame.split("data:", 1)[1].strip()
                    reported_status = str(json.loads(frame_data).get("status") or "ready")
                except (IndexError, TypeError, ValueError, json.JSONDecodeError):
                    reported_status = "ready"
                run.status = "ready" if reported_status == "completed" else reported_status
                if run.status not in {
                    "ready",
                    "cancelled",
                    "failed",
                    "blocked",
                    "awaiting_user",
                    "awaiting_approval",
                }:
                    run.status = "ready"
                if run.status == "cancelled":
                    turn.status = "cancelled"
                elif run.status in {"failed", "blocked"}:
                    turn.status = "failed"
                elif run.status == "awaiting_user":
                    turn.status = "awaiting_user"
                    turn.completed_at = None
                elif run.status == "awaiting_approval":
                    turn.status = "awaiting_approval"
                    turn.completed_at = None
                else:
                    turn.status = "completed"
                if turn.status in TERMINAL_QUEUE_STATUSES:
                    turn.completed_at = now
                if metadata.get("status") == "streaming":
                    if run.status == "failed":
                        metadata["status"] = "error"
                    elif run.status == "blocked":
                        metadata["status"] = "blocked"
                    else:
                        metadata["status"] = "ready"
                metadata["runtime_active"] = run.status in {
                    "awaiting_user",
                    "awaiting_approval",
                }
                assistant.metadata_json = metadata

            run.updated_at = now
            run.heartbeat_at = None
            changed += 1

        if not changed:
            return 0

        self.db.commit()
        for turn, run in interrupted:
            self._close_expired_worker_stream(turn=turn, run=run)
        self._publish_queue_event(
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
        )
        return changed

    def resume_paused(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        commit: bool = True,
    ) -> str | None:
        """Claim the one paused turn that an approval or answer is resuming.

        A resumed run must keep the original request id.  It is both the
        durable event stream key and the queue record that prevents another
        turn from starting while the user decision is outstanding.
        """
        conversation = self.db.execute(
            select(Conversation)
            .where(
                Conversation.id == conversation_id,
                Conversation.tenant_id == tenant_id,
                Conversation.user_id == user_id,
                Conversation.kind == "deepspace",
            )
            .with_for_update()
        ).scalar_one_or_none()
        if conversation is None:
            return None
        turn = self.db.execute(
            select(DeepSpaceQueuedTurn)
            .where(
                DeepSpaceQueuedTurn.tenant_id == tenant_id,
                DeepSpaceQueuedTurn.user_id == user_id,
                DeepSpaceQueuedTurn.conversation_id == conversation_id,
                DeepSpaceQueuedTurn.status.in_(PAUSED_QUEUE_STATUSES),
            )
            .order_by(DeepSpaceQueuedTurn.sequence.asc())
            .with_for_update()
            .limit(1)
        ).scalar_one_or_none()
        if turn is None:
            return None
        turn.status = "running"
        turn.error = None
        if commit:
            self.db.commit()
            self._publish_queue_event(
                tenant_id=tenant_id, user_id=user_id, conversation_id=conversation_id
            )
        return turn.client_request_id

    def active_request_id(
        self, *, tenant_id: uuid.UUID, user_id: uuid.UUID, conversation_id: uuid.UUID
    ) -> str | None:
        """Return the stream key for the active turn without changing its state."""
        return self.db.execute(
            select(DeepSpaceQueuedTurn.client_request_id)
            .where(
                DeepSpaceQueuedTurn.tenant_id == tenant_id,
                DeepSpaceQueuedTurn.user_id == user_id,
                DeepSpaceQueuedTurn.conversation_id == conversation_id,
                DeepSpaceQueuedTurn.status.in_(ACTIVE_QUEUE_STATUSES),
            )
            .order_by(DeepSpaceQueuedTurn.sequence.asc())
            .limit(1)
        ).scalar_one_or_none()

    def claim_next(
        self, *, tenant_id: uuid.UUID, user_id: uuid.UUID, conversation_id: uuid.UUID
    ) -> ClaimedTurn | None:
        self.recover_stale_claims(
            tenant_id=tenant_id, user_id=user_id, conversation_id=conversation_id
        )
        self.resume_after_failure(
            tenant_id=tenant_id, user_id=user_id, conversation_id=conversation_id
        )
        # Serialize dispatch per conversation. Without this row lock, two
        # Celery wake-ups could each observe an empty active slot and claim
        # different queued turns at the same time.
        conversation = self.db.execute(
            select(Conversation)
            .where(
                Conversation.id == conversation_id,
                Conversation.tenant_id == tenant_id,
                Conversation.user_id == user_id,
                Conversation.kind == "deepspace",
            )
            .with_for_update()
        ).scalar_one_or_none()
        if conversation is None:
            return None
        if self.state(tenant_id=tenant_id, user_id=user_id, conversation_id=conversation_id).paused:
            return None
        # A user has one active turn per conversation. Paused runs keep the
        # queue intact until the user answers/approves or cancels them.
        active_queue_turn = self.db.execute(
            select(DeepSpaceQueuedTurn.id)
            .where(
                DeepSpaceQueuedTurn.tenant_id == tenant_id,
                DeepSpaceQueuedTurn.user_id == user_id,
                DeepSpaceQueuedTurn.conversation_id == conversation_id,
                DeepSpaceQueuedTurn.status.in_(ACTIVE_QUEUE_STATUSES),
            )
            .limit(1)
        ).scalar_one_or_none()
        if active_queue_turn is not None:
            return None

        active_run = self.db.execute(
            select(DeepSpaceAgentRun.id)
            .where(
                DeepSpaceAgentRun.tenant_id == tenant_id,
                DeepSpaceAgentRun.user_id == user_id,
                DeepSpaceAgentRun.conversation_id == conversation_id,
                DeepSpaceAgentRun.status.in_(
                    {"running", "awaiting_user", "awaiting_approval", "cancelling"}
                ),
            )
            .limit(1)
        ).scalar_one_or_none()
        if active_run is not None:
            return None

        turn = self.db.execute(
            select(DeepSpaceQueuedTurn)
            .where(
                DeepSpaceQueuedTurn.tenant_id == tenant_id,
                DeepSpaceQueuedTurn.user_id == user_id,
                DeepSpaceQueuedTurn.conversation_id == conversation_id,
                DeepSpaceQueuedTurn.status == "queued",
            )
            .order_by(DeepSpaceQueuedTurn.priority.desc(), DeepSpaceQueuedTurn.sequence.asc())
            .with_for_update(skip_locked=True)
            .limit(1)
        ).scalar_one_or_none()
        if turn is None:
            return None
        turn.status = "running"
        turn.started_at = datetime.now(UTC)
        self.db.commit()
        self._publish_queue_event(
            tenant_id=tenant_id, user_id=user_id, conversation_id=conversation_id
        )
        return ClaimedTurn(
            tenant_id=turn.tenant_id,
            user_id=turn.user_id,
            conversation_id=turn.conversation_id,
            client_request_id=turn.client_request_id,
            regenerate_message_id=turn.regenerate_message_id,
            resume_from_request_id=turn.resume_from_request_id,
            prompt=turn.prompt,
            thinking_enabled=turn.thinking_enabled,
            reasoning_effort=turn.reasoning_effort,
            roles=[str(role) for role in turn.roles_json],
            permissions=[str(permission) for permission in turn.permissions_json],
            attachment_file_ids=[str(file_id) for file_id in (turn.attachment_file_ids_json or [])],
        )

    def finish(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        client_request_id: str,
        status: str,
        error: str | None = None,
    ) -> bool:
        if status not in TERMINAL_QUEUE_STATUSES | PAUSED_QUEUE_STATUSES:
            status = "failed"
        turn = self.db.execute(
            select(DeepSpaceQueuedTurn)
            .where(
                DeepSpaceQueuedTurn.tenant_id == tenant_id,
                DeepSpaceQueuedTurn.user_id == user_id,
                DeepSpaceQueuedTurn.conversation_id == conversation_id,
                DeepSpaceQueuedTurn.client_request_id == client_request_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if turn is None:
            return False
        turn.status = status
        turn.error = error[:2000] if error else None
        turn.completed_at = datetime.now(UTC) if status in TERMINAL_QUEUE_STATUSES else None
        self.db.commit()
        self._publish_queue_event(
            tenant_id=tenant_id, user_id=user_id, conversation_id=conversation_id
        )
        return True

    def next_queued_request_id(
        self, *, tenant_id: uuid.UUID, user_id: uuid.UUID, conversation_id: uuid.UUID
    ) -> str | None:
        """Return the next FIFO/priority turn ID before asynchronous dispatch."""
        return self.db.execute(
            select(DeepSpaceQueuedTurn.client_request_id)
            .where(
                DeepSpaceQueuedTurn.tenant_id == tenant_id,
                DeepSpaceQueuedTurn.user_id == user_id,
                DeepSpaceQueuedTurn.conversation_id == conversation_id,
                DeepSpaceQueuedTurn.status == "queued",
            )
            .order_by(DeepSpaceQueuedTurn.priority.desc(), DeepSpaceQueuedTurn.sequence.asc())
            .limit(1)
        ).scalar_one_or_none()
