export type DeepSpaceScrollCheckpoint = {
  messageId: string | null;
  messageOffset: number;
  atBottom: boolean;
};

const STORAGE_PREFIX = "averqel_deepspace_scroll_checkpoint_v1:";

export function scrollCheckpointStorageKey(conversationId: string): string {
  return `${STORAGE_PREFIX}${conversationId}`;
}

export function readDeepSpaceScrollCheckpoint(
  storage: Pick<Storage, "getItem"> | null | undefined,
  conversationId: string,
): DeepSpaceScrollCheckpoint | null {
  if (!storage || !conversationId) return null;

  try {
    const raw = storage.getItem(scrollCheckpointStorageKey(conversationId));
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<DeepSpaceScrollCheckpoint>;
    if (
      (parsed.messageId !== null && typeof parsed.messageId !== "string") ||
      typeof parsed.messageOffset !== "number" ||
      !Number.isFinite(parsed.messageOffset) ||
      typeof parsed.atBottom !== "boolean"
    ) {
      return null;
    }

    return {
      messageId: parsed.messageId ?? null,
      messageOffset: Math.max(-2000, Math.min(2000, parsed.messageOffset)),
      atBottom: parsed.atBottom,
    };
  } catch {
    return null;
  }
}

export function writeDeepSpaceScrollCheckpoint(
  storage: Pick<Storage, "setItem"> | null | undefined,
  conversationId: string,
  checkpoint: DeepSpaceScrollCheckpoint,
): void {
  if (!storage || !conversationId) return;

  try {
    storage.setItem(
      scrollCheckpointStorageKey(conversationId),
      JSON.stringify({
        messageId: checkpoint.messageId,
        messageOffset: Math.max(-2000, Math.min(2000, checkpoint.messageOffset)),
        atBottom: checkpoint.atBottom,
      }),
    );
  } catch {
    // Browser storage can be unavailable or full. Scroll restoration is an
    // enhancement and must never block the chat surface.
  }
}
