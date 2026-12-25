"use client";

import { useEffect } from "react";

export default function GlobalError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    console.error("Root layout error boundary caught an error:", error);
  }, [error]);

  return (
    <html lang="en">
      <body className="bg-background text-foreground flex min-h-[100svh] items-center justify-center p-6 font-sans">
        <main className="border-border bg-card flex w-full max-w-md flex-col items-center rounded-xl border p-8 text-center shadow-xl">
          <h1 className="mb-2 text-2xl font-bold tracking-tight">Application error</h1>
          <p className="text-muted-foreground mb-6 max-w-sm text-sm">
            A critical error interrupted the application layout. You can try reloading this view.
          </p>
          {error.digest ? (
            <p className="text-muted-foreground mb-6 font-mono text-xs">Ref: {error.digest}</p>
          ) : null}
          <button
            type="button"
            onClick={() => reset()}
            className="bg-primary text-primary-foreground hover:bg-primary/90 rounded-lg px-5 py-2.5 text-sm font-semibold transition-colors"
          >
            Try again
          </button>
        </main>
      </body>
    </html>
  );
}
