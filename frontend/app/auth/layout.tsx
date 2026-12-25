import Link from "next/link";
import type { ReactNode } from "react";
import AuthVideoBackground from "@/components/auth/AuthVideoBackground";
import AverQelExactBrand from "@/components/brand/AverQelExactBrand";

/**
 * Shared persistent layout for /auth/* routes so the animated background video
 * and brand lockup stay mounted when switching between Login and Sign Up.
 */
export default function AuthLayout({ children }: { children: ReactNode }) {
  return (
    <div
      className="dark mesh-bg relative flex min-h-[100svh] items-center justify-center overflow-hidden px-4 sm:px-6"
      style={{ colorScheme: "dark" }}
    >
      <AuthVideoBackground />
      <div className="pointer-events-none absolute inset-0">
        <div className="bg-primary/10 absolute top-[20%] right-[-10%] h-[40%] w-[40%] rounded-full blur-[120px]" />
        <div className="bg-accent/10 absolute bottom-[20%] left-[-10%] h-[40%] w-[40%] rounded-full blur-[120px]" />
      </div>

      <div className="relative z-10 w-full max-w-md">
        <div className="mb-10 flex justify-center">
          <Link href="/" prefetch={false} className="login-brand-lockup">
            <AverQelExactBrand />
          </Link>
        </div>

        {children}
      </div>
    </div>
  );
}
