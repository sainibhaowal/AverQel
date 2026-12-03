"use client";

import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import { Pencil, Trash2 } from "lucide-react";

export interface DeepSpaceQueueTurn {
  clientRequestId: string;
  regenerateMessageId?: string | null;
  prompt: string;
  status: string;
  error?: string | null;
}

interface DeepSpaceQueueBarProps {
  queuedTurns?: DeepSpaceQueueTurn[];
  editingQueuedTurnId?: string | null;
  queueAction?: string | null;
  onEditQueuedTurn?: (clientRequestId: string) => void;
  onCancelQueueEdit?: () => void;
  onCancelQueuedTurn?: (clientRequestId: string) => void;
  onSteerQueuedTurn?: (clientRequestId: string) => void;
  onRetryFailedTurn?: (clientRequestId: string) => void;
}

function queueStatusLabel(status: string) {
  switch (status) {
    case "queued":
      return "Queued";
    case "running":
      return "Running";
    case "awaiting_user":
      return "Waiting for answer";
    case "awaiting_approval":
      return "Waiting for approval";
    case "cancelling":
      return "Stopping";
    case "failed":
      return "Failed";
    default:
      return status;
  }
}

export default function DeepSpaceQueueBar({
  queuedTurns = [],
  editingQueuedTurnId = null,
  queueAction = null,
  onEditQueuedTurn,
  onCancelQueuedTurn,
  onSteerQueuedTurn,
  onRetryFailedTurn,
  onCancelQueueEdit,
}: DeepSpaceQueueBarProps) {
  const reduceMotion = useReducedMotion();
  const visibleQueuedTurns = queuedTurns.filter((turn) => turn.status !== "cancelling");
  const pendingCount = visibleQueuedTurns.filter((turn) => turn.status !== "failed").length;
  const failedCount = visibleQueuedTurns.length - pendingCount;

  if (!visibleQueuedTurns.length) return null;

  return (
    <section aria-label="Queue bar" className="w-full shrink-0 px-3 pb-2 sm:px-5">
      <div className="mx-auto w-full max-w-[min(100%,74rem)] overflow-hidden rounded-[1.2rem] border border-cyan-300/20 bg-slate-950/55 shadow-sm">
        <div className="flex items-center gap-2 border-b border-cyan-300/15 px-3 py-2 text-[11px]">
          <span className="font-semibold text-cyan-100/80">Queue active</span>
          <span className="text-cyan-100/50">
            {pendingCount > 0 ? `${pendingCount} pending` : `${failedCount} failed`}
          </span>
        </div>

        <div aria-label="Queued messages" aria-live="polite" className="px-2 py-1.5">
          <AnimatePresence initial={false}>
            {visibleQueuedTurns.map((turn, index) => (
              <motion.div
                key={turn.clientRequestId}
                data-queue-turn-id={turn.clientRequestId}
                layout
                initial={reduceMotion ? false : { opacity: 0, y: 7, scale: 0.985 }}
                animate={{ opacity: 1, y: 0, scale: 1 }}
                exit={
                  reduceMotion
                    ? { opacity: 0 }
                    : { opacity: 0, x: -12, height: 0, marginTop: 0, marginBottom: 0 }
                }
                transition={
                  reduceMotion
                    ? { duration: 0.01 }
                    : {
                        layout: { type: "spring", stiffness: 480, damping: 38 },
                        default: { duration: 0.18, ease: "easeOut" },
                      }
                }
                className="flex max-w-full items-center gap-2 rounded-md px-2 py-1.5 text-[11px] text-cyan-100/80 hover:bg-cyan-300/[0.06]"
              >
                <span className="text-cyan-200/60">↳</span>
                <span className="min-w-0 flex-1 truncate">
                  {turn.regenerateMessageId ? "Regenerate reply: " : ""}
                  {turn.prompt}
                </span>
                <span className="shrink-0 text-[9px] font-semibold tracking-wide text-cyan-200/55 uppercase">
                  {queueStatusLabel(turn.status)}
                </span>
                {turn.clientRequestId === editingQueuedTurnId ? (
                  <button
                    type="button"
                    onClick={onCancelQueueEdit}
                    disabled={queueAction !== null}
                    className="shrink-0 text-cyan-100/75 transition hover:text-white disabled:cursor-wait disabled:opacity-50"
                  >
                    Cancel edit
                  </button>
                ) : null}
                {turn.status === "queued" && !editingQueuedTurnId && !turn.regenerateMessageId ? (
                  <button
                    type="button"
                    onClick={() => onEditQueuedTurn?.(turn.clientRequestId)}
                    disabled={queueAction !== null}
                    aria-label={`Edit queued message ${index + 1}`}
                    title="Remove this pending prompt from the queue and move it to the composer"
                    className="flex shrink-0 items-center gap-1 text-cyan-100/75 transition hover:text-white disabled:cursor-wait disabled:opacity-50"
                  >
                    <Pencil size={11} aria-hidden="true" /> Edit
                  </button>
                ) : null}
                {turn.status === "queued" && !editingQueuedTurnId ? (
                  <button
                    type="button"
                    onClick={() => onSteerQueuedTurn?.(turn.clientRequestId)}
                    disabled={queueAction !== null}
                    aria-label={`Steer queued message ${index + 1}`}
                    title="Send this queued prompt next"
                    className="shrink-0 text-cyan-100/65 transition hover:text-cyan-100 disabled:opacity-50"
                  >
                    ↳ Steer
                  </button>
                ) : null}
                {turn.status === "failed" ? (
                  <button
                    type="button"
                    onClick={() => onRetryFailedTurn?.(turn.clientRequestId)}
                    disabled={queueAction !== null}
                    aria-label="Retry prompt"
                    title="Retry this failed prompt"
                    className="shrink-0 font-semibold text-amber-100/80 transition hover:text-amber-50 disabled:cursor-wait disabled:opacity-50"
                  >
                    Retry
                  </button>
                ) : null}
                {turn.status !== "failed" ? (
                  <button
                    type="button"
                    onClick={() => onCancelQueuedTurn?.(turn.clientRequestId)}
                    disabled={queueAction !== null}
                    className="shrink-0 text-cyan-100/45 hover:text-red-200 disabled:opacity-50"
                    aria-label={`Remove queued message ${index + 1}`}
                    title="Remove from queue"
                  >
                    <Trash2 size={12} aria-hidden="true" />
                  </button>
                ) : null}
              </motion.div>
            ))}
          </AnimatePresence>
        </div>
      </div>
    </section>
  );
}
