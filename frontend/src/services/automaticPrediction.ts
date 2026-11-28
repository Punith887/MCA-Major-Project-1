import { api } from "./api";

import type {
  AutomaticMonitorStatus,
  AutomaticMonitorConfig,
  PredictiveAlertHistory,
} from "../types/automaticPrediction";

const endpoint = "/predictions/automatic";

export async function getAutomaticMonitorStatus(
  signal?: AbortSignal,
): Promise<AutomaticMonitorStatus> {
  const response = await api.get<AutomaticMonitorStatus>(
    `${endpoint}/status`,
    { signal },
  );

  return response.data;
}

export async function configureAutomaticMonitor(
  config: AutomaticMonitorConfig,
  signal?: AbortSignal,
): Promise<AutomaticMonitorStatus> {
  const response = await api.post<AutomaticMonitorStatus>(
    `${endpoint}/config`,
    config,
    { signal },
  );

  return response.data;
}

export async function getPredictiveAlertHistory(
  limit = 10,
  offset = 0,
  signal?: AbortSignal,
): Promise<PredictiveAlertHistory> {
  const response = await api.get<PredictiveAlertHistory>(
    `${endpoint}/alerts`,
    {
      params: { limit, offset },
      signal,
    },
  );

  return response.data;
}
