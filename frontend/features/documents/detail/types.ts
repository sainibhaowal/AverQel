export interface DocumentMetadata {
  document_id: string;
  filename: string;
  content_type: string;
  size_bytes: number;
  sha256_hash: string;
  storage_bucket: string;
  storage_object_key: string;
  status: string;
  processing_progress: number;
  extraction_method: string | null;
  extraction_coverage_score: number | null;
  extraction_ocr_used: boolean;
  extraction_vision_used: boolean;
  extraction_warnings: string[];
  version: number;
  parent_document_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface VersionHistory {
  document_id: string;
  version: number;
  created_at: string;
  sha256_hash: string;
  status: string;
}

export interface VersionsResponse {
  root_document_id: string;
  versions: VersionHistory[];
}

export interface VersionDiffResponse {
  from_version: number;
  to_version: number;
  changed: boolean;
  unified_diff: string;
}

export interface DocumentStatus {
  document_id: string;
  status: string;
  processing_progress: number;
  active_stage: string;
  stage_progress: number;
  ingestion_job_id: string | null;
  ingestion_status: string | null;
  attempt_count: number | null;
  max_attempts: number | null;
  last_error_code: string | null;
  last_error_message: string | null;
  dead_lettered_at: string | null;
  extraction_method: string | null;
  extraction_coverage_score: number | null;
  extraction_ocr_used: boolean;
  extraction_vision_used: boolean;
  extraction_warnings: string[];
  embedding_provider: string | null;
  embedding_model: string | null;
  security_scan_result: string | null;
  security_scan_reason: string | null;
  security_scanned_at: string | null;
  security_scan_required: boolean;
  total_chunk_count: number;
  embedded_chunk_count: number;
  recovery_available: boolean;
  recovery_stage: string | null;
  recovery_reason: string | null;
  last_checkpoint_at: string | null;
  remaining_chunk_count: number;
  resume_count: number;
}

export interface ChunkPreview {
  chunk_index: number;
  content: string;
  metadata?: Record<string, unknown>;
}

export interface ChunksResponse {
  document_id: string;
  total_chunks: number;
  offset: number;
  limit: number;
  has_more: boolean;
  chunks: ChunkPreview[];
}

export interface QualityReport {
  extraction_method: string | null;
  extraction_coverage_score: number | null;
  ocr_used: boolean;
  vision_used: boolean;
  warnings: string[];
  total_chunks: number;
  low_quality_chunks: number;
  page_numbers: number[];
  missing_page_numbers: number[];
}

export interface ClassificationHistoryItem {
  id: string;
  rule_name: string;
  source: string;
  status: string;
  actions: Record<string, boolean>;
  error_message?: string | null;
  created_at: string;
}

export interface DocumentComment {
  id: string;
  content: string;
  user_id: string;
  created_at: string;
  mentions?: string[];
}
