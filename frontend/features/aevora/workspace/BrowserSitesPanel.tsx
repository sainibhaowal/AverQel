"use client";

import { useEffect, useState } from "react";
import { motion, useReducedMotion } from "framer-motion";
import { X } from "lucide-react";
import { listBrowserSites, revokeBrowserSite } from "@/lib/api/browser-api";

export function BrowserSitesPanel() {
  const reduceMotion = useReducedMotion();
  const contentTransition = reduceMotion
    ? { duration: 0 }
    : { duration: 0.18, ease: [0.22, 1, 0.36, 1] as const };
  const [sites, setSites] = useState<{ site: string; created_at?: string | null }[]>([]);
  const [loading, setLoading] = useState(true);
  const [revoking, setRevoking] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    void listBrowserSites()
      .then((items) => {
        if (!active) return;
        setSites(items.map((item) => ({ site: item.site, created_at: item.created_at })));
        setError(null);
      })
      .catch((caught: unknown) => {
        if (!active) return;
        setError(
          caught instanceof Error
            ? `Unable to load approved browser sites: ${caught.message}`
            : "Unable to load approved browser sites.",
        );
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const handleRevoke = async (site: string) => {
    setRevoking(site);
    setNotice(null);
    try {
      await revokeBrowserSite(site);
      setSites((prev) => prev.filter((item) => item.site !== site));
      setNotice(`${site} revoked — active sessions on that site were closed.`);
    } catch (caught) {
      setError(
        caught instanceof Error
          ? `Unable to revoke ${site}: ${caught.message}`
          : `Unable to revoke ${site}.`,
      );
    } finally {
      setRevoking(null);
    }
  };

  return (
    <motion.div
      key="aevora-browser-sites-tab"
      initial={{ opacity: 0, y: reduceMotion ? 0 : 7 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, y: reduceMotion ? 0 : -5 }}
      transition={contentTransition}
      className="flex min-h-0 flex-1 flex-col overflow-y-auto p-4"
    >
      <div className="flex items-center justify-between mb-2">
        <div>
          <p className="text-muted-foreground font-mono text-[10px] font-bold tracking-wider uppercase">
            Approved isolated-browser sites
          </p>
          <p className="text-foreground text-sm font-semibold">
            Approved sites ({sites.length})
          </p>
        </div>
      </div>
      {error ? (
        <p className="rounded-lg border border-rose-400/25 bg-rose-500/10 px-3 py-2 text-xs text-rose-200 mb-3">
          {error}
        </p>
      ) : null}
      {notice ? (
        <p className="rounded-lg border border-emerald-400/25 bg-emerald-400/10 px-3 py-2 text-xs text-emerald-200 mb-3">
          {notice}
        </p>
      ) : null}
      {sites.length === 0 ? (
        <p className="text-muted-foreground text-xs">
          No approved isolated-browser sites yet. Approve a site when Aevora asks to open it in the
          isolated browser.
        </p>
      ) : (
        <ul className="divide-y divide-border/70">
          {sites.map((item) => {
            const created = item.created_at ? new Date(item.created_at).toLocaleDateString() : "";
            return (
              <li key={item.site} className="px-4 py-2.5">
                <div className="flex items-center justify-between gap-3">
                  <div className="min-w-0 flex-1">
                    <p className="text-foreground text-xs font-mono truncate" title={item.site}>
                      {item.site}
                    </p>
                    {created ? (
                      <p className="text-muted-foreground text-[10px]">Approved {created}</p>
                    ) : null}
                  </div>
                  <button
                    type="button"
                    disabled={revoking === item.site || loading}
                    onClick={() => void handleRevoke(item.site)}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-white/10 px-3 py-1.5 text-xs font-semibold text-white/65 transition hover:bg-white/10 disabled:cursor-wait disabled:opacity-50"
                  >
                    {revoking === item.site ? (
                      <span className="flex items-center gap-1 text-[10px]">Revoking…</span>
                    ) : (
                      <X size={12} />
                    )}
                  </button>
                </div>
              </li>
            );
          })}
        </ul>
      )}
      <p className="mt-4 text-[10px] text-muted-foreground">
        Revoking a site closes any active isolated-browser sessions on that site. Sites remain
        available for future per-site approval requests.
      </p>
    </motion.div>
  );
}
