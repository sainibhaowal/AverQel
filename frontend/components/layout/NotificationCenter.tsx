"use client";

import { AnimatePresence, motion } from "framer-motion";
import {
  Bell,
  BellRing,
  Check,
  CheckCheck,
  ChevronRight,
  Link2Off,
  MessageSquareText,
  Moon,
  Settings,
  ShieldAlert,
  FileWarning,
  Trash2,
  UserMinus,
  Users,
  X,
  Zap,
} from "lucide-react";
import Image from "next/image";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import toast from "react-hot-toast";
import { fetchWithAuth } from "@/lib/api";
import AverQelLoading from "@/components/ui/AverQelLoading";
import AverQelLogo from "@/components/brand/AverQelLogo";
import DeepSpaceMark from "@/components/brand/DeepSpaceMark";
import QelConnectMark from "@/components/brand/QelConnectMark";
import { NotificationCard } from "@/components/ui/notification-card";
import { useVisibilityAwareInterval } from "@/hooks/useVisibilityAwareInterval";

type NotificationItem = {
  id: string;
  source: NotificationSource;
  collection_id: string | null;
  collection_name: string;
  href?: string | null;
  event_domain?: string;
  event_type: string;
  message: string;
  created_at: string;
  read_at: string | null;
};

type NotificationSource = "collection" | "application";
type NotificationFeedFailure = {
  source: NotificationSource;
  reason: string;
};

const POLL_INTERVAL_MS = 15_000;
const MAX_POLL_INTERVAL_MS = 120_000;

function describeFeedFailure(
  source: NotificationSource,
  result: PromiseSettledResult<Response>,
): NotificationFeedFailure {
  if (result.status === "fulfilled") {
    return { source, reason: `HTTP ${result.value.status}` };
  }
  return {
    source,
    reason:
      result.reason instanceof Error && result.reason.name === "ApiRequestTimeoutError"
        ? "timed out"
        : "request failed",
  };
}

