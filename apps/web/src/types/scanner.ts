export type FindingSeverity = "CRITICAL" | "HIGH" | "MEDIUM" | "LOW" | "INFO";

export type FindingCategory =
  | "EMPTY_EXCEPT"
  | "SWALLOWED_EXCEPTION"
  | "BARE_EXCEPT"
  | "UNLOGGED_FALLBACK"
  | "UNHANDLED_RISKY_OPERATION"
  | "NESTED_EXCEPTION"
  | "GENERIC_EXCEPTION";

export type ScanStatus = "completed" | "failed" | "partial";

export type FindingConfidence = "high" | "medium" | "low";

export interface Finding {
  id: string;
  rule_id: string;
  title: string;
  description: string;
  severity: FindingSeverity;
  category: FindingCategory;
  file_path: string;
  line_start: number;
  line_end?: number;
  // Backward compatibility aliases
  line_number?: number;
  end_line_number?: number;
  column: number;
  evidence: string;
  remediation: string;
  suggestion?: string;
  confidence: FindingConfidence;
  function_name?: string;
  has_logging: boolean;
}

export interface ScanSummary {
  total_files_scanned: number;
  total_findings: number;
  critical_count: number;
  high_count: number;
  medium_count: number;
  low_count: number;
  scan_duration_ms: number;
}

export interface ScanReport {
  scan_id: string;
  status: ScanStatus;
  scanner_version: string;
  target_path: string;
  scanned_at: string;
  duration_ms: number;
  summary: ScanSummary;
  findings: Finding[];
  errors: string[];
  warnings: string[];
}

export type DiagnosisConfidence = "high" | "medium" | "low";

export interface FindingDiagnosis {
  summary: string;
  likely_cause: string;
  evidence: string;
  recommended_actions: string[];
  logging_recommendation: string;
  limitations: string;
  confidence: DiagnosisConfidence;
  provider: string;
  model: string;
  is_mock: boolean;
  generated_at: string;
}

export interface DiagnosisRequest {
  finding_id: string;
  rule_id: string;
  title: string;
  description: string;
  severity: string;
  category: string;
  confidence?: string;
  file_path: string;
  line_start: number;
  line_end?: number;
  evidence: string;
  remediation: string;
  function_name?: string;
  source_excerpt?: string;
}

export type PatchStatus =
  | "proposed"
  | "approved"
  | "rejected"
  | "validation_pending"
  | "validated"
  | "validation_failed";

export interface PatchValidationResult {
  is_valid: boolean;
  syntax_valid: boolean;
  applies_cleanly: boolean;
  target_file_exists: boolean;
  stale_file_detected: boolean;
  sandbox_available: boolean;
  sandbox_reason: string;
  errors: string[];
  warnings: string[];
}

export interface ProposedPatch {
  patch_id: string;
  finding_id: string;
  file_path: string;
  diff: string;
  original_snippet: string;
  patched_snippet: string;
  explanation: string;
  original_file_hash: string;
  status: PatchStatus;
  provider: string;
  is_mock: boolean;
  can_apply_safely: boolean;
  refusal_reason?: string;
  validation?: PatchValidationResult;
  created_at: string;
  updated_at: string;
}

export type TestRunStatus =
  | "queued"
  | "running"
  | "passed"
  | "failed"
  | "timed_out"
  | "sandbox_unavailable"
  | "error";

export interface TestSummary {
  passed: number;
  failed: number;
  errors: number;
  skipped: number;
  total: number;
}

export interface SandboxSecurityPolicy {
  network_disabled: boolean;
  read_only_root: boolean;
  memory_limit: string;
  cpu_limit: number;
  pids_limit: number;
  non_root_user: boolean;
  dropped_capabilities: string[];
  no_new_privileges: boolean;
  no_docker_socket: boolean;
  isolated_scratch_workspace: boolean;
}

export interface TestRunRequest {
  patch_id: string;
  test_path?: string;
  timeout_seconds?: number;
}

export interface TestRunResult {
  validation_id: string;
  patch_id: string;
  status: TestRunStatus;
  started_at: string;
  duration_ms: number;
  exit_code?: number | null;
  stdout: string;
  stderr: string;
  test_summary?: TestSummary | null;
  timeout_seconds: number;
  error_message?: string | null;
  security_policy: SandboxSecurityPolicy;
  sandbox_available: boolean;
  disclaimer: string;
}

// Milestone 8: Retrieval & Agent Orchestration types

export interface SymbolInfo {
  name: string;
  kind: string;
  file_path: string;
  line_start: number;
  line_end: number;
  signature: string;
  docstring?: string | null;
}

export interface CallerReference {
  caller_name: string;
  file_path: string;
  line_number: number;
  snippet: string;
}

export interface LoggingPattern {
  logger_name: string;
  style: string;
  file_path: string;
  line_number: number;
}

export interface RetrievalStats {
  files_indexed: number;
  symbols_indexed: number;
  callers_found: number;
  tests_found: number;
  retrieval_ms: number;
  secrets_redacted: boolean;
}

export interface RetrievedContext {
  file_path: string;
  surrounding_code: string;
  enclosing_symbol?: SymbolInfo | null;
  module_imports: string[];
  has_logging_import: boolean;
  detected_logger_name?: string | null;
  project_logging_patterns: LoggingPattern[];
  related_callers: CallerReference[];
  related_test_files: string[];
  stats: RetrievalStats;
}

export type AgentRunStatus =
  | "queued"
  | "running"
  | "awaiting_approval"
  | "completed"
  | "failed";

export type AgentStepStatus =
  | "pending"
  | "running"
  | "completed"
  | "skipped"
  | "retried"
  | "failed";

export interface AgentStepRecord {
  step_name: string;
  title: string;
  status: AgentStepStatus;
  started_at: string;
  duration_ms: number;
  summary: string;
  details: Record<string, unknown>;
}

export interface AgentRunResult {
  run_id: string;
  finding_id: string;
  status: AgentRunStatus;
  current_step: string;
  steps: AgentStepRecord[];
  context?: RetrievedContext | null;
  diagnosis?: FindingDiagnosis | null;
  patch?: ProposedPatch | null;
  sandbox_result?: TestRunResult | null;
  attempts: number;
  total_duration_ms: number;
  error?: string | null;
  created_at: string;
  updated_at: string;
}



