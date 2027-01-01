// Shapes of the Drift Mining API (see /docs on the running server). Only the fields the dashboard uses.

export type Role = "platform_owner" | "org_admin";
export type AlertStatus = "open" | "safe" | "suspicious" | "locked";

export interface Me { id: number; email: string; role: Role; org_id: string | null; is_active: boolean; last_login_at: string | null }
export interface Token { access_token: string; expires_in: number; role: Role; org_id: string | null }

export interface Org {
  org_id: string; name: string; profile: string; timezone: string; sensitivity: "low" | "medium" | "high";
  alert_threshold: number; is_active: boolean; lock_callback_url: string | null; has_callback_secret: boolean;
  created_at: string; last_ingest_at: string | null; users: number; events: number;
}
export interface OrgCreated extends Org { api_key: string }
export interface OrgUpdated extends Org { callback_secret: string | null }
export interface AdminRow { id: number; email: string; role: Role; org_id: string | null; is_active: boolean; last_login_at: string | null }

export interface ScoreRun {
  id: number; trigger: string; status: string; started_at: string; finished_at: string | null; events_used: number;
  user_days_scored: number; alerts_created: number; alerts_updated: number; model_version: number | null;
  note: string | null; error: string | null;
}
export interface Overview {
  org_id: string; name: string; users: number; events_total: number; events_last_24h: number;
  last_event_at: string | null; last_ingest_at: string | null; open_alerts: number; alerts_by_status: Record<string, number>;
  last_score_run: ScoreRun | null; alert_threshold: number; lock_callback_configured: boolean;
}

export interface Alert {
  id: number; user_id: string; user_email: string | null; date: string; risk: number; drift_risk: number | null;
  model_risk: number | null; signal: string | null; top_factors: RawFactor[]; status: AlertStatus;
  lock_delivery: string; lock_detail: string | null; note: string | null; decided_by: string | null;
  decided_at: string | null; created_at: string;
}
export interface AlertDetail extends Alert {
  history: { at: string; action: string; detail: Record<string, unknown> }[];
  recent_risk: { date: string; risk: number }[];
}
export interface Page<T> { total: number; items: T[] }

export interface RawFactor {
  feature: string; group: string; source?: string; signal?: string;
  score?: number; value?: number | null; baseline?: number | null; share?: number; expected?: number | null;
}

export interface UserSummary {
  user_id: string; email: string | null; role: string | null; department: string | null; group: string | null;
  latest_date: string | null; latest_risk: number | null; max_risk_30d: number | null; open_alerts: number;
}
export interface RiskPoint { date: string; risk: number | null; drift_risk: number | null; model_risk: number | null; signal: string | null; scored: boolean }
export interface UserDetail extends UserSummary { risk_series: RiskPoint[]; alerts: Alert[] }

export interface ModelVersion {
  version: number; status: string; trigger: string; init: string | null; train_days: number | null; val_days: number | null;
  users: number | null; first_date: string | null; last_date: string | null; val_error: number | null;
  epochs_run: number | null; seconds: number | null; note: string | null; started_at: string; finished_at: string | null;
}
export interface ModelStatus {
  enabled: boolean; weight: number; torch_available: boolean; in_use: ModelVersion | null; training: boolean;
  eligibility: { have_user_days: number; have_users: number; have_days: number; need_user_days: number; need_users: number; need_days: number; enough: boolean };
  attempts: ModelVersion[]; retrain_after_days: number;
}

export interface Mapping {
  column_map: Record<string, string>; event_type_map: Record<string, string>; outcome_map: Record<string, string>;
  timezone: string | null; date_format: string | null;
}
export interface SavedMapping extends Mapping { saved: boolean; updated_at: string | null }
export interface EventTypeRow { word: string; rows: number; maps_to: string | null; known: boolean; suggestion: string | null }
export interface Preview {
  ready: boolean; problems: string[]; warnings: string[]; columns: string[]; ignored_columns: string[];
  suggested_column_map: Record<string, string>; mapping_used: Mapping; mapping_source: Record<string, string>;
  event_types: EventTypeRow[]; more_event_types: number; sample: Record<string, unknown>[]; rows_checked: number;
  rows_total_known: boolean; would_accept: number; would_skip_as_repeats: number; would_reject: number;
  reject_reasons: Record<string, number>; users: number; first_event: string | null; last_event: string | null; same_file_as: number | null;
}
export interface Upload {
  id: number; source: string; kind: string; filename: string; bytes: number; status: string; rows_read: number;
  accepted: number; duplicates: number; rejected: number; note: string | null; summary: Record<string, unknown>;
  scoring_status: string; score_run_id: number | null; stored_rejections: number; same_file_as: number | null;
  created_at: string; started_at: string | null; finished_at: string | null;
}
export interface Templates {
  required_columns: string[]; optional_columns: string[]; event_types: string[]; timestamps: string; never_send: string;
  samples: Record<string, { description: string; url: string }>;
}
export interface AuditRow { id: number; at: string; admin_id: number | null; action: string; target: string | null; detail: Record<string, unknown> }
