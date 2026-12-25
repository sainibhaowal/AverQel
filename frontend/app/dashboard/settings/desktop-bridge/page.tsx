"use client";

import { Laptop } from "lucide-react";

import DashboardSectionHeader from "@/components/ui/DashboardSectionHeader";
import { DesktopBridgeCard } from "@/components/settings/desktop-bridge";

export default function DesktopBridgeSettingsPage() {
  return (
    <div className="mx-auto max-w-3xl space-y-6 px-4 py-8">
      <DashboardSectionHeader
        icon={Laptop}
        title="Desktop Bridge"
        subtitle="Manage the secure outbound WebSocket bridge between AverQel Desktop and your account."
        backHref="/dashboard/settings"
        backLabel="Back to Settings"
      />
      <DesktopBridgeCard />
    </div>
  );
}
