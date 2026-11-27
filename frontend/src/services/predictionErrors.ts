import axios from "axios";
import type {
  DataQuality,
  PredictionErrorCode,
  PredictionErrorResponse,
} from "../types/predictions";

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object"
    && value !== null
    && !Array.isArray(value);
}

function isNonNegativeNumber(value: unknown): value is number {
  return typeof value === "number"
    && Number.isFinite(value)
    && value >= 0;
}

function isNullableNumber(value: unknown): boolean {
  return value === null || isNonNegativeNumber(value);
}

function isDataQuality(value: unknown): value is DataQuality {
  if (!isRecord(value)) return false;

  return (
    isNonNegativeNumber(value.valid_samples)
    && Number.isInteger(value.valid_samples)
    && value.expected_samples === 60
    && isNonNegativeNumber(value.completeness_percent)
    && value.completeness_percent <= 100
    && isNonNegativeNumber(value.history_minutes)
    && isNullableNumber(value.latest_sample_age_seconds)
    && isNullableNumber(value.max_gap_seconds)
    && (
      value.status === "valid"
      || value.status === "insufficient"
    )
  );
}

function isPredictionErrorCode(
  value: unknown,
): value is PredictionErrorCode {
  return (
    value === "insufficient_data"
    || value === "insufficient_samples"
    || value === "stale_data"
    || value === "insufficient_history"
    || value === "excessive_gaps"
  );
}

export function getPredictionError(
  error: unknown,
  fallback: string,
): PredictionErrorResponse {
  if (!axios.isAxiosError(error)) {
    return { detail: fallback };
  }

  const body: unknown = error.response?.data;

  if (!isRecord(body)) {
    return { detail: fallback };
  }

  const result: PredictionErrorResponse = {
    detail:
      typeof body.detail === "string" && body.detail.trim()
        ? body.detail
        : fallback,
  };

  if (error.response?.status !== 503) {
    return result;
  }

  if (
    isPredictionErrorCode(body.code)
    && isDataQuality(body.data_quality)
    && body.data_quality.status === "insufficient"
  ) {
    result.code = body.code;
    result.data_quality = body.data_quality;

    if (body.metric === "cpu" || body.metric === "memory") {
      result.metric = body.metric;
    }
  }

  return result;
}
