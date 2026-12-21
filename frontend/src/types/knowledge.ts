export interface Runbook {
  prerequisites: string;
  steps: string[];
  validation: string;
  rollback: string;
}
export interface ArticleInput {
  title: string;
  symptoms: string;
  causes: string;
  recommended_actions: string;
  incident_ids: string[];
  verified_outcome: string;
  outcome_evidence: string;
  outcome_incident_id: string | null;
  runbook: Runbook | null;
}
export interface KnowledgeArticle extends ArticleInput {
  id: string;
  project_id: string;
  version: number;
  created_by_id: string | null;
  updated_by_id: string | null;
  verified_by_id: string | null;
  verified_at: string | null;
  archived_at: string | null;
  created_at: string;
  updated_at: string;
}
export interface RelatedKnowledge {
  articles: {
    article_id: string; version?: number | null; match?: "linked" | "terms" | "concept" | null; title: string; score: number; symptoms: string; causes: string;
    recommended_actions: string; verified_outcome: string; outcome_incident_id: string | null;
    verification: "operator_attested" | "not_recorded";
  }[];
  similar_incidents: { same_http_signal?: boolean; incident_id: string; title: string; status: string; detected_at: string; resolved_at: string | null; score: number }[];
  method: string;
  untrusted: true;
  notice: string;
}
