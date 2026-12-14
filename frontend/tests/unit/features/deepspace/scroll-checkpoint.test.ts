import { describe, expect, it } from "vitest";

import {
  readDeepSpaceScrollCheckpoint,
  scrollCheckpointStorageKey,
  writeDeepSpaceScrollCheckpoint,
} from "@/app/dashboard/deepspace/_lib/scroll-checkpoint";

describe("DeepSpace scroll checkpoints", () => {
  it("round-trips a conversation anchor without storing message content", () => {
    const storage = new Map<string, string>();
    const adapter = {
      getItem: (key: string) => storage.get(key) ?? null,
      setItem: (key: string, value: string) => {
        storage.set(key, value);
      },
    };

    writeDeepSpaceScrollCheckpoint(adapter, "conversation-1", {
      messageId: "message-7",
      messageOffset: 184,
      atBottom: false,
    });

    expect(readDeepSpaceScrollCheckpoint(adapter, "conversation-1")).toEqual({
      messageId: "message-7",
      messageOffset: 184,
      atBottom: false,
    });
    expect(storage.get(scrollCheckpointStorageKey("conversation-1"))).not.toContain(
      "private message",
    );
  });

  it("rejects malformed checkpoints and clamps unsafe offsets", () => {
    const storage = new Map<string, string>([
      [scrollCheckpointStorageKey("bad"), JSON.stringify({ messageOffset: "100" })],
      [
        scrollCheckpointStorageKey("large"),
        JSON.stringify({ messageId: "message-1", messageOffset: 9999, atBottom: true }),
      ],
    ]);
    const adapter = {
      getItem: (key: string) => storage.get(key) ?? null,
      setItem: () => {},
    };

    expect(readDeepSpaceScrollCheckpoint(adapter, "bad")).toBeNull();
    expect(readDeepSpaceScrollCheckpoint(adapter, "large")).toEqual({
      messageId: "message-1",
      messageOffset: 2000,
      atBottom: true,
    });
  });
});
