export type UserRole = "admin" | "devops_engineer" | "viewer";

export interface User {
  id: string;
  full_name: string;
  email: string;
  role: UserRole;
  is_active: boolean;
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: "bearer";
  user: User;
}

export interface ActivityItem {
  action: string;
  resource_type: string;
  created_at: string;
}

export interface DashboardOverview {
  data_source: "database";
  monitoring_connected: boolean;
  total_monitored_resources: number;
  healthy_resources: number;
  warning_resources: number;
  critical_resources: number;
  open_incidents: number;
  recent_deployments: number;
  recent_activity: ActivityItem[];
}

export interface HostMetricSample {
  timestamp: string;
  cpu_percent: number;
  memory_percent: number;
}

export interface HostMetricsResponse {
  job: import("./host").HostMetricsProvider;
  lookback_minutes: number;
  step_seconds: number;
  queried_at: string;
  samples: HostMetricSample[];
}

export interface IncidentRecord {
  id: string;
  project_id: string;
  resource_id: string | null;
  title: string;
  description: string | null;
  severity: "low" | "medium" | "high" | "critical";
  status: "open" | "acknowledged" | "resolved";
  detected_at: string;
  resolved_at: string | null;
  acknowledged_at: string | null;
  acknowledged_by_id: string | null;
  resolved_by_id: string | null;
  updated_at: string;
}

export interface DeploymentRecord {
  id: string;
  version: string;
  environment: string;
  status: string;
  created_at: string;
}

export interface ApiError {
  detail?: string;
}

export type LogSeverity = "DEBUG" | "INFO" | "WARNING" | "ERROR" | "CRITICAL" | "UNKNOWN";
export type LogCategory = "minishop" | "backend" | "authentication" | "ml_engine" | "incident_management";

export interface LogEvent {
  method?: string;
  error_category?: string;
  event_id: string;
  timestamp: string;
  service: "backend" | "minishop";
  category: LogCategory;
  severity: LogSeverity;
  message: string;
  status_code?: number;
  request_id?: string;
  incident_id?: string;
}

export interface LogSearchResponse {
  events: LogEvent[];
  truncated: boolean;
  invalid_entries: number;
  matched_within_cap: number;
  has_more: boolean;
}
