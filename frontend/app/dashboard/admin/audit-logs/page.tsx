"use client";

import { motion, AnimatePresence } from "framer-motion";
import Link from "next/link";
import {
  ScrollText,
  Activity,
  Filter,
  RefreshCcw,
  User,
  ChevronRight,
  Loader2,
  XCircle,
} from "lucide-react";
import {
  Fragment,
  useCallback,
  useEffect,
  useState,
  type Dispatch,
  type SetStateAction,
} from "react";
import { fetchWithAuth } from "@/lib/api";
import DashboardSectionHeader from "@/components/ui/DashboardSectionHeader";

type SelectOptionValue = string | number;
type SelectOnChange<T extends SelectOptionValue> = Dispatch<SetStateAction<T>>;
type SelectIcon = React.ComponentType<{ size?: number; className?: string }>;

function CustomSelect<T extends SelectOptionValue>({
  value,
  onChange,
  options,
  icon: Icon,
  label,
}: {
  value: T;
  onChange: SelectOnChange<T>;
  options: { label: string; value: T }[];
  icon?: SelectIcon;
  label?: string;
}) {
  const [isOpen, setIsOpen] = useState(false);
  const selectedOption = options.find((o) => o.value === value) || options[0];

  return (
    <div className="relative">
      {isOpen && <div className="fixed inset-0 z-40" onClick={() => setIsOpen(false)} />}
      <button
        type="button"
        onClick={() => setIsOpen(!isOpen)}
        className="bg-muted border-glass-border group relative z-50 flex items-center gap-2 rounded-xl border px-4 py-2 transition-colors hover:bg-white/5"
      >
        {Icon && (
          <Icon
            size={14}
            className="text-muted-foreground group-focus-within:text-primary transition-colors"
          />
        )}
        {label && (
          <span className="text-muted-foreground text-[10px] font-bold uppercase">{label}</span>
        )}
        <span className="text-foreground text-xs font-bold tracking-widest uppercase">
          {selectedOption.label}
        </span>
        <ChevronRight
          size={14}
          className={`text-muted-foreground transition-transform ${isOpen ? "rotate-90" : "rotate-0"}`}
        />
      </button>

      <AnimatePresence>
        {isOpen && (
          <motion.div
            initial={{ opacity: 0, y: -10, scale: 0.95 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: -10, scale: 0.95 }}
            transition={{ duration: 0.15, ease: "easeOut" }}
            className="bg-background border-glass-border absolute top-full right-0 z-50 mt-2 min-w-[160px] overflow-hidden rounded-xl border shadow-xl backdrop-blur-xl"
          >
            <div className="flex flex-col py-1">
              {options.map((opt) => (
                <button
                  key={opt.value}
                  onClick={() => {
                    onChange(opt.value);
                    setIsOpen(false);
                  }}
                  className={`flex items-center px-4 py-2.5 text-xs font-bold tracking-widest uppercase transition-colors hover:bg-white/10 ${
                    opt.value === value ? "text-primary bg-primary/10" : "text-muted-foreground"
                  }`}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}

interface AuditLogItem {
  id: string;
  tenant_id: string | null;
  action: string;
  actor_user_id: string | null;
  resource_type: string;
  resource_id: string | null;
  status: string;
  trace_id: string;
  created_at: string;
  details?: Record<string, string>;
}

interface PlatformAdminAccessResponse {
  allowed: boolean;
  reason?:
    | "ADMIN_ROLE_REQUIRED"
    | "PLATFORM_ADMIN_ALLOWLIST_REQUIRED"
    | "ADMIN_MFA_SETUP_REQUIRED"
    | "ADMIN_MFA_REQUIRED"
    | null;
}

type PlatformAdminAccessState = "checking" | "allowed" | "denied" | "unavailable";

const SECURITY_DETAIL_KEYS = new Set([
  "auth_method",
  "email_verified",
  "failure_reason",
  "mfa_verified",
  "provider",
  "registration_method",
  "second_factor",
  "storage_cleanup_jobs_pending",
  "target_tenant_removed",
  "target_user_id",
  "verification_method",
]);

export default function AuditLogsPage() {
  const [logs, setLogs] = useState<AuditLogItem[]>([]);
  const [adminAccessState, setAdminAccessState] = useState<PlatformAdminAccessState>("checking");
  const [adminAccessReason, setAdminAccessReason] = useState<string | null>(null);
  const [adminAccessError, setAdminAccessError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [auditPermissionDenied, setAuditPermissionDenied] = useState(false);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [limit, setLimit] = useState(50);
  const [actionFilter, setActionFilter] = useState("");
  const [securityOnly, setSecurityOnly] = useState(false);
  const [accountUserId, setAccountUserId] = useState("");
  const [appliedSecurityOnly, setAppliedSecurityOnly] = useState(false);
  const [appliedAccountUserId, setAppliedAccountUserId] = useState("");
  const [expandedId, setExpandedId] = useState<string | null>(null);

  const checkPlatformAdminAccess = useCallback(async () => {
    try {
      const response = (await fetchWithAuth("/admin/access")) as Response;
      if (!response.ok) {
        const payload = await response.json().catch(() => null);
        throw new Error(
          payload?.error?.message || `Could not verify platform admin access (${response.status}).`,
        );
      }

      const payload = (await response.json()) as PlatformAdminAccessResponse;
      if (!payload.allowed) {
        setAdminAccessReason(payload.reason ?? "FORBIDDEN");
        setAdminAccessState("denied");
        return;
      }

      setAdminAccessState("allowed");
    } catch (error) {
      setAdminAccessError(
        error instanceof Error ? error.message : "Could not verify platform admin access.",
      );
      setAdminAccessState("unavailable");
    }
  }, []);

  const fetchLogs = useCallback(
    async (cursor: string | null = null, append = false) => {
      if (append) {
        setLoadingMore(true);
      } else {
        setLoading(true);
      }
      setErrorMessage(null);
      setAuditPermissionDenied(false);
      try {
        const params = new URLSearchParams({ limit: limit.toString() });
        if (cursor) params.append("cursor", cursor);
        if (actionFilter) params.append("action", actionFilter);
        if (appliedSecurityOnly) params.append("security_only", "true");
        if (appliedAccountUserId) params.append("account_user_id", appliedAccountUserId);

        const res = (await fetchWithAuth(`/admin/audit-logs?${params.toString()}`)) as Response;
        if (res.status === 403) {
          const payload = (await res.json().catch(() => null)) as {
            error?: { details?: { missing_permissions?: unknown } };
          } | null;
          const missingPermissions = payload?.error?.details?.missing_permissions;
          const missingAuditPermission =
            Array.isArray(missingPermissions) &&
            missingPermissions.includes("admin:audit_logs:read");
          setAuditPermissionDenied(missingAuditPermission);
          setErrorMessage(
            missingAuditPermission
              ? "This platform administrator session does not have permission to read audit logs. Ask a platform administrator to review the admin:audit_logs:read permission."
              : "The server denied the audit-log request. Reload this page to recheck platform-admin access or ask the deployment operator for help.",
          );
          setLogs([]);
          setNextCursor(null);
          return;
        }
        if (!res.ok) {
          throw new Error(`Failed to load audit logs (${res.status})`);
        }
        const data = await res.json();
        if (append) {
          setLogs((prev) => [...prev, ...data.items]);
        } else {
          setLogs(data.items);
        }
        setNextCursor(data.page.next_cursor);
      } catch (error) {
        console.error("Audit log fetch error", error);
        setErrorMessage("Failed to load audit log history.");
        if (!append) {
          setLogs([]);
          setNextCursor(null);
        }
      } finally {
        if (append) {
          setLoadingMore(false);
        } else {
          setLoading(false);
        }
      }
    },
    [actionFilter, appliedAccountUserId, appliedSecurityOnly, limit],
  );

  useEffect(() => {
    let active = true;
    queueMicrotask(() => {
      if (active) void checkPlatformAdminAccess();
    });
    return () => {
      active = false;
    };
  }, [checkPlatformAdminAccess]);

  useEffect(() => {
    if (adminAccessState !== "allowed") return;

    let active = true;
    queueMicrotask(() => {
      if (active) void fetchLogs();
    });
    return () => {
      active = false;
    };
  }, [adminAccessState, fetchLogs]);

  const toggleExpand = (id: string) => {
    setExpandedId(expandedId === id ? null : id);
  };

  const getActionColor = (action: string) => {
    if (action.includes("auth")) return "text-purple-400";
    if (action.includes("admin")) return "text-red-400";
    if (action.includes("queries")) return "text-primary";
    if (action.includes("documents")) return "text-green-400";
    return "text-slate-400";
  };

  const getStatusBadgeClass = (status: string) => {
    const normalized = status.trim().toLowerCase();
    if (normalized === "success" || normalized === "completed") {
      return "bg-green-500/10 text-green-500";
    }
    if (normalized === "failed" || normalized === "failure" || normalized === "error") {
      return "border-primary/30 bg-primary/5 text-primary";
    }
    return "bg-slate-500/10 text-slate-400";
  };

  const formatUtcTimestamp = (value: string) => {
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return "Not available";
    return `${new Intl.DateTimeFormat("en-GB", {
      timeZone: "UTC",
      dateStyle: "medium",
      timeStyle: "medium",
    }).format(date)} UTC`;
  };

  if (adminAccessState !== "allowed") {
    return (
      <div className="space-y-6">
        <DashboardSectionHeader
          title="Audit Logs"
          subtitle="Platform-Wide Security Event History"
          icon={ScrollText}
          accentClassName="bg-rose-500 text-rose-500"
          accentGlowClassName="shadow-[0_0_20px_rgba(244,63,94,0.4)]"
          backHref="/dashboard"
          backLabel="Back To Dashboard"
        />

        {adminAccessState === "checking" ? (
          <section className="glass-card p-6 text-sm text-slate-400" role="status">
            Checking platform administrator access…
          </section>
        ) : adminAccessState === "denied" ? (
          <section className="glass-card space-y-3 p-6" role="status">
            <h2 className="text-foreground text-sm font-semibold">
              Platform administrator access required
            </h2>
            {adminAccessReason === "PLATFORM_ADMIN_ALLOWLIST_REQUIRED" ? (
              <p className="text-muted-foreground text-sm leading-6">
                This account has the admin role, but its email is not configured in the deployment’s
                platform-admin allowlist. Ask the AverQel deployment operator to authorize this
                account.
              </p>
            ) : adminAccessReason === "ADMIN_MFA_SETUP_REQUIRED" ? (
              <div className="text-muted-foreground space-y-2 text-sm leading-6">
                <p>Set up authenticator MFA before viewing platform-wide audit logs.</p>
                <Link
                  href="/dashboard/settings/profile"
                  className="text-primary inline-flex font-medium underline-offset-4 hover:underline"
                >
                  Open account security settings
                </Link>
              </div>
            ) : adminAccessReason === "ADMIN_MFA_REQUIRED" ? (
              <p className="text-muted-foreground text-sm leading-6">
                Sign out and sign in again, then complete the authenticator challenge to establish an
                MFA-verified administrator session.
              </p>
            ) : (
              <p className="text-muted-foreground text-sm leading-6">
                This account is not authorized to view platform-wide audit logs.
              </p>
            )}
          </section>
        ) : (
          <section className="glass-card space-y-3 p-6" role="alert">
            <h2 className="text-foreground text-sm font-semibold">
              Could not check platform administrator access
            </h2>
            <p className="text-muted-foreground text-sm">
              {adminAccessError ?? "The access check could not be completed."}
            </p>
            <button
              type="button"
              onClick={() => {
                setAdminAccessState("checking");
                setAdminAccessReason(null);
                setAdminAccessError(null);
                void checkPlatformAdminAccess();
              }}
              className="theme-panel-muted text-foreground border-glass-border rounded-lg border px-3 py-2 text-sm"
            >
              Try again
            </button>
          </section>
        )}
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-none items-end justify-between gap-4">
        <DashboardSectionHeader
          title="Audit Logs"
          subtitle="Platform-Wide Security Event History"
          icon={ScrollText}
          accentClassName="bg-rose-500 text-rose-500"
          accentGlowClassName="shadow-[0_0_20px_rgba(244,63,94,0.4)]"
          backHref="/dashboard"
          backLabel="Back To Dashboard"
        />

        <div className="flex items-center gap-4">
          <CustomSelect
            value={actionFilter}
            onChange={setActionFilter}
            icon={Filter}
            options={[
              { label: "All Actions", value: "" },
              { label: "Successful sign-in", value: "auth.login" },
              { label: "Sign-in challenge", value: "auth.login.challenge" },
              { label: "Failed sign-in", value: "auth.login.failed" },
              { label: "Account created", value: "auth.register" },
              { label: "queries.run", value: "queries.run" },
              { label: "documents.upload", value: "documents.upload" },
              { label: "admin.read", value: "admin.audit_logs.read" },
            ]}
          />

          <CustomSelect
            value={limit}
            onChange={setLimit}
            label="Limit:"
            options={[
              { label: "25", value: 25 },
              { label: "50", value: 50 },
              { label: "100", value: 100 },
              { label: "200", value: 200 },
            ]}
          />

          <button
            onClick={() => fetchLogs()}
            className="bg-muted border-glass-border text-muted-foreground hover:text-foreground rounded-xl border p-2.5 transition-all"
          >
            <RefreshCcw size={18} className={loading ? "animate-spin" : ""} />
          </button>
        </div>
      </div>

      <section className="glass-card flex flex-wrap items-end gap-4 p-4">
        <label className="flex items-center gap-2 text-sm text-slate-300">
          <input
            type="checkbox"
            checked={securityOnly}
            onChange={(event) => setSecurityOnly(event.target.checked)}
          />
          Account security events only
        </label>
        <label className="min-w-64 flex-1 text-xs font-semibold text-slate-400">
          Account ID
          <input
            value={accountUserId}
            onChange={(event) => setAccountUserId(event.target.value.trim())}
            placeholder="Optional exact account ID"
            className="theme-panel-muted text-foreground border-glass-border mt-1 w-full rounded-lg border px-3 py-2 font-mono text-xs outline-none"
          />
        </label>
        <button
          type="button"
          onClick={() => {
            setAppliedSecurityOnly(securityOnly);
            setAppliedAccountUserId(accountUserId);
          }}
          className="bg-primary text-primary-foreground rounded-lg px-4 py-2 text-xs font-semibold"
        >
          Apply security filters
        </button>
        <p className="basis-full text-xs text-slate-500">
          Security history shows account events and safe authentication metadata only. It excludes
          prompts, documents, chats, query content, IP addresses, and device details.
        </p>
      </section>

      <div className="glass-card flex flex-col overflow-hidden lg:h-[calc(100dvh-15rem)] lg:min-h-0">
        <div className="relative flex-1 overflow-auto">
          <table className="w-full text-left">
            <thead className="bg-background/95 sticky top-0 z-20 shadow-sm backdrop-blur-md">
              <tr className="border-glass-border bg-muted/30 border-b">
                <th className="w-10 px-4 py-4"></th>
                <th className="text-muted-foreground w-12 px-4 py-4 text-[10px] leading-none font-bold tracking-widest uppercase">
                  No.
                </th>
                <th className="text-muted-foreground px-6 py-4 text-[10px] leading-none font-bold tracking-widest uppercase">
                  Timestamp
                </th>
                <th className="text-muted-foreground px-6 py-4 text-[10px] leading-none font-bold tracking-widest uppercase">
                  Action
                </th>
                <th className="text-muted-foreground px-6 py-4 text-[10px] leading-none font-bold tracking-widest uppercase">
                  Actor
                </th>
                <th className="text-muted-foreground px-6 py-4 text-[10px] leading-none font-bold tracking-widest uppercase">
                  Tenant
                </th>
                <th className="text-muted-foreground px-6 py-4 text-[10px] leading-none font-bold tracking-widest uppercase">
                  Source
                </th>
                <th className="text-muted-foreground px-6 py-4 text-[10px] leading-none font-bold tracking-widest uppercase">
                  Trace
                </th>
                <th className="text-muted-foreground px-6 py-4 text-[10px] leading-none font-bold tracking-widest uppercase">
                  Status
                </th>
              </tr>
            </thead>
            <tbody className="divide-glass-border divide-y text-[13px]">
              {logs.length > 0 ? (
                logs.map((log, index) => (
                  <Fragment key={log.id}>
                    <tr
                      onClick={() => toggleExpand(log.id)}
                      className="hover:bg-muted/50 group cursor-pointer transition-colors"
                    >
                      <td className="px-4 py-4">
                        <ChevronRight
                          size={14}
                          className={`text-slate-600 transition-transform duration-300 ${expandedId === log.id ? "text-primary rotate-90" : ""}`}
                        />
                      </td>
                      <td className="px-4 py-4">
                        <span className="font-mono text-xs text-slate-500">{index + 1}</span>
                      </td>
                      <td className="px-6 py-4">
                        <span className="font-mono text-slate-400">
                          {formatUtcTimestamp(log.created_at)}
                        </span>
                      </td>
                      <td className="px-6 py-4 font-bold">
                        <div className="flex items-center gap-2">
                          <Activity size={14} className={getActionColor(log.action)} />
                          <span className="text-foreground">{log.action}</span>
                        </div>
                      </td>
                      <td className="px-6 py-4">
                        <div className="flex items-center gap-2 text-slate-400">
                          <User size={14} className="opacity-50" />
                          <span className="max-w-[120px] truncate font-mono">
                            {log.actor_user_id
                              ? `${log.actor_user_id.split("-")[0]}...`
                              : "System/Anon"}
                          </span>
                        </div>
                      </td>
                      <td className="px-6 py-4 font-mono text-[11px] text-slate-500">
                        {log.tenant_id ? `${log.tenant_id.split("-")[0]}...` : "Unknown"}
                      </td>
                      <td className="px-6 py-4">
                        <span className="bg-muted text-muted-foreground rounded px-2 py-0.5 text-[10px] font-bold tracking-tighter uppercase">
                          {log.resource_type}
                        </span>
                      </td>
                      <td className="px-6 py-4 font-mono text-[11px] text-slate-500 opacity-50">
                        {log.trace_id.slice(0, 8)}
                      </td>
                      <td className="px-6 py-4">
                        <span
                          className={`rounded-lg px-2 py-1 text-[9px] font-bold tracking-wider uppercase ${getStatusBadgeClass(log.status)}`}
                        >
                          {log.status}
                        </span>
                      </td>
                    </tr>
                    <AnimatePresence>
                      {expandedId === log.id && (
                        <motion.tr
                          initial={{ opacity: 0, height: 0 }}
                          animate={{ opacity: 1, height: "auto" }}
                          exit={{ opacity: 0, height: 0 }}
                        >
                          <td
                            colSpan={9}
                            className="border-primary/10 bg-primary/[0.02] border-y px-8 py-6"
                          >
                            <div className="grid grid-cols-3 gap-8">
                              <div className="col-span-3 space-y-3">
                                <h4 className="text-primary text-[10px] font-bold tracking-widest uppercase">
                                  Audit reference
                                </h4>
                                <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
                                  <div>
                                    <p className="text-[9px] font-bold text-slate-600 uppercase">
                                      Event ID
                                    </p>
                                    <p className="truncate font-mono text-xs text-slate-400">
                                      {log.id}
                                    </p>
                                  </div>
                                  <div>
                                    <p className="text-[9px] font-bold text-slate-600 uppercase">
                                      Actor account ID
                                    </p>
                                    <p className="truncate font-mono text-xs text-slate-400">
                                      {log.actor_user_id || "Unknown or anonymous"}
                                    </p>
                                  </div>
                                  {Object.entries(log.details || {})
                                    .filter(([key]) => SECURITY_DETAIL_KEYS.has(key))
                                    .map(([key, value]) => (
                                      <div key={key}>
                                        <p className="text-[9px] font-bold text-slate-600 uppercase">
                                          {key.replaceAll("_", " ")}
                                        </p>
                                        <p className="truncate font-mono text-xs text-slate-400">
                                          {value}
                                        </p>
                                      </div>
                                    ))}
                                  <div>
                                    <p className="text-[9px] font-bold text-slate-600 uppercase">
                                      Tenant ID
                                    </p>
                                    <p className="truncate font-mono text-xs text-slate-400">
                                      {log.tenant_id}
                                    </p>
                                  </div>
                                  <div>
                                    <p className="text-[9px] font-bold text-slate-600 uppercase">
                                      Trace ID
                                    </p>
                                    <p className="truncate font-mono text-xs text-slate-400">
                                      {log.trace_id}
                                    </p>
                                  </div>
                                  {log.resource_id ? (
                                    <div>
                                      <p className="text-[9px] font-bold text-slate-600 uppercase">
                                        Resource reference
                                      </p>
                                      <p className="truncate font-mono text-xs text-slate-400">
                                        {log.resource_id}
                                      </p>
                                    </div>
                                  ) : null}
                                </div>
                              </div>
                            </div>
                          </td>
                        </motion.tr>
                      )}
                    </AnimatePresence>
                  </Fragment>
                ))
              ) : errorMessage ? (
                <tr>
                  <td colSpan={9} className="px-6 py-20 text-center">
                    <div className="flex flex-col items-center gap-3">
                      <XCircle size={18} className="text-primary" />
                      <span className="text-sm font-bold tracking-widest text-red-400 uppercase">
                        {auditPermissionDenied ? "Audit Permission Required" : "Failed To Load"}
                      </span>
                      <p className="text-muted-foreground text-xs">{errorMessage}</p>
                      <button
                        type="button"
                        onClick={() => void fetchLogs()}
                        className="rounded-lg border border-white/10 px-4 py-2 text-[10px] font-bold tracking-widest text-slate-300 uppercase transition-colors hover:text-white"
                      >
                        Retry
                      </button>
                    </div>
                  </td>
                </tr>
              ) : (
                <tr>
                  <td colSpan={9} className="px-6 py-20 text-center">
                    {loading ? (
                      <div className="flex flex-col items-center gap-3">
                        <Loader2 className="text-primary animate-spin" />
                        <span className="text-xs font-medium text-slate-500">
                          Scanning node history...
                        </span>
                      </div>
                    ) : (
                      <div className="flex flex-col items-center gap-3 opacity-30 grayscale">
                        <Activity size={48} />
                        <span className="text-sm font-bold tracking-widest uppercase">
                          {actionFilter || appliedAccountUserId || appliedSecurityOnly
                            ? "No Matching Events"
                            : "No Events Detected"}
                        </span>
                        <p className="text-xs text-slate-500">
                          {actionFilter
                            ? "Try clearing the action filter or syncing status."
                            : "No audit events are available yet."}
                        </p>
                      </div>
                    )}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
        {nextCursor && (
          <div className="flex flex-none justify-center border-t border-white/8 px-4 py-3">
            <button
              onClick={() => fetchLogs(nextCursor, true)}
              disabled={loading || loadingMore}
              className="disabled:bg-muted disabled:text-muted-foreground bg-primary text-primary-foreground shadow-primary/25 flex items-center gap-2 rounded-xl px-8 py-3 text-sm font-bold shadow-lg transition-all hover:brightness-110"
            >
              {loadingMore ? (
                <Loader2 size={16} className="animate-spin" />
              ) : (
                <RefreshCcw size={16} />
              )}
              <span>Load More Records</span>
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
