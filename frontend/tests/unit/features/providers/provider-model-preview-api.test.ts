import { beforeEach, describe, expect, it, vi } from "vitest";

const { fetchWithAuthMock } = vi.hoisted(() => ({ fetchWithAuthMock: vi.fn() }));

vi.mock("@/lib/api", () => ({ fetchWithAuth: fetchWithAuthMock }));

import { previewProviderModels, type PreviewProviderModelsInput } from "@/lib/api/providers-api";

function response(items: unknown[] = [], status = 200): Response {
  return new Response(
    JSON.stringify(status < 400 ? { items } : { error: { message: "Preview is busy." } }),
    { status, headers: { "Content-Type": "application/json" } },
  );
}

const payload: PreviewProviderModelsInput = {
  provider_type: "openai",
  api_base_url: "https://api.openai.com/v1",
  auth_mode: "api_key",
  api_key: "test-secret",
  supports_chat: true,
};

describe("provider model preview requests", () => {
  beforeEach(() => {
    fetchWithAuthMock.mockReset();
  });

  it("shares identical in-flight previews and suppresses the generic error toast", async () => {
    let resolveResponse!: (result: Response) => void;
    fetchWithAuthMock.mockReturnValue(
      new Promise<Response>((resolve) => {
        resolveResponse = resolve;
      }),
    );

    const first = previewProviderModels(payload);
    const duplicate = previewProviderModels({ ...payload });

    await Promise.resolve();
    expect(fetchWithAuthMock).toHaveBeenCalledTimes(1);
    expect(fetchWithAuthMock).toHaveBeenCalledWith(
      "/providers/models/preview",
      expect.objectContaining({ suppressErrorToast: true }),
    );

    resolveResponse(response());
    await expect(Promise.all([first, duplicate])).resolves.toEqual([[], []]);

    fetchWithAuthMock.mockResolvedValueOnce(response());
    await previewProviderModels(payload);
    expect(fetchWithAuthMock).toHaveBeenCalledTimes(2);
  });

  it("does not share requests that use different credentials", async () => {
    let resolveFirstResponse!: (result: Response) => void;
    fetchWithAuthMock
      .mockReturnValueOnce(
        new Promise<Response>((resolve) => {
          resolveFirstResponse = resolve;
        }),
      )
      .mockResolvedValueOnce(response());

    const first = previewProviderModels(payload);
    const second = previewProviderModels({ ...payload, api_key: "different-secret" });
    await Promise.resolve();
    expect(fetchWithAuthMock).toHaveBeenCalledTimes(1);

    resolveFirstResponse(response());
    await expect(Promise.all([first, second])).resolves.toEqual([[], []]);

    expect(fetchWithAuthMock).toHaveBeenCalledTimes(2);
  });

  it("clears a failed in-flight preview so the user can retry", async () => {
    fetchWithAuthMock.mockResolvedValueOnce(response([], 409)).mockResolvedValueOnce(response());

    await expect(previewProviderModels(payload)).rejects.toThrow("Preview is busy.");
    await expect(previewProviderModels(payload)).resolves.toEqual([]);

    expect(fetchWithAuthMock).toHaveBeenCalledTimes(2);
  });
});
