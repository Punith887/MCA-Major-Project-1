export type ForecastRisk =
  | "normal"
  | "moderate"
  | "high"
  | "critical";

export type ForecastTrend =
  | "increasing"
  | "decreasing"
  | "stable";

export type ForecastAlgorithm =
  | "Linear Regression"
  | "Persistence Baseline";

export interface ModelErrors {
  mae: number;
  rmse: number;
}

export interface ForecastValidation extends ModelErrors {
  test_samples: number;
}

export interface ModelComparison {
  linear_regression: ModelErrors;
  persistence_baseline: ModelErrors;
}

export interface ForecastPoint {
  minutes: 5 | 15 | 30;
  timestamp: string;
  predicted_value: number;
  risk: ForecastRisk;
  clipped: boolean;
}

export interface DataQuality {
  valid_samples: number;
  expected_samples: 60;
  completeness_percent: number;
  history_minutes: number;
  latest_sample_age_seconds: number | null;
  max_gap_seconds: number | null;
  status: "valid" | "insufficient";
}

export type PredictionErrorCode =
  | "insufficient_data"
  | "insufficient_samples"
  | "stale_data"
  | "insufficient_history"
  | "excessive_gaps";

export interface PredictionErrorResponse {
  detail: string;
  code?: PredictionErrorCode;
  metric?: "cpu" | "memory" | null;
  data_quality?: DataQuality | null;
}

export interface MetricForecast {
  data_quality: DataQuality;
  algorithm: ForecastAlgorithm;
  warnings: string[];
  model_comparison: ModelComparison;
  sample_count: number;
  latest_sample_at: string;
  current_value: number;
  trend: ForecastTrend;
  slope_per_minute: number;
  validation: ForecastValidation;
  predictions: ForecastPoint[];
}

export interface IntelligentRecommendation {
  resource: "host" | "minishop";
  metric: "cpu" | "memory";
  priority: "high" | "urgent";
  title: string;
  reason: string;
  actions: string[];
  requires_approval: true;
  execution_mode: "advisory";
}


export interface PredictiveAlert {
  alert_type: "predictive_utilization";
  resource: "host" | "minishop";
  metric: "cpu" | "memory";
  severity: "high" | "critical";
  current_value: number;
  threshold: 80 | 90;
  predicted_value: number;
  minutes_until_threshold: 5 | 15 | 30;
  predicted_at: string;
  peak_predicted_value: number;
  peak_horizon_minutes: 5 | 15 | 30;
  algorithm: ForecastAlgorithm;
  forecast_mae: number;
  forecast_warnings: string[];
  message: string;
}


export interface HostPredictionResponse {
  source: import("./host").HostMetricsProvider;
  generated_at: string;
  lookback_minutes: 60;
  step_seconds: 60;
  cpu: MetricForecast;
  memory: MetricForecast;
  alerts: PredictiveAlert[];
  recommendations: IntelligentRecommendation[];
  limitations: string[];
}


export interface MiniShopPredictionResponse {
  source: "minishop";
  container_id: string;
  generated_at: string;
  lookback_minutes: 60;
  step_seconds: 60;
  cpu_capacity_cores: 0.5;
  memory_limit_bytes: 268435456;
  cpu: MetricForecast;
  memory: MetricForecast;
  alerts: PredictiveAlert[];
  recommendations: IntelligentRecommendation[];
  limitations: string[];
}

export type PredictionResource = "host" | "minishop";

export type PredictionResponse =
  | HostPredictionResponse
  | MiniShopPredictionResponse;



