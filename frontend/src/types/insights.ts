export type InsightProvider = "deterministic" | "local" | "gemini";
export type InsightFallbackReason =
  | "not_configured" | "no_evidence" | "busy" | "throttled" | "rate_limited"
  | "timeout" | "invalid_response" | "provider_unavailable";

export interface IncidentInsight {
  knowledge?: import("./knowledge").RelatedKnowledge | null;
  summary: string;
  evidence_refs: string[];
  observations: { text: string; evidence_refs: string[] }[];
  uncertainties: string[];
  suggested_checks: string[];
  provider: InsightProvider;
  requested_provider: InsightProvider;
  model: string | null;
  advisory_only: true;
  fallback_reason: InsightFallbackReason | null;
  retry_after_seconds: number | null;
  evidence: { reference: string; observed_at: string; metrics: Record<string, number> }[];
}
