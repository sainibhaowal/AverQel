"use client";

import { useEffect, useState } from "react";

import UploadModal from "@/components/dashboard/documents/UploadModal";
import { useVisibilityAwareInterval } from "@/hooks/useVisibilityAwareInterval";
import { useRealtimeEvents } from "@/lib/realtime";
import { hasProviderAccess } from "@/lib/roles";

import { useAuth } from "@/providers/AuthContext";
import { useTheme } from "@/providers/ThemeContext";
import { DashboardActivitySection } from "./_components/DashboardActivity";
import { CoreDestinations, SettingsShortcutsPanel } from "./_components/DashboardDestinations";
import { DashboardHero } from "./_components/DashboardHero";
import {
  DashboardCapabilityGrid,
  DashboardOperationalSummary,
  DashboardTelemetry,
  DashboardTrends,
} from "./_components/DashboardSystemStatus";
import { NotificationsSummaryPanel, TodaySummaryPanel } from "./_components/TodayAndNotifications";
import { WorkspaceSuite } from "./_components/WorkspaceSuite";
import {
  loadBriefingSummary,
  loadCalendar,
  loadCapabilities,
  loadDashboardOverview,
  loadInbox,
  loadMCPConnections,
  loadMemories,
  loadNotificationsSummary,
  loadOperationalSummary,
  loadPersonas,
  loadPins,
  loadPlanSummary,
  loadStorageStatus,
  loadTodos,
} from "./_lib/dashboard-api";
import { useDashboardResource } from "./_lib/use-dashboard-resource";

