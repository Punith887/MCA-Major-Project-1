import type { LogSearchResponse, LogSeverity } from "../types/api";
import { api } from "./api";

export async function searchLogs(params: {
  projectId: string;
  source: "backend" | "minishop";
  start: string;
  end: string;
  severity?: LogSeverity;
  search?: string;
}): Promise<LogSearchResponse> {
  const response = await api.get<LogSearchResponse>("/logs", {
    params: {
      project_id: params.projectId,
      source: params.source,
      start: params.start,
      end: params.end,
      page: 1,
      page_size: 100,
      ...(params.severity ? { level: params.severity } : {}),
      ...(params.search ? { search: params.search } : {}),
    },
  });
  return response.data;
}
