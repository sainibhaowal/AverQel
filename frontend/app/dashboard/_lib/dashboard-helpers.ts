import type { MCPConnection } from "@/lib/api/mcp-api";

import type { DashboardCapabilities } from "./dashboard-types";

const CONNECTED_MCP_STATUSES = new Set(["connected", "active", "ready"]);

export interface MCPConnectionSummary {
  saved: number;
  connected: number;
}

/**
 * Match backend workspace discovery semantics:
 * enabled servers whose status is connected/active/ready and whose policy is
 * absent or explicitly allows default use.
 */
export function isMCPConnectionConnected(connection: MCPConnection): boolean {
  if (!connection.enabled) return false;
  if (!CONNECTED_MCP_STATUSES.has((connection.status || "").toLowerCase())) return false;
  if (connection.policy && connection.policy.default_enabled !== true) return false;
  return true;
}

export function summarizeMCPConnections(connections: MCPConnection[]): MCPConnectionSummary {
  return {
    saved: connections.length,
    connected: connections.filter(isMCPConnectionConnected).length,
  };
}

export function describeNativeVoiceReadiness(capabilities: DashboardCapabilities): string {
  const signals: string[] = [];
  if (capabilities.voice_local_stt_available) signals.push("local STT");
  if (capabilities.voice_local_tts_available) signals.push("local TTS");
  if (capabilities.voice_webrtc_available) signals.push("WebRTC transport");
  if (capabilities.voice_provider_configured) signals.push("voice API provider");

  if (!capabilities.voice_enabled) {
    return "Native Aevora voice is not configured yet. Add local models or a voice provider.";
  }
  return signals.length > 0
    ? `Native Aevora voice pipeline ready · ${signals.join(", ")}`
    : "Native Aevora voice pipeline ready";
}
