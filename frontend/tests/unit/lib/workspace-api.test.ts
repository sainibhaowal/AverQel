import { beforeEach, describe, expect, it, vi } from "vitest";

const { fetchWithAuthMock } = vi.hoisted(() => ({
  fetchWithAuthMock: vi.fn(),
}));

vi.mock("@/lib/api", () => ({ fetchWithAuth: fetchWithAuthMock }));

import { workspaceApi } from "@/lib/api/workspace-api";

describe("workspace briefing schedule API", () => {
  beforeEach(() => {
    fetchWithAuthMock.mockReset();
  });

  it("treats the DELETE endpoint's empty 204 response as a successful removal", async () => {
    fetchWithAuthMock.mockResolvedValue(new Response(null, { status: 204 }));

    await expect(workspaceApi.deleteBriefingSchedule()).resolves.toEqual({ deleted: true });
    expect(fetchWithAuthMock).toHaveBeenCalledWith("/api/v1/workspace/briefing/schedule", {
      method: "DELETE",
    });
  });
});
