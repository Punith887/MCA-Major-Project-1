export type AutomaticMonitorState =
  | "unavailable"
  | "paused"
  | "pause_unverified"
  | "runtime_mismatch"
  | "waiting"
  | "delayed"
  | "degraded"
  | "active";

export interface AutomaticMonitorRun {
  finished_at: number;
  successful: boolean;
}

export interface AutomaticMonitorStatus {
  resource_id: string;
  enabled: boolean;
  scheduler_available: boolean;
  interval_seconds: number;
  status: AutomaticMonitorState;
  last_run: AutomaticMonitorRun | null;
  retired_preferences?: { resource_id: string; resource_name: string }[];
}

export interface AutomaticMonitorConfig {
  enabled: boolean;
  resource_id?: string;
}

export interface PersistentPredictiveAlert {
  id: string;
  metric: "cpu" | "memory";
  severity: "high" | "critical";
  current_value: number;
  predicted_value: number;
  threshold: 80 | 90;
  horizon_minutes: 5 | 15 | 30;
  predicted_at: string;
  detected_at: string;
}

export interface PredictiveAlertHistory {
  resource_id: string;
  limit: number;
  offset: number;
  has_more: boolean;
  items: PersistentPredictiveAlert[];
}
