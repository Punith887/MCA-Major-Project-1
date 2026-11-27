import { api } from "./api";
import type { HostPredictionResponse } from "../types/predictions";

export async function getHostPredictions(
  signal?: AbortSignal,
): Promise<HostPredictionResponse> {
  const response = await api.get<HostPredictionResponse>(
    "/predictions/host",
    { signal },
  );

  return response.data;
}

import type { MiniShopPredictionResponse } from "../types/predictions";

export async function getMiniShopPredictions(
  signal?: AbortSignal,
): Promise<MiniShopPredictionResponse> {
  const response = await api.get<MiniShopPredictionResponse>(
    "/predictions/minishop",
    { signal },
  );

  return response.data;
}
