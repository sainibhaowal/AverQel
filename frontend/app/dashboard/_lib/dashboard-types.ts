export interface DashboardStats {
  total_documents: number;
  total_queries: number;
  storage_used_bytes: number;
  active_jobs: number;
}

export interface DashboardDocumentBreakdown {
  indexed: number;
  processing: number;
  failed: number;
  queued: number;
  quarantined: number;
}

export interface DashboardRecentDocument {
  document_id: string;
  filename: string;
  status: string;
  processing_progress: number;
  size_bytes: number;
  created_at: string;
  extraction_method: string | null;
  collection_names: string[];
}

export interface DashboardProviderRuntime {
  feature_scope: string;
  provider_display_name: string;
  provider_type: string;
  model_name: string;
  health_status: string | null;
  latency_ms: number | null;
}

export interface DashboardCollectionSummary {
  collection_id: string;
  name: string;
  document_count: number;
  updated_at: string;
}

export interface DashboardActivityItem {
  id: string;
  action: string;
  status: string;
  resource_type: string;
  resource_id: string | null;
  created_at: string;
}

export interface DashboardTrendPoint {
  date: string;
  documents: number;
  queries: number;
  failures: number;
}

export interface DashboardProviderTrendPoint {
  date: string;
  checks: number;
  failures: number;
  average_latency_ms: number | null;
}

export interface DashboardOverview {
  stats: DashboardStats;
  document_breakdown: DashboardDocumentBreakdown;
  recent_documents: DashboardRecentDocument[];
  provider_runtimes: DashboardProviderRuntime[];
  collections: DashboardCollectionSummary[];
  collections_total: number;
  recent_activity: DashboardActivityItem[];
  activity_trend: DashboardTrendPoint[];
  provider_trend: DashboardProviderTrendPoint[];
}

export interface DashboardCapabilities {
  ocr_enabled: boolean;
  vision_enabled: boolean;
  research_enabled: boolean;
  browser_renderer_enabled: boolean;
  sandbox_enabled: boolean;
  voice_enabled: boolean;
  voice_webrtc_available?: boolean;
  voice_local_stt_available?: boolean;
  voice_local_tts_available?: boolean;
  voice_provider_configured?: boolean;
}

export interface DashboardPlanSummary {
  current_plan: { name: string; storage_limit_bytes: number };
  usage: { total_bytes: number };
}

export const EMPTY_OVERVIEW: DashboardOverview = {
  stats: {
    total_documents: 0,
    total_queries: 0,
    storage_used_bytes: 0,
    active_jobs: 0,
  },
  document_breakdown: {
    indexed: 0,
    processing: 0,
    failed: 0,
    queued: 0,
    quarantined: 0,
  },
  recent_documents: [],
  provider_runtimes: [],
  collections: [],
  collections_total: 0,
  recent_activity: [],
  activity_trend: [],
  provider_trend: [],
};

export const EMPTY_CAPABILITIES: DashboardCapabilities = {
  ocr_enabled: false,
  vision_enabled: false,
  research_enabled: false,
  browser_renderer_enabled: false,
  sandbox_enabled: false,
  voice_enabled: false,
  voice_webrtc_available: false,
  voice_local_stt_available: false,
  voice_local_tts_available: false,
  voice_provider_configured: false,
};
