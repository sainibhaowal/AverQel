import { beforeEach, describe, expect, it, vi } from "vitest";

const { fetchWithAuthMock } = vi.hoisted(() => ({ fetchWithAuthMock: vi.fn() }));

vi.mock("@/lib/api", () => ({ fetchWithAuth: fetchWithAuthMock }));

import { refreshProviderModels } from "@/lib/api/providers-api";

function response(items: unknown[] = [], status = 200): Response {
  return new Response(
    JSON.stringify(
      status < 400 ? { items } : { error: { message: "Provider model refresh is already busy." } },
    ),
    { status, headers: { "Content-Type": "application/json" } },
  );
}

describe("provider model refresh requests", () => {
  beforeEach(() => {
    fetchWithAuthMock.mockReset();
  });

  it("shares concurrent refreshes for the same provider", async () => {
    const models = [{ model_name: "example-model" }];
    let resolveResponse!: (result: Response) => void;
    fetchWithAuthMock.mockReturnValue(
      new Promise<Response>((resolve) => {
        resolveResponse = resolve;
      }),
    );

    const first = refreshProviderModels("provider-1");
    const duplicate = refreshProviderModels("provider-1");

    expect(duplicate).toBe(first);
    await Promise.resolve();
    expect(fetchWithAuthMock).toHaveBeenCalledTimes(1);
    expect(fetchWithAuthMock).toHaveBeenCalledWith(
      "/providers/provider-1/models/refresh",
      expect.objectContaining({ method: "POST" }),
    );

    resolveResponse(response(models));
    await expect(Promise.all([first, duplicate])).resolves.toEqual([models, models]);

    fetchWithAuthMock.mockResolvedValueOnce(response(models));
    await expect(refreshProviderModels("provider-1")).resolves.toEqual(models);
    expect(fetchWithAuthMock).toHaveBeenCalledTimes(2);
  });

  it("allows a retry after a failed refresh", async () => {
    fetchWithAuthMock.mockResolvedValueOnce(response([], 409)).mockResolvedValueOnce(response());

    await expect(refreshProviderModels("provider-2")).rejects.toThrow(
      "Provider model refresh is already busy.",
    );
    await expect(refreshProviderModels("provider-2")).resolves.toEqual([]);

    expect(fetchWithAuthMock).toHaveBeenCalledTimes(2);
  });
});
