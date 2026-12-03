import { render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { useEffect } from "react";

const fetchWithAuthMock = vi.fn();
const isDesktopEnvironmentMock = vi.fn(() => false);

vi.mock("@/lib/api", () => ({
  fetchWithAuth: (...args: unknown[]) => fetchWithAuthMock(...args),
  getAccessTokenExpiry: () => Date.now() + 300_000,
  getRequestTenantId: () => "tenant-1",
  invalidateAuthSession: vi.fn(),
  isDesktopEnvironment: () => isDesktopEnvironmentMock(),
  refreshAccessToken: vi.fn(),
  resetAuthSessionState: vi.fn(),
  shouldRefreshAccessToken: () => false,
}));

import { AuthProvider, useAuth } from "@/app/context/AuthContext";

const profile = {
  user_id: "user-1",
  tenant_id: "tenant-1",
  collection_code: "COLL-1",
  email: "user@example.com",
  roles: ["user"],
  display_name: "User",
  avatar: null,
  status: "active",
  created_at: "2026-01-01T00:00:00Z",
  last_login_at: null,
  totp_enabled: false,
  onboarding_completed: true,
};

function ProfileRefreshReader({ concurrent = false }: { concurrent?: boolean }) {
  const { user, refreshProfile } = useAuth();

  useEffect(() => {
    if (!concurrent || !user) return;
    void refreshProfile();
    void refreshProfile();
  }, [concurrent, refreshProfile, user]);

  return (
    <div>
      <span>{user?.email}</span>
      <button type="button" onClick={() => void refreshProfile()}>
        Refresh profile
      </button>
    </div>
  );
}

describe("AuthProvider profile loading", () => {
  beforeEach(() => {
    localStorage.clear();
    fetchWithAuthMock.mockReset();
    isDesktopEnvironmentMock.mockReturnValue(false);
    localStorage.setItem("averqel_token", "valid-token");
    localStorage.setItem(
      "averqel_user",
      JSON.stringify({
        id: "user-1",
        tenant_id: "tenant-1",
        email: "user@example.com",
        roles: ["user"],
      }),
    );
    fetchWithAuthMock.mockResolvedValue(
      new Response(JSON.stringify(profile), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
  });

  it("coalesces concurrent profile reads into one request", async () => {
    let resolveProfile!: (response: Response) => void;
    fetchWithAuthMock.mockImplementation(
      () => new Promise<Response>((resolve) => (resolveProfile = resolve)),
    );

    render(
      <AuthProvider>
        <ProfileRefreshReader concurrent />
      </AuthProvider>,
    );

    await waitFor(() => expect(screen.getByText("user@example.com")).toBeInTheDocument());
    resolveProfile(
      new Response(JSON.stringify(profile), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );

    await waitFor(() => expect(fetchWithAuthMock).toHaveBeenCalledTimes(1));
    expect(fetchWithAuthMock).toHaveBeenCalledWith("/auth/profile");
  });

  it("does not refresh again after a successful desktop bootstrap verification", async () => {
    isDesktopEnvironmentMock.mockReturnValue(true);

    render(
      <AuthProvider>
        <ProfileRefreshReader />
      </AuthProvider>,
    );

    await waitFor(() => expect(screen.getByText("user@example.com")).toBeInTheDocument());
    await waitFor(() => expect(fetchWithAuthMock).toHaveBeenCalledTimes(1));
  });
});
