import Link from "next/link";
import { ArrowLeft, Compass } from "lucide-react";
import AverQelLogo from "@/components/brand/AverQelLogo";

export default function NotFound() {
  return (
    <main className="bg-background flex min-h-[100svh] w-full flex-col items-center justify-center p-6">
      <div className="absolute top-8 left-8">
        <AverQelLogo />
      </div>

      <section className="glass-card flex w-full max-w-md flex-col items-center p-8 text-center shadow-2xl">
        <div className="bg-muted text-muted-foreground mb-6 flex h-16 w-16 items-center justify-center rounded-lg">
          <Compass size={32} aria-hidden="true" />
        </div>

        <h1 className="text-foreground mb-2 text-2xl font-bold tracking-tight">Page not found</h1>
        <p className="text-muted-foreground mb-6 max-w-sm text-sm">
          The page you requested does not exist or may have moved.
        </p>

        <Link
          href="/dashboard"
          className="bg-primary hover:bg-primary/90 text-primary-foreground shadow-primary/20 flex items-center gap-2 rounded-lg px-6 py-3 text-sm font-semibold shadow-lg transition-all"
        >
          <ArrowLeft size={16} aria-hidden="true" />
          Back to dashboard
        </Link>
      </section>
    </main>
  );
}
