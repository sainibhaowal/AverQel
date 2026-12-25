import { act, renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { useBrowserApprovalExpiry } from "@/hooks/use-browser-approval-expiry";

describe("useBrowserApprovalExpiry", () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  it("checks expiry after mount and marks the approval expired at its deadline", async () => {
    const now = new Date("2026-12-23T12:00:00.000Z");
    vi.useFakeTimers();
    vi.setSystemTime(now);

    const expiresAt = new Date(now.getTime() + 10_000).toISOString();
    const { result, unmount } = renderHook(() => useBrowserApprovalExpiry(expiresAt));

    expect(result.current).toEqual({ expired: false, checking: true });

    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(result.current).toEqual({ expired: false, checking: false });

    await act(async () => {
      await vi.advanceTimersByTimeAsync(10_000);
    });
    expect(result.current).toEqual({ expired: true, checking: false });

    unmount();
  });

  it("does not run a clock check when expiry is missing or invalid", () => {
    const { result, rerender } = renderHook(
      ({ expiresAt }: { expiresAt: string | undefined }) => useBrowserApprovalExpiry(expiresAt),
      { initialProps: { expiresAt: undefined as string | undefined } },
    );

    expect(result.current).toEqual({ expired: false, checking: false });

    rerender({ expiresAt: "not-a-date" });
    expect(result.current).toEqual({ expired: false, checking: false });
  });
});
