"use client";

import { motion } from "framer-motion";
import {
  Clock3,
  Database,
  FileSearch,
  FileText,
  History,
  ShieldAlert,
  Upload,
  Zap,
} from "lucide-react";
import Link from "next/link";

import ParticleAccelerator from "@/components/dashboard/ParticleAccelerator";
import AverQelLoading from "@/components/ui/AverQelLoading";
import type { RealtimeConnectionState } from "@/lib/realtime";

import type { DashboardOverview } from "../_lib/dashboard-types";
import type { DashboardResource } from "../_lib/use-dashboard-resource";
import { CARD_ENTER, formatBytes, ResourceError } from "./DashboardShared";

interface DashboardHeroProps {
  theme: string;
  userEmail?: string;
  clientClock: string | null;
  realtimeStatus: RealtimeConnectionState;
  overview: DashboardResource<DashboardOverview>;
  onUpload: () => void;
}

export function DashboardHero({
  theme,
  userEmail,
  clientClock,
  realtimeStatus,
  overview,
  onUpload,
}: DashboardHeroProps) {
  const data = overview.data;
  const initialLoading = overview.loading && !data;
  const stats = data?.stats;

  const topStats = [
    {
      id: "documents",
      label: "Workspace documents",
      value: stats ? stats.total_documents : "—",
      detail: "Non-deleted source files",
      icon: FileText,
      href: "/dashboard/documents",
    },
    {
      id: "queries",
      label: "Queries run",
      value: stats ? stats.total_queries : "—",
      detail: "Grounded conversations",
      icon: FileSearch,
      href: "/dashboard/query",
    },
    {
      id: "storage",
      label: "Storage",
      value: stats ? formatBytes(stats.storage_used_bytes) : "—",
      detail: "Indexed footprint",
      icon: Database,
      href: "/dashboard/settings/storage",
    },
    {
      id: "live-jobs",
      label: "Live jobs",
      value: stats ? stats.active_jobs : "—",
      detail: "Pipeline work now",
      icon: Zap,
      href: "/dashboard/documents",
    },
  ];

  return (
    <motion.section
      {...CARD_ENTER}
      transition={{ duration: 0.5 }}
      className={`dashboard-hero relative min-h-0 overflow-hidden rounded-[1.5rem] border p-6 shadow-xl transition-all duration-300 sm:rounded-[2rem] sm:p-8 lg:p-10 ${
        theme === "dark"
          ? "border-white/5 bg-[#05070a] shadow-none"
          : "border-teal-500/10 bg-gradient-to-br from-[#ffffff] via-[#f2faf7] to-[#f5f8fa] shadow-lg shadow-teal-950/[0.02]"
      }`}
    >
      <div className="bg-primary/10 absolute top-[-10%] right-[-10%] h-[250px] w-[250px] animate-pulse rounded-full opacity-40 blur-[80px] sm:h-[400px] sm:w-[400px] sm:blur-[100px] dark:opacity-80" />
      <div className="bg-accent/5 absolute bottom-[-20%] left-[-10%] h-[200px] w-[200px] rounded-full opacity-20 blur-[60px] sm:h-[300px] sm:w-[300px] sm:blur-[80px] dark:opacity-80" />
      <ParticleAccelerator />

      <div className="relative z-10 flex flex-col gap-6 xl:flex-row xl:items-center xl:justify-between">
        <div className="max-w-2xl space-y-4">
          <div className="flex items-center gap-2.5">
            <div className="bg-primary/10 border-primary/20 text-primary shadow-primary/5 flex h-9 w-9 items-center justify-center rounded-lg border shadow-lg">
              <ShieldAlert size={18} className="stroke-[2.5]" />
            </div>
            <span className="text-primary/80 text-[10px] font-black tracking-[0.25em] uppercase">
              Your workspace
            </span>
          </div>

          <div className="space-y-2.5">
            <h1
              className={`text-2xl leading-[1.15] font-black tracking-tight sm:text-4xl md:text-5xl ${
                theme === "dark" ? "text-white" : "text-black"
              }`}
            >
              Your work, <span className="text-primary">in one place.</span>
            </h1>
            <p className="text-muted-foreground max-w-lg text-sm leading-relaxed font-medium sm:text-base">
              Manage your documents, organize Qel Connect spaces, ask grounded questions, and get
              work done with DeepSpace.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-3 pt-1">
            <button
              type="button"
              onClick={onUpload}
              className="bg-primary shadow-primary/15 flex items-center gap-2 rounded-xl px-6 py-3 text-xs font-black tracking-widest !text-white uppercase shadow-lg transition-all hover:scale-[1.03] hover:brightness-110 active:scale-95"
            >
              <Upload size={14} className="stroke-[3] !text-white" />
              Upload documents
            </button>

            <Link
              href="/dashboard/query"
              prefetch={false}
              className={`flex items-center gap-2 rounded-xl border px-6 py-3 text-xs font-black tracking-widest uppercase backdrop-blur-md transition-all active:scale-95 ${
                theme === "dark"
                  ? "border-white/10 bg-white/5 text-white hover:bg-white/10"
                  : "border-primary/20 bg-primary/5 text-primary hover:bg-primary/10"
              }`}
            >
              <FileSearch size={14} className="stroke-[3]" />
              Ask Query
            </Link>
          </div>

          {overview.error ? (
            <div className="max-w-xl">
              <ResourceError
                compact
                message="Dashboard overview could not be refreshed."
                onRetry={overview.reload}
                retryLabel="Retry dashboard overview"
              />
            </div>
          ) : null}
        </div>

        <div
          className={`grid grid-cols-1 gap-px overflow-hidden rounded-2xl border sm:grid-cols-2 ${
            theme === "dark" ? "border-white/5 bg-white/5" : "border-black/5 bg-black/5"
          } xl:w-[26rem]`}
        >
          {topStats.map((stat, idx) => {
            const Icon = stat.icon;
            return (
              <motion.div
                key={stat.id}
                initial={{ opacity: 0, scale: 0.95 }}
                animate={{ opacity: 1, scale: 1 }}
                transition={{ duration: 0.4, delay: 0.2 + idx * 0.08 }}
                className={`${theme === "dark" ? "bg-[#0b0f14]" : "bg-white"}`}
              >
                <Link
                  href={stat.href}
                  prefetch={false}
                  data-testid={`hero-stat-${stat.id}`}
                  className="group block h-full p-4 transition-all hover:bg-primary/5 sm:p-5"
                >
                  <div className="mb-2 flex items-center justify-between gap-2">
                    <span
                      className={`text-[8px] font-bold tracking-[0.18em] uppercase ${
                        theme === "dark" ? "text-white/30" : "text-slate-900/40"
                      }`}
                    >
                      {stat.label}
                    </span>
                    <Icon
                      size={14}
                      className="text-primary stroke-[2.5] transition-transform group-hover:scale-110"
                    />
                  </div>
                  <div
                    className={`text-xl font-black tracking-tight sm:text-2xl ${
                      theme === "dark" ? "text-white" : "text-primary"
                    }`}
                  >
                    {initialLoading ? (
                      <AverQelLoading size="inline" label={`Loading ${stat.label}`} />
                    ) : (
                      stat.value
                    )}
                  </div>
                  <p
                    className={`mt-0.5 text-[9px] leading-relaxed font-semibold transition-colors ${
                      theme === "dark" ? "text-white/30" : "text-slate-900/40"
                    }`}
                  >
                    {stat.detail}
                  </p>
                </Link>
              </motion.div>
            );
          })}
        </div>
      </div>

      <div
        data-testid="dashboard-hero-health"
        className={`relative z-10 mt-6 flex flex-wrap items-center gap-4 border-t pt-4 text-[8px] font-bold tracking-[0.2em] uppercase sm:gap-6 sm:text-[9px] ${
          theme === "dark"
            ? "border-white/5 text-white/30"
            : "border-slate-900/5 text-slate-900/40"
        }`}
      >
        <div className="flex items-center gap-1.5">
          <div
            className={`h-1.5 w-1.5 rounded-full ${
              realtimeStatus === "connected" ? "animate-pulse bg-emerald-500" : "bg-amber-400"
            }`}
          />
          {realtimeStatus === "connected" ? "Live" : "Connecting"}
        </div>
        <div className="flex items-center gap-1.5">
          <Clock3 size={11} className="opacity-50" />
          {clientClock ?? "--:--"}
        </div>
        <div className="flex items-center gap-1.5">
          <History size={11} className="opacity-50" />
          {userEmail?.toUpperCase() ?? "WORKSPACE MEMBER"}
        </div>
      </div>
    </motion.section>
  );
}