export default function DashboardPage() {
  const { user } = useAuth();
  const { theme } = useTheme();
  const hasProviderSettingsAccess = hasProviderAccess(user?.roles);
  const [isUploadOpen, setIsUploadOpen] = useState(false);
  const [clientClock, setClientClock] = useState<string | null>(null);

  const overview = useDashboardResource(loadDashboardOverview);
  const capabilities = useDashboardResource(loadCapabilities);
  const storage = useDashboardResource(loadStorageStatus);
  const mcp = useDashboardResource(loadMCPConnections);
  const planSummary = useDashboardResource(loadPlanSummary);
  const operationalSummary = useDashboardResource(loadOperationalSummary);
  const notifications = useDashboardResource(loadNotificationsSummary);
  const briefing = useDashboardResource(loadBriefingSummary);
  const todos = useDashboardResource(loadTodos);
  const memories = useDashboardResource(loadMemories);
  const inbox = useDashboardResource(loadInbox);
  const calendar = useDashboardResource(loadCalendar);
  const personas = useDashboardResource(loadPersonas);
  const pins = useDashboardResource(loadPins);

  useEffect(() => {
    queueMicrotask(() => {
      setClientClock(new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }));
    });
  }, []);

  const reloadOverview = overview.reload;
  const reloadStorage = storage.reload;
  const reloadPlan = planSummary.reload;
  const reloadMCP = mcp.reload;
  const reloadOperationalSummary = operationalSummary.reload;
  const reloadNotifications = notifications.reload;
  const reloadBriefing = briefing.reload;
  const reloadTodos = todos.reload;
  const reloadMemories = memories.reload;
  const reloadInbox = inbox.reload;
  const reloadCalendar = calendar.reload;
  const reloadPersonas = personas.reload;
  const reloadPins = pins.reload;
  const reloadCapabilities = capabilities.reload;

  useVisibilityAwareInterval(() => {
    // Refresh only lightweight system and overview endpoints. Workspace suite
    // resources and live inbox/calendar MCP-backed views are reloaded by
    // explicit actions and realtime events instead of periodic polling.
    reloadOverview();
    reloadCapabilities();
    reloadStorage();
    reloadMCP();
    reloadPlan();
    reloadOperationalSummary();
  }, 30000);

  const realtimeStatus = useRealtimeEvents(
    (event) => {
      switch (event.resource) {
        case "documents":
        case "storage":
          reloadOverview();
          reloadStorage();
          if (event.resource === "storage") reloadPlan();
          break;
        case "conversations":
          reloadOverview();
          reloadTodos();
          reloadBriefing();
          reloadPins();
          break;
        case "mcp":
          reloadMCP();
          reloadBriefing();
          reloadInbox();
          reloadCalendar();
          break;
        case "metrics":
          reloadOperationalSummary();
          break;
        case "notifications":
          reloadNotifications();
          reloadBriefing();
          break;
        case "workspace":
          reloadTodos();
          reloadBriefing();
          reloadMemories();
          reloadPersonas();
          reloadPins();
          break;
        default:
          break;
      }
    },
    [
      "documents",
      "storage",
      "conversations",
      "mcp",
      "metrics",
      "notifications",
      "workspace",
    ],
  );

  return (
    <div className="dashboard-theme-scope w-full space-y-8 pb-10">
      <DashboardHero
        theme={theme}
        userEmail={user?.email}
        clientClock={clientClock}
        realtimeStatus={realtimeStatus}
        overview={overview}
        onUpload={() => setIsUploadOpen(true)}
      />

      <section
        aria-label="Today and notifications"
        className="grid min-w-0 grid-cols-1 gap-4 xl:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]"
      >
        <TodaySummaryPanel briefing={briefing} />
        <NotificationsSummaryPanel notifications={notifications} />
      </section>

      <CoreDestinations
        overview={overview}
        operationalSummary={operationalSummary}
        notifications={notifications}
      />

      <WorkspaceSuite
        todos={todos}
        briefing={briefing}
        memories={memories}
        inbox={inbox}
        calendar={calendar}
        personas={personas}
        pins={pins}
        capabilities={capabilities}
      />

      <section aria-labelledby="system-status-heading" className="space-y-4">
        <div className="px-1">
          <p className="text-primary text-[10px] font-bold tracking-[0.18em] uppercase">
            System status
          </p>
          <h2
            id="system-status-heading"
            className="text-foreground mt-1 text-xl font-bold tracking-tight"
          >
            Document processing, operations, and available capabilities
          </h2>
        </div>
        <div className="grid min-w-0 items-start gap-4 xl:grid-cols-[minmax(0,0.9fr)_minmax(0,1.6fr)]">
          <div className="min-w-0 space-y-4">
            <DashboardTelemetry overview={overview} theme={theme} />
            <DashboardOperationalSummary operationalSummary={operationalSummary} />
          </div>
          <div className="min-w-0">
            <DashboardCapabilityGrid
              capabilities={capabilities}
              storage={storage}
              mcp={mcp}
              operationalSummary={operationalSummary}
              realtimeStatus={realtimeStatus}
            />
          </div>
        </div>
      </section>

      <DashboardActivitySection
        overview={overview}
        onUpload={() => setIsUploadOpen(true)}
        hasProviderSettingsAccess={hasProviderSettingsAccess}
      />

      <SettingsShortcutsPanel
        hasProviderSettingsAccess={hasProviderSettingsAccess}
        planSummary={planSummary}
      />

      <section aria-labelledby="usage-heading" className="space-y-4">
        <div className="px-1">
          <p className="text-primary text-[10px] font-bold tracking-[0.18em] uppercase">
            Usage &amp; reliability
          </p>
          <h2 id="usage-heading" className="text-foreground mt-1 text-xl font-bold tracking-tight">
            Workspace activity and provider health over time
          </h2>
        </div>
        <DashboardTrends overview={overview} />
      </section>

      <UploadModal
        isOpen={isUploadOpen}
        onClose={() => setIsUploadOpen(false)}
        onSuccess={() => {
          setIsUploadOpen(false);
          reloadOverview();
          reloadStorage();
          reloadPlan();
        }}
      />
    </div>
  );
}
