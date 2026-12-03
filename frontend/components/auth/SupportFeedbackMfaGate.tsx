"use client";

import Link from "next/link";
import { useAuth } from "@/app/context/AuthContext";

export default function SupportFeedbackMfaGate({
  children,
}: {
  children: React.ReactNode;
}) {
  const { loading, profileReady, user, logout } = useAuth();

  if (loading || (user && !profileReady)) {
    return (
      <div className="text-muted-foreground flex min-h-64 items-center justify-center text-sm">
        Checking account security…
      </div>
    );
  }

  if (!user) return children;

  if (!user.totp_enabled) {
    return (
      <section className="border-border bg-card mx-auto mt-8 max-w-2xl rounded-2xl border p-6">
        <h1 className="text-body text-lg font-semibold">Set up 2FA to continue</h1>
        <p className="text-muted-foreground mt-2 text-sm">
          Support and Share Feedback require an authenticator app. Set up 2FA in Account Security,
          then return here.
        </p>
        <Link
          className="bg-primary text-primary-foreground mt-5 inline-flex rounded-lg px-4 py-2 text-sm font-medium"
          href="/dashboard/settings/profile"
        >
          Open Account Security
        </Link>
      </section>
    );
  }

  if (!user.mfa_verified) {
    return (
      <section className="border-border bg-card mx-auto mt-8 max-w-2xl rounded-2xl border p-6">
        <h1 className="text-body text-lg font-semibold">Verify 2FA to continue</h1>
        <p className="text-muted-foreground mt-2 text-sm">
          This sign-in session has not been verified with your authenticator. Sign out and sign in
          again, then enter the code from your authenticator app.
        </p>
        <button
          className="bg-primary text-primary-foreground mt-5 inline-flex rounded-lg px-4 py-2 text-sm font-medium"
          onClick={async () => {
            await logout();
            window.location.assign("/auth/login");
          }}
          type="button"
        >
          Sign out and go to sign in
        </button>
      </section>
    );
  }

  return children;
}