function formatWhen(value: string, now: number | null) {
  const date = new Date(value);
  if (now === null) return date.toISOString();
  // Use the client clock captured after hydration. Calling Date.now() while
  // rendering makes server HTML and the first browser render disagree.
  const diffMin = Math.round((now - date.getTime()) / 60_000);
  if (diffMin < 1) return "Just now";
  if (diffMin < 60) return `${diffMin}m ago`;
  if (diffMin < 24 * 60) return `${Math.round(diffMin / 60)}h ago`;
  return date.toLocaleString([], {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

function getNotificationIcon(eventType: string) {
  if (eventType.startsWith("ticket_") || eventType.startsWith("feedback_"))
    return MessageSquareText;
  if (eventType.includes("failed") || eventType.includes("error")) return FileWarning;
  if (eventType.includes("security")) return ShieldAlert;
  if (eventType === "member_left") return UserMinus;
  if (eventType === "collection_deleted" || eventType === "collection_removed") return Link2Off;
  if (eventType === "agent_intervention") return Zap;
  return Users;
}

function renderNotificationLogo(item: NotificationItem) {
  const domain = String(item.event_domain || "").toLowerCase();
  const eventType = String(item.event_type || "").toLowerCase();
  const text = `${item.collection_name || ""} ${item.message || ""}`.toLowerCase();

  if (domain === "deepspace" || eventType.includes("deepspace") || text.includes("deepspace")) {
    return (
      <DeepSpaceMark
        size={20}
        visualScale={1.25}
        source="/DeepSpace Logo/DeepSpace_Logo_Only_NoBlack_Exact.svg"
      />
    );
  }
  if (domain === "aevora" || eventType.includes("aevora") || text.includes("aevora")) {
    return (
      <Image
        src="/aevora/logo.png"
        alt="Aevora"
        width={20}
        height={20}
        className="h-5 w-5 object-contain"
      />
    );
  }
  if (
    item.source === "collection" ||
    domain === "collections" ||
    eventType.startsWith("collection_")
  ) {
    return <QelConnectMark size={20} />;
  }
  const Icon = getNotificationIcon(item.event_type);
  if (Icon === Users) {
    return <AverQelLogo size="nav" showWordmark={false} />;
  }
  return <Icon size={16} />;
}

export default function NotificationCenter() {
  const router = useRouter();
  const pathname = usePathname();
  const [mounted, setMounted] = useState(false);
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);
  const [notifications, setNotifications] = useState<NotificationItem[]>([]);
  const [olderAvailable, setOlderAvailable] = useState({ collection: false, application: false });
  const [loadingOlder, setLoadingOlder] = useState(false);
  const [failedFeeds, setFailedFeeds] = useState<NotificationFeedFailure[]>([]);
  const [pollIntervalMs, setPollIntervalMs] = useState(POLL_INTERVAL_MS);
  const [offsets, setOffsets] = useState({ collection: 0, application: 0 });
  const [now, setNow] = useState<number | null>(null);
  const [bellDockPulse, setBellDockPulse] = useState(false);
  const [quietHoursPill, setQuietHoursPill] = useState<{
    active: boolean;
    endLabel: string;
  } | null>(null);
  const notificationsRequestInFlight = useRef(false);
  const failureStreakRef = useRef(0);
  const dismissedKeysRef = useRef(new Set<string>());
  const hasHydratedFeedRef = useRef(false);
  const seenNotificationKeysRef = useRef<Set<string>>(new Set());

  useEffect(() => {
    if (!open) return;
    let active = true;
    void fetchWithAuth("/notifications/preferences", { timeoutMs: 8_000 })
      .then(async (res) => {
        if (!res.ok || !active) return;
        const data = (await res.json()) as {
          quiet_hours_enabled?: boolean;
          quiet_hours_end?: number;
          quiet_hours_status?: { active?: boolean } | null;
        };
        if (!active) return;
        const endHour =
          typeof data.quiet_hours_end === "number" ? data.quiet_hours_end : 8;
        setQuietHoursPill({
          active: Boolean(data.quiet_hours_enabled && data.quiet_hours_status?.active),
          endLabel: `${String(endHour).padStart(2, "0")}:00`,
        });
      })
      .catch(() => {
        // Quiet hours indicator is advisory inside the drawer.
      });
    return () => {
      active = false;
    };
  }, [open]);

  const unreadCount = useMemo(
    () => notifications.filter((item) => item.read_at === null).length,
    [notifications],
  );
  const failedFeedLabels = failedFeeds.map(
    ({ source, reason }) =>
      `${source === "collection" ? "Qel Connect updates" : "workspace updates"} (${reason})`,
  );

  const loadNotifications = async (options?: { silent?: boolean }) => {
    if (notificationsRequestInFlight.current) return;
    notificationsRequestInFlight.current = true;
    if (!options?.silent && notifications.length === 0) setLoading(true);
    try {
      const [collectionResult, applicationResult] = await Promise.allSettled([
        fetchWithAuth("/collections/notifications?offset=0", {
          timeoutMs: 10_000,
        }) as Promise<Response>,
        fetchWithAuth("/notifications?limit=50&offset=0", {
          timeoutMs: 10_000,
        }) as Promise<Response>,
      ]);
      const loaded: NotificationItem[] = [];
      const failures: NotificationFeedFailure[] = [];
      if (collectionResult.status === "fulfilled" && collectionResult.value.ok) {
        try {
          const records = (await collectionResult.value.json()) as Omit<
            NotificationItem,
            "source"
          >[];
          if (!Array.isArray(records)) throw new TypeError("Invalid collection feed response");
          loaded.push(...records.map((item) => ({ ...item, source: "collection" as const })));
          setOffsets((current) => ({
            ...current,
            collection: Math.max(current.collection, records.length),
          }));
          setOlderAvailable((current) => ({ ...current, collection: records.length === 30 }));
        } catch {
          failures.push({ source: "collection", reason: "invalid response" });
        }
      } else {
        failures.push(describeFeedFailure("collection", collectionResult));
      }
      if (applicationResult.status === "fulfilled" && applicationResult.value.ok) {
        try {
          const records = (await applicationResult.value.json()) as Array<{
            id: string;
            event_domain: string;
            event_type: string;
            title: string;
            message: string;
            href: string;
            created_at: string;
            read_at: string | null;
          }>;
          if (!Array.isArray(records)) throw new TypeError("Invalid application feed response");
          setOffsets((current) => ({
            ...current,
            application: Math.max(current.application, records.length),
          }));
          setOlderAvailable((current) => ({
            ...current,
            application: applicationResult.value.headers.get("X-Has-More") === "true",
          }));
          loaded.push(
            ...records.map((item) => ({
              ...item,
              source: "application" as const,
              collection_id: null,
              collection_name: item.title,
            })),
          );
        } catch {
          failures.push({ source: "application", reason: "invalid response" });
        }
      } else {
        failures.push(describeFeedFailure("application", applicationResult));
      }
      setFailedFeeds(failures);
      if (failures.length > 0) {
        failureStreakRef.current += 1;
        setPollIntervalMs(
          Math.min(
            POLL_INTERVAL_MS * 2 ** Math.min(failureStreakRef.current, 3),
            MAX_POLL_INTERVAL_MS,
          ),
        );
        if (!options?.silent) {
          console.warn("Notification feeds could not all be refreshed.", {
            failedFeeds: failures,
          });
          toast.error("Some notifications could not be refreshed. Try again shortly.");
        }
      } else {
        failureStreakRef.current = 0;
        setPollIntervalMs(POLL_INTERVAL_MS);
      }
      loaded.sort((left, right) => Date.parse(right.created_at) - Date.parse(left.created_at));
      const firstPageKeys = new Set(loaded.map((item) => `${item.source}:${item.id}`));

      if (!hasHydratedFeedRef.current) {
        hasHydratedFeedRef.current = true;
        loaded.forEach((item) => seenNotificationKeysRef.current.add(`${item.source}:${item.id}`));
      } else {
        const newlyArrived = loaded.filter((item) => {
          const key = `${item.source}:${item.id}`;
          if (seenNotificationKeysRef.current.has(key) || dismissedKeysRef.current.has(key)) {
            return false;
          }
          seenNotificationKeysRef.current.add(key);
          return item.read_at === null;
        });
        if (newlyArrived.length > 0) {
          const newest = newlyArrived[0]!;
          toast(`${newest.collection_name}\n${newest.message}`, { duration: 4000 });
          setBellDockPulse(true);
          window.setTimeout(() => setBellDockPulse(false), 1800);
        }
      }
      setNotifications((current) => {
        const preservedOlder = current.filter((item) => {
          const key = `${item.source}:${item.id}`;
          return !firstPageKeys.has(key) && !dismissedKeysRef.current.has(key);
        });
        const combined = [...loaded, ...preservedOlder].filter(
          (item) => !dismissedKeysRef.current.has(`${item.source}:${item.id}`),
        );
        const unique = [
          ...new Map(combined.map((item) => [`${item.source}:${item.id}`, item])).values(),
        ];
        unique.sort((left, right) => Date.parse(right.created_at) - Date.parse(left.created_at));
        return unique;
      });
    } catch (error) {
      setFailedFeeds([
        { source: "collection", reason: "request failed" },
        { source: "application", reason: "request failed" },
      ]);
      failureStreakRef.current += 1;
      setPollIntervalMs(
        Math.min(
          POLL_INTERVAL_MS * 2 ** Math.min(failureStreakRef.current, 3),
          MAX_POLL_INTERVAL_MS,
        ),
      );
      if (!options?.silent) {
        console.warn("Notification refresh failed unexpectedly.", {
          errorType: error instanceof Error ? error.name : "unknown",
        });
        toast.error("Notifications could not be refreshed. Try again shortly.");
      }
    } finally {
      if (!options?.silent) setLoading(false);
      notificationsRequestInFlight.current = false;
    }
  };

  const loadNotificationsRef = useRef(loadNotifications);
  useEffect(() => {
    loadNotificationsRef.current = loadNotifications;
  });

  const loadOlderNotifications = async () => {
    if (loadingOlder || (!olderAvailable.collection && !olderAvailable.application)) return;
    setLoadingOlder(true);
    try {
      const [collectionResult, applicationResult] = await Promise.allSettled([
        olderAvailable.collection
          ? (fetchWithAuth(`/collections/notifications?offset=${offsets.collection}`, {
              timeoutMs: 10_000,
            }) as Promise<Response>)
          : Promise.resolve(null),
        olderAvailable.application
          ? (fetchWithAuth(`/notifications?limit=50&offset=${offsets.application}`, {
              timeoutMs: 10_000,
            }) as Promise<Response>)
          : Promise.resolve(null),
      ]);
      const older: NotificationItem[] = [];
      let partialFailure = false;
      if (collectionResult.status === "fulfilled" && collectionResult.value?.ok) {
        const records = (await collectionResult.value.json()) as Omit<NotificationItem, "source">[];
        older.push(...records.map((item) => ({ ...item, source: "collection" as const })));
        setOffsets((current) => ({ ...current, collection: current.collection + records.length }));
        setOlderAvailable((current) => ({ ...current, collection: records.length === 30 }));
      } else if (olderAvailable.collection) {
        partialFailure = true;
      }
      if (applicationResult.status === "fulfilled" && applicationResult.value?.ok) {
        const records = (await applicationResult.value.json()) as Array<{
          id: string;
          event_domain: string;
          event_type: string;
          title: string;
          message: string;
          href: string;
          created_at: string;
          read_at: string | null;
        }>;
        older.push(
          ...records.map((item) => ({
            ...item,
            source: "application" as const,
            collection_id: null,
            collection_name: item.title,
          })),
        );
        setOffsets((current) => ({
          ...current,
          application: current.application + 50,
        }));
        setOlderAvailable((current) => ({
          ...current,
          application: applicationResult.value?.headers.get("X-Has-More") === "true",
        }));
      } else if (olderAvailable.application) {
        partialFailure = true;
      }
      setNotifications((current) => {
        const combined = [...current, ...older].filter(
          (item) => !dismissedKeysRef.current.has(`${item.source}:${item.id}`),
        );
        const unique = [
          ...new Map(combined.map((item) => [`${item.source}:${item.id}`, item])).values(),
        ];
        unique.sort((left, right) => Date.parse(right.created_at) - Date.parse(left.created_at));
        return unique;
      });
      if (partialFailure) toast.error("Some older notifications could not be loaded. Try again.");
    } catch (error) {
      console.error(error);
      toast.error("Could not load older notifications.");
    } finally {
      setLoadingOlder(false);
    }
  };

  useEffect(() => {
    queueMicrotask(() => {
      setMounted(true);
      setNow(Date.now());
      void loadNotificationsRef.current();
    });
  }, []);

  useVisibilityAwareInterval(() => void loadNotifications({ silent: true }), pollIntervalMs);

  useEffect(() => {
    queueMicrotask(() => setOpen(false));
  }, [pathname]);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpen(false);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open]);

  const markRead = async (notificationId: string) => {
    const item = notifications.find((entry) => entry.id === notificationId);
    if (!item || item.read_at) return;
    const path = item.source === "application" ? "/notifications" : "/collections/notifications";
    setBusy(`${item.source}:${notificationId}`);
    try {
      const res = (await fetchWithAuth(`${path}/${notificationId}/read`, {
        method: "POST",
      })) as Response;
      if (!res.ok) throw new Error(`Failed to mark notification read (${res.status})`);
      const response = (await res.json()) as Omit<NotificationItem, "source"> & { title?: string };
      const updated = {
        ...response,
        source: item.source,
        collection_id: item.source === "application" ? null : response.collection_id,
        collection_name:
          item.source === "application"
            ? (response.title ?? item.collection_name)
            : response.collection_name,
      } as NotificationItem;
      setNotifications((current) =>
        current.map((entry) =>
          entry.id === updated.id && entry.source === updated.source ? updated : entry,
        ),
      );
    } catch (error) {
      console.error(error);
      toast.error("Failed to mark notification as read.");
    } finally {
      setBusy(null);
    }
  };

  const clearOne = async (notificationId: string) => {
    const item = notifications.find((entry) => entry.id === notificationId);
    if (!item) return;
    const path = item.source === "application" ? "/notifications" : "/collections/notifications";
    setBusy(`${item.source}:${notificationId}`);
    try {
      const res = (await fetchWithAuth(`${path}/${notificationId}`, {
        method: "DELETE",
      })) as Response;
      if (!res.ok) throw new Error(`Failed to clear notification (${res.status})`);
      dismissedKeysRef.current.add(`${item.source}:${notificationId}`);
      setNotifications((current) =>
        current.filter((entry) => !(entry.id === notificationId && entry.source === item.source)),
      );
    } catch (error) {
      console.error(error);
      toast.error("Failed to clear notification.");
    } finally {
      setBusy(null);
    }
  };

  const markAllRead = async () => {
    setBusy("all-read");
    try {
      const results = await Promise.all([
        fetchWithAuth("/collections/notifications/read-all", {
          method: "POST",
        }) as Promise<Response>,
        fetchWithAuth("/notifications/read-all", { method: "POST" }) as Promise<Response>,
      ]);
      if (results.some((res) => !res.ok))
        throw new Error("Failed to mark all notifications as read");
      setNotifications((current) =>
        current.map((entry) => ({ ...entry, read_at: entry.read_at ?? new Date().toISOString() })),
      );
    } catch (error) {
      console.error(error);
      toast.error("Failed to mark all notifications as read.");
    } finally {
      setBusy(null);
    }
  };

  const clearAll = async () => {
    setBusy("all-clear");
    try {
      const results = await Promise.all([
        fetchWithAuth("/collections/notifications", { method: "DELETE" }) as Promise<Response>,
        fetchWithAuth("/notifications", { method: "DELETE" }) as Promise<Response>,
      ]);
      if (results.some((res) => !res.ok)) throw new Error("Failed to clear notifications");
      for (const item of notifications) dismissedKeysRef.current.add(`${item.source}:${item.id}`);
      setNotifications([]);
      setOffsets({ collection: 0, application: 0 });
      setOlderAvailable({ collection: false, application: false });
    } catch (error) {
      console.error(error);
      toast.error("Failed to clear notifications.");
    } finally {
      setBusy(null);
    }
  };

  const openNotification = async (item: NotificationItem) => {
    if (!item.read_at) await markRead(item.id);
    setOpen(false);
    if (item.href) {
      router.push(item.href);
    } else if (
      item.collection_id &&
      item.event_type !== "collection_deleted" &&
      item.event_type !== "collection_removed"
    ) {
      router.push(`/dashboard/collections/${item.collection_id}?section=access`);
    } else {
      router.push("/dashboard/collections");
    }
  };

  const drawerContent = (
    <AnimatePresence>
      {open ? (
        <>
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={() => setOpen(false)}
            className="fixed inset-0 z-[9998] bg-black/60"
          />
          <motion.div
            initial={{ x: "100%", opacity: 0.9 }}
            animate={{ x: 0, opacity: 1 }}
            exit={{ x: "100%", opacity: 0.9 }}
            transition={{ duration: 0.18, ease: "easeOut" }}
            style={{ background: "var(--panel-strong)" }}
            className="border-glass-border fixed inset-y-0 right-0 z-[9999] flex w-[28rem] max-w-full flex-col overflow-hidden rounded-l-[2rem] border-l shadow-[-20px_0_60px_rgba(0,0,0,0.5)]"
          >
            <div className="border-glass-border flex items-center justify-between border-b px-6 py-5">
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <h2 className="text-foreground text-sm font-black tracking-widest uppercase">
                    Notifications
                  </h2>
                  {quietHoursPill?.active ? (
                    <button
                      type="button"
                      onClick={() => {
                        setOpen(false);
                        router.push("/dashboard/settings/notifications");
                      }}
                      className="border-primary/30 bg-primary/12 text-primary hover:bg-primary/20 inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10px] font-semibold tabular-nums transition"
                      title="Manage quiet hours"
                    >
                      <Moon size={10} />
                      Quiet until {quietHoursPill.endLabel}
                    </button>
                  ) : null}
                </div>
                <p className="text-muted-foreground mt-1 text-[10px] font-bold tracking-wider uppercase">
                  Workspace updates
                </p>
              </div>
              <div className="flex items-center gap-1">
                <button
                  type="button"
                  onClick={() => {
                    setOpen(false);
                    router.push("/dashboard/settings/notifications");
                  }}
                  aria-label="Notification preferences"
                  title="Notification preferences"
                  className="text-foreground/50 hover:text-foreground rounded-xl p-2 transition hover:bg-white/5"
                >
                  <Settings size={15} />
                </button>
                <button
                  type="button"
                  onClick={() => setOpen(false)}
                  aria-label="Close notifications"
                  className="text-foreground/50 hover:text-foreground rounded-xl p-2 transition hover:bg-white/5"
                >
                  <X size={16} />
                </button>
              </div>
            </div>
            <div className="custom-scrollbar flex-1 overflow-y-auto p-6">
              {failedFeeds.length > 0 ? (
                <div
                  role="status"
                  aria-live="polite"
                  className="border-warning/30 bg-warning/5 text-foreground/75 mb-4 rounded-xl border px-3 py-2 text-xs"
                >
                  Couldn&apos;t refresh {failedFeedLabels.join(" and ")}.{" "}
                  {notifications.length > 0
                    ? "Previously loaded notifications are still shown."
                    : "Try Refresh to check again."}
                </div>
              ) : null}
              <div className="mb-4 flex items-center justify-between">
                <p className="text-muted-foreground text-xs font-bold">
                  {unreadCount > 0
                    ? `${unreadCount} unread alert${unreadCount > 1 ? "s" : ""}`
                    : "No unread updates"}
                </p>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => void markAllRead()}
                    disabled={busy !== null || unreadCount === 0}
                    className="theme-chip text-foreground/70 inline-flex h-8 items-center gap-1.5 rounded-xl px-3 text-xs hover:bg-white/5 disabled:opacity-40"
                  >
                    <CheckCheck size={14} />
                    Mark all read
                  </button>
                  <button
                    type="button"
                    onClick={() => void clearAll()}
                    disabled={busy !== null || notifications.length === 0}
                    className="theme-chip text-foreground/70 inline-flex h-8 items-center gap-1.5 rounded-xl px-3 text-xs hover:bg-white/5 disabled:opacity-40"
                  >
                    <Trash2 size={14} />
                    Clear all
                  </button>
                </div>
              </div>
              {loading ? (
                <AverQelLoading
                  label="Loading notifications…"
                  size="compact"
                  className="theme-panel-muted rounded-2xl px-4 py-8"
                />
              ) : notifications.length === 0 ? (
                <div className="theme-panel-muted text-muted-foreground rounded-2xl border border-white/5 bg-white/[0.01] px-4 py-16 text-center text-sm">
                  {failedFeeds.length > 0
                    ? "Notifications are temporarily unavailable."
                    : "No notifications yet."}
                </div>
              ) : (
                <div className="space-y-3">
                  <AnimatePresence initial={false}>
                    {notifications.map((item) => {
                      const unread = item.read_at === null;
                      const busyKey = `${item.source}:${item.id}`;
                      return (
                        <motion.div
                          key={busyKey}
                          layout
                          initial={{ opacity: 0, y: -10, scale: 0.96 }}
                          animate={{ opacity: 1, y: 0, scale: 1 }}
                          exit={{ opacity: 0, x: 32, scale: 0.94, height: 0, marginBottom: 0 }}
                          transition={{ duration: 0.22, ease: [0.22, 1, 0.36, 1] }}
                          className="overflow-hidden"
                        >
                          <NotificationCard
                            id={item.id}
                            title={item.collection_name}
                            body={item.message}
                            status={unread ? "unread" : "read"}
                            createdAt={item.created_at}
                            icon={renderNotificationLogo(item)}
                            loadingActionId={busy === busyKey ? "dismiss" : undefined}
                            onMarkAsRead={() => void markRead(item.id)}
                            onAction={(_notifId, actionId) => {
                              if (actionId === "open") {
                                void openNotification(item);
                              } else if (actionId === "dismiss") {
                                void clearOne(item.id);
                              }
                            }}
                            actions={[
                              {
                                id: "open",
                                label: unread ? "Resolve" : "View",
                                type: "redirect",
                                style: "primary",
                              },
                              {
                                id: "dismiss",
                                label: "Clear",
                                type: "api_call",
                              },
                            ]}
                          />
                        </motion.div>
                      );
                    })}
                  </AnimatePresence>
                </div>
              )}
              {!loading && (olderAvailable.collection || olderAvailable.application) ? (
                <button
                  type="button"
                  onClick={() => void loadOlderNotifications()}
                  disabled={loadingOlder}
                  className="theme-chip text-foreground/70 mt-4 h-9 w-full rounded-xl text-xs font-semibold disabled:opacity-50"
                >
                  {loadingOlder ? (
                    <AverQelLoading size="inline" label="Loading older notifications" />
                  ) : (
                    "Load older notifications"
                  )}
                </button>
              ) : null}
            </div>
            <div className="border-glass-border border-t px-6 py-4">
              <div className="flex items-center justify-between">
                <button
                  type="button"
                  onClick={() => void loadNotifications()}
                  disabled={loading}
                  aria-label={
                    failedFeeds.length > 0 ? "Retry notification refresh" : "Refresh notifications"
                  }
                  className="text-foreground/45 hover:text-foreground inline-flex items-center gap-1.5 text-[9px] font-black tracking-widest uppercase disabled:opacity-40"
                >
                  Refresh
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setOpen(false);
                    router.push("/dashboard/notifications");
                  }}
                  className="text-primary inline-flex items-center gap-1.5 text-[9px] font-black tracking-widest uppercase"
                >
                  View all notifications <ChevronRight size={12} />
                </button>
              </div>
            </div>
          </motion.div>
        </>
      ) : null}
    </AnimatePresence>
  );

  return (
    <div className="relative">
      <motion.button
        type="button"
        onClick={() => setOpen((current) => !current)}
        animate={bellDockPulse ? { scale: [1, 1.14, 0.96, 1.06, 1], rotate: [0, -8, 8, -4, 0] } : {}}
        transition={{ duration: 0.55, ease: "easeOut" }}
        data-tooltip="Notifications"
        aria-label={
          failedFeeds.length > 0 ? "Notifications temporarily unavailable" : "Notifications"
        }
        className={`ui-tooltip bg-muted border-glass-border text-muted-foreground hover:text-foreground relative inline-flex h-9 w-9 items-center justify-center rounded-xl border transition-all hover:-translate-y-0.5 hover:shadow-md ${open ? "border-primary/35 text-primary" : ""} ${bellDockPulse ? "border-sky-400/50 text-sky-300 shadow-[0_0_18px_rgba(56,189,248,0.35)]" : ""}`}
      >
        {bellDockPulse && (
          <span className="pointer-events-none absolute inset-0 animate-ping rounded-xl border border-sky-400/50 opacity-50" />
        )}
        {unreadCount > 0 ? <BellRing size={16} /> : <Bell size={16} />}
        {unreadCount > 0 ? (
          <span className="bg-primary text-primary-foreground absolute -top-1.5 -right-1.5 inline-flex min-w-[1.2rem] items-center justify-center rounded-lg px-1.5 py-0.5 text-[10px] font-bold">
            {unreadCount > 9 ? "9+" : unreadCount}
          </span>
        ) : null}
      </motion.button>
      {mounted ? createPortal(drawerContent, document.body) : null}
    </div>
  );
}
