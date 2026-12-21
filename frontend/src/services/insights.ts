import axios from "axios";
import { api } from "./api";
import type { IncidentInsight, InsightFallbackReason } from "../types/insights";

// Backend Settings caps insight_timeout_seconds at 30. Leave 5 seconds for HTTP overhead.
// Override only this request; preserve the shared client's existing timeout.
export const INSIGHT_REQUEST_TIMEOUT_MS = 35_000;

export const fallbackMessages: Record<InsightFallbackReason, string> = {
  not_configured: "AI generation is not configured. An evidence-based summary is shown instead.",
  no_evidence: "There are no usable linked measurements for AI analysis yet.",
  busy: "The analysis service is busy. An evidence-based summary is shown instead.",
  throttled: "Analysis requests are temporarily limited. An evidence-based summary is shown instead.",
  rate_limited: "The AI provider has reached its request limit. An evidence-based summary is shown instead.",
  timeout: "AI generation took too long. An evidence-based summary is shown instead.",
  invalid_response: "The AI response could not be validated. An evidence-based summary is shown instead.",
  provider_unavailable: "AI generation is temporarily unavailable. An evidence-based summary is shown instead.",
};

function record(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}
function strings(value: unknown): value is string[] {
  return Array.isArray(value) && value.length <= 5 && value.every((item) => typeof item === "string");
}

function relatedKnowledge(value: unknown): value is NonNullable<IncidentInsight["knowledge"]> {
  if (!record(value) || value.untrusted !== true || (value.method !== "lexical_overlap_recent_200" && value.method !== "concept_lexical_recent_200" && value.method !== "bm25_concept_linked_200")
    || typeof value.notice !== "string" || !Array.isArray(value.articles) || value.articles.length > 5
    || !Array.isArray(value.similar_incidents) || value.similar_incidents.length > 5) return false;
  const articlesValid = value.articles.every((article) => record(article)
    && (article.version == null || (typeof article.version === "number" && Number.isInteger(article.version)))
    && (article.match == null || article.match === "linked" || article.match === "terms" || article.match === "concept")
    && typeof article.article_id === "string" && typeof article.title === "string"
    && typeof article.score === "number" && Number.isFinite(article.score) && article.score >= 0 && article.score <= 1
    && typeof article.symptoms === "string" && typeof article.causes === "string"
    && typeof article.recommended_actions === "string" && typeof article.verified_outcome === "string"
    && (article.outcome_incident_id === null || typeof article.outcome_incident_id === "string")
    && (article.verification === "operator_attested" || article.verification === "not_recorded"));
  const incidentsValid = value.similar_incidents.every((incident) => record(incident)
    && typeof incident.incident_id === "string" && typeof incident.title === "string"
    && (incident.same_http_signal === undefined || typeof incident.same_http_signal === "boolean")
    && typeof incident.status === "string" && typeof incident.detected_at === "string"
    && (incident.resolved_at === null || typeof incident.resolved_at === "string")
    && typeof incident.score === "number" && Number.isFinite(incident.score) && incident.score >= 0 && incident.score <= 1);
  return articlesValid && incidentsValid;
}

// Protect the page from an incompatible or malformed response without another dependency.
export function isIncidentInsight(value: unknown): value is IncidentInsight {
  if (!record(value)) return false;
  const providers = ["deterministic", "local", "gemini"];
  if (typeof value.summary !== "string" || !strings(value.evidence_refs)
    || !strings(value.uncertainties) || !strings(value.suggested_checks)
    || !providers.includes(String(value.provider)) || !providers.includes(String(value.requested_provider))
    || !(value.model === null || typeof value.model === "string") || value.advisory_only !== true
    || !(value.fallback_reason === null || (typeof value.fallback_reason === "string"
      && Object.hasOwn(fallbackMessages, value.fallback_reason)))
    || !(value.knowledge === null || value.knowledge === undefined || relatedKnowledge(value.knowledge))
    || !(value.retry_after_seconds === null || (typeof value.retry_after_seconds === "number"
      && Number.isFinite(value.retry_after_seconds) && value.retry_after_seconds >= 0))
    || !Array.isArray(value.evidence) || value.evidence.length > 5
    || !Array.isArray(value.observations) || value.observations.length > 5) return false;
  const refs = new Set<string>();
  for (const item of value.evidence) {
    if (!record(item) || typeof item.reference !== "string" || !/^E[1-5]$/.test(item.reference)
      || refs.has(item.reference) || typeof item.observed_at !== "string" || !record(item.metrics)
      || !Object.values(item.metrics).every((metric) => typeof metric === "number" && Number.isFinite(metric))) return false;
    refs.add(item.reference);
  }
  return value.evidence_refs.every((ref) => refs.has(ref)) && value.observations.every((item) =>
    record(item) && typeof item.text === "string" && strings(item.evidence_refs)
    && item.evidence_refs.every((ref) => refs.has(ref)),
  );
}

export { relatedKnowledge };

export async function generateIncidentInsight(incidentId: string, signal: AbortSignal): Promise<IncidentInsight> {
  const response = await api.post<unknown>(`/incidents/${encodeURIComponent(incidentId)}/insights`, undefined, {
    timeout: INSIGHT_REQUEST_TIMEOUT_MS, signal,
  });
  if (!isIncidentInsight(response.data)) throw new Error("Invalid insight response");
  return response.data;
}

export function boundedRetrySeconds(value: unknown, defaultSeconds = 60): number {
  let seconds = typeof value === "number" ? value : typeof value === "string" ? Number(value) : NaN;
  if (!Number.isFinite(seconds) && typeof value === "string") {
    seconds = (Date.parse(value) - Date.now()) / 1000;
  }
  return Number.isFinite(seconds) ? Math.max(1, Math.min(300, Math.ceil(seconds))) : defaultSeconds;
}

export function insightRequestError(error: unknown): { message: string; retrySeconds?: number } {
  if (axios.isAxiosError(error)) {
    const status = error.response?.status;
    if (status === 429) return {
      message: "Too many analysis requests. Please wait before trying again.",
      retrySeconds: boundedRetrySeconds(error.response?.headers["retry-after"]),
    };
    if (status === 401) return { message: "Your session has expired. Please sign in again." };
    if (status === 403) return { message: "You do not have permission to analyze this incident." };
    if (status === 404) return { message: "This incident or its analysis is unavailable. Refresh the incident list." };
    if (error.code === "ECONNABORTED" || error.code === "ETIMEDOUT") return {
      message: "The analysis request timed out. You can try again manually.",
    };
  }
  // Never render raw HTTP bodies, stack traces, or provider errors.
  return { message: "Analysis could not be loaded. Please try again." };
}
