"use client";

import { useEffect, useState } from "react";
import { FolderPlus, Laptop, Plug, PlugZap, ShieldAlert } from "lucide-react";

import { type BridgeStatusSnapshot, getElectronBridge } from "./types";

function ToggleRow({
  label,
  description,
  checked,
  disabled,
  onChange,
}: {
  label: string;
  description: string;
  checked: boolean;
  disabled: boolean;
  onChange: (next: boolean) => void;
}) {
  return (
    <label className="border-border bg-card flex cursor-pointer items-center justify-between gap-4 rounded-xl border px-4 py-3">
      <div>
        <div className="text-foreground text-sm font-medium">{label}</div>
        <div className="text-muted-foreground text-xs">{description}</div>
      </div>
      <input
        type="checkbox"
        checked={checked}
        disabled={disabled}
        onChange={(e) => onChange(e.target.checked)}
        className="accent-primary h-4 w-4 shrink-0"
      />
    </label>
  );
}

export function DesktopBridgeCard() {
  const [bridgeApi] = useState(() => getElectronBridge());
  const [status, setStatus] = useState<BridgeStatusSnapshot | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!bridgeApi) return;
    let mounted = true;
    void bridgeApi
      .getStatus()
      .then((snap) => {
        if (mounted) setStatus(snap);
      })
      .catch((err) => {
        if (mounted) setError(err instanceof Error ? err.message : "Failed to load bridge status.");
      });
    const unsubscribe = bridgeApi.onStatusChange((snap) => {
      if (mounted) setStatus(snap);
    });
    return () => {
      mounted = false;
      unsubscribe();
    };
  }, [bridgeApi]);

  if (!bridgeApi) {
    return (
      <div className="border-border bg-card rounded-2xl border p-6">
        <div className="flex items-start gap-3">
          <Laptop className="text-muted-foreground mt-0.5 h-5 w-5 shrink-0" />
          <div className="space-y-1">
            <h2 className="text-foreground text-base font-semibold">
              Available in AverQel Desktop
            </h2>
            <p className="text-muted-foreground text-sm">
              The Local Desktop Bridge opens an outbound WebSocket from the Electron desktop app so
              you never expose firewall ports. Open Settings &rarr; Desktop Bridge inside AverQel
              Desktop to configure shared folders, clipboard, screenshot, and allowed apps.
            </p>
          </div>
        </div>
      </div>
    );
  }

  const update = async (patch: Record<string, unknown>) => {
    setBusy(true);
    setError(null);
    try {
      setStatus(await bridgeApi.updateConfig(patch));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update bridge settings.");
    } finally {
      setBusy(false);
    }
  };

  const addFolder = async () => {
    setBusy(true);
    setError(null);
    try {
      setStatus(await bridgeApi.addSharedFolder());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to add shared folder.");
    } finally {
      setBusy(false);
    }
  };

  const toggleConnect = async () => {
    if (!status) return;
    setBusy(true);
    setError(null);
    try {
      if (status.connected) {
        setStatus(await bridgeApi.disconnect());
      } else {
        const token =
          typeof window !== "undefined" ? window.localStorage.getItem("access_token") ?? "" : "";
        setStatus(await bridgeApi.connect({ token }));
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to toggle bridge connection.");
    } finally {
      setBusy(false);
    }
  };

  const config = status?.config;

  return (
    <div className="space-y-4">
      <div className="border-border bg-card flex flex-wrap items-center justify-between gap-4 rounded-2xl border p-5">
        <div className="flex items-center gap-3">
          {status?.connected ? (
            <PlugZap className="h-5 w-5 text-emerald-500" />
          ) : (
            <Plug className="text-muted-foreground h-5 w-5" />
          )}
          <div>
            <div className="text-foreground text-sm font-semibold">
              Status: {status?.connected ? "Connected" : "Disconnected"}
            </div>
            <div className="text-muted-foreground text-xs">
              All capabilities start OFF until you explicitly enable them.
            </div>
          </div>
        </div>
        <button
          type="button"
          disabled={busy || !status}
          onClick={() => void toggleConnect()}
          className="bg-primary text-primary-foreground rounded-xl px-4 py-2 text-sm font-medium disabled:opacity-50"
        >
          {status?.connected ? "Disconnect" : "Connect Bridge"}
        </button>
      </div>

      {error || status?.lastError ? (
        <div className="flex items-center gap-2 rounded-xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-xs text-rose-600 dark:text-rose-300">
          <ShieldAlert className="h-4 w-4 shrink-0" />
          <span>{error ?? status?.lastError}</span>
        </div>
      ) : null}

      {config ? (
        <div className="space-y-3">
          <ToggleRow
            label="Enable Local Desktop Bridge"
            description="Allow outbound WebSocket connection to your AverQel API."
            checked={Boolean(config.enabled)}
            disabled={busy}
            onChange={(next) => void update({ enabled: next })}
          />
          <ToggleRow
            label="Allow clipboard access"
            description="Enables opt-in clipboard.read and clipboard.write."
            checked={Boolean(config.clipboardEnabled)}
            disabled={busy}
            onChange={(next) => void update({ clipboardEnabled: next })}
          />
          <ToggleRow
            label="Allow screenshots"
            description="Enables opt-in screenshot.capture of the primary display."
            checked={Boolean(config.screenshotEnabled)}
            disabled={busy}
            onChange={(next) => void update({ screenshotEnabled: next })}
          />
          <ToggleRow
            label="Allow file writes"
            description="Permits fs.write strictly inside approved shared folders."
            checked={Boolean(config.allowFileWrite)}
            disabled={busy}
            onChange={(next) => void update({ allowFileWrite: next })}
          />

          <div className="border-border bg-card space-y-3 rounded-xl border p-4">
            <div className="flex items-center justify-between gap-3">
              <div>
                <div className="text-foreground text-sm font-medium">Shared folders</div>
                <div className="text-muted-foreground text-xs">
                  Paths outside these folders are rejected with symlink containment checks.
                </div>
              </div>
              <button
                type="button"
                disabled={busy}
                onClick={() => void addFolder()}
                className="border-border text-foreground inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium disabled:opacity-50"
              >
                <FolderPlus className="h-3.5 w-3.5" />
                Add folder
              </button>
            </div>
            {config.sharedFolders?.length ? (
              <ul className="space-y-1.5 text-xs">
                {config.sharedFolders.map((folder) => (
                  <li
                    key={folder}
                    className="bg-muted/50 text-foreground rounded-lg px-3 py-1.5 font-mono"
                  >
                    {folder}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-muted-foreground text-xs">No shared folders approved yet.</p>
            )}
          </div>
        </div>
      ) : null}
    </div>
  );
}
