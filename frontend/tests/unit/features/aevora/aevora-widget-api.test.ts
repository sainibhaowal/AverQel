import { describe, expect, it, vi } from "vitest";

const { fetchWithAuthMock } = vi.hoisted(() => ({ fetchWithAuthMock: vi.fn() }));

vi.mock("@/lib/api", () => ({ fetchWithAuth: fetchWithAuthMock }));

import { saveAevoraFile } from "@/app/dashboard/aevora/_lib/api";

describe("Aevora widget workspace API", () => {
  it("sends generated widget HTML to the authenticated Aevora files route", async () => {
    const saved = { filename: "widget-123.html", content: "<html>widget</html>" };
    fetchWithAuthMock.mockResolvedValueOnce({ ok: true, json: async () => saved });

    await expect(saveAevoraFile("widget-123.html", saved.content)).resolves.toEqual(saved);
    expect(fetchWithAuthMock).toHaveBeenCalledWith("/voice/aevora/files/widget-123.html", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ content: saved.content }),
    });
  });

  it("returns null when the workspace API rejects a generated file", async () => {
    fetchWithAuthMock.mockResolvedValueOnce({ ok: false });

    await expect(saveAevoraFile("widget-123.html", "<html />")).resolves.toBeNull();
  });
});
