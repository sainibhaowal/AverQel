import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { vi } from "vitest";

import AuditLogsPage from "@/app/dashboard/admin/audit-logs/page";

const fetchWithAuthMock = vi.fn();

vi.mock("@/lib/api", () => ({
  fetchWithAuth: (...args: unknown[]) => fetchWithAuthMock(...args),
}));

function auditPage(items: unknown[], nextCursor: string | null = null) {
  return {
    ok: true,
    json: async () => ({
      items,
      page: {
        next_cursor: nextCursor,
        has_more: nextCursor !== null,
      },
    }),
  };
}

function auditLog(id: string, action: string, status = "success") {
  return {
    id,
    tenant_id: "tenant-1",
    action,
    actor_user_id: "user-1",
    resource_type: "document",
    resource_id: id === "log-1" ? "doc-1" : null,
    status,
    trace_id: `trace-${id}`,
    created_at: "2026-03-31T00:00:00Z",
    ip_address: "203.0.113.7",
    details: { message_content: "private support content" },
  };
}

describe("audit logs page", () => {
  beforeEach(() => {
    fetchWithAuthMock.mockReset();
  });

  it("checks platform-admin access before loading and renders authorized audit logs", async () => {
    fetchWithAuthMock.mockImplementation(async (path: unknown) => {
      if (path === "/admin/access") {
        return { ok: true, json: async () => ({ allowed: true, reason: null }) };
      }
      return auditPage([auditLog("log-1", "documents.upload")]);
    });

    render(<AuditLogsPage />);

    const badge = await screen.findByText("success");
    expect(badge.className).toContain("text-green-500");
    fireEvent.click(screen.getByText("documents.upload"));
    expect(screen.getByText("doc-1")).toBeInTheDocument();
    expect(screen.queryByText("203.0.113.7")).not.toBeInTheDocument();
    expect(screen.queryByText(/private support content/i)).not.toBeInTheDocument();
    expect(fetchWithAuthMock).toHaveBeenCalledWith("/admin/access");
    expect(fetchWithAuthMock).toHaveBeenCalledWith("/admin/audit-logs?limit=50");
  });

  it("does not call the protected audit endpoint when platform access is denied", async () => {
    fetchWithAuthMock.mockResolvedValueOnce({
      ok: true,
      json: async () => ({ allowed: false, reason: "PLATFORM_ADMIN_ALLOWLIST_REQUIRED" }),
    });

    render(<AuditLogsPage />);

    expect(
      await screen.findByText(/not configured in the deployment’s platform-admin allowlist/i),
    ).toBeInTheDocument();
    expect(fetchWithAuthMock).toHaveBeenCalledTimes(1);
    expect(fetchWithAuthMock).toHaveBeenCalledWith("/admin/access");
  });

  it("shows a permission-specific message without logging an expected 403", async () => {
    const consoleError = vi.spyOn(console, "error").mockImplementation(() => undefined);
    fetchWithAuthMock.mockImplementation(async (path: unknown) => {
      if (path === "/admin/access") {
        return { ok: true, json: async () => ({ allowed: true, reason: null }) };
      }
      return {
        ok: false,
        status: 403,
        json: async () => ({
          error: {
            details: { missing_permissions: ["admin:audit_logs:read"] },
          },
        }),
      };
    });

    render(<AuditLogsPage />);

    expect(await screen.findByText("Audit Permission Required")).toBeInTheDocument();
    expect(screen.getByText(/admin:audit_logs:read permission/i)).toBeInTheDocument();
    expect(consoleError).not.toHaveBeenCalled();
    consoleError.mockRestore();
  });

  it("loads the next page through the existing cursor API", async () => {
    let auditRequestCount = 0;
    fetchWithAuthMock.mockImplementation(async (path: unknown) => {
      if (path === "/admin/access") {
        return { ok: true, json: async () => ({ allowed: true, reason: null }) };
      }
      auditRequestCount += 1;
      return auditRequestCount === 1
        ? auditPage([auditLog("log-1", "documents.upload")], "cursor-2")
        : auditPage([auditLog("log-2", "admin.audit_logs.read", "failed")]);
    });

    render(<AuditLogsPage />);

    await screen.findByText("documents.upload");
    fireEvent.click(screen.getByRole("button", { name: /load more records/i }));

    await waitFor(() => {
      expect(fetchWithAuthMock).toHaveBeenCalledWith(
        "/admin/audit-logs?limit=50&cursor=cursor-2",
      );
    });
    expect(await screen.findByText("admin.audit_logs.read")).toBeInTheDocument();
  });
});
