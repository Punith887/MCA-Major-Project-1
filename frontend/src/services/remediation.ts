import { api } from "./api";
export type OperationState = "PENDING" | "APPROVED" | "REJECTED" | "RUNNING" | "SUCCEEDED" | "FAILED" | "CANCELLED";
export type OperationAction = "health_check" | "resource_diagnostics" | "minishop_restart_prepare" | "minishop_restart";
export interface Proposal {
  id: string; project_id: string; resource_id: string; incident_id: string | null;
  predictive_alert_id: string | null; knowledge_article_id: string | null;
  action: OperationAction; state: OperationState; version: number; runtime_id: string;
  evidence: { incident?: { title: string; status: string }; predictive_alert?: { metric: string; current_value: number; predicted_value: number }; knowledge?: { title: string; version: number } };
  policy: { autonomous?: { revision: number }; allowed: boolean; checks: string[]; cooldown_seconds: number };
  decision_reason: string | null; created_at: string; expires_at: string;
}
export interface Execution {
  id: string; proposal_id: string; state: OperationState; mode: "dry_run" | "read_only" | "preparation" | "restart";
  started_at: string; deadline_at: string; finished_at: string | null;
  result: { code?: string; infrastructure_changed?: boolean | null };
  health: { status?: string; recovery_claimed?: boolean; samples?: { sample_time: number }[]; after?: { observed_at: string; healthy: boolean; running: boolean } };
}
export interface Control { autonomy?: { enabled: boolean; available: boolean; revision: number; resource_id: string | null; reason: string }; disabled: boolean; effective_disabled: boolean; version: number; readonly_enabled: boolean; actual_restart_enabled: boolean }
export interface Context {
  resources: { id: string; name: string }[];
  incidents: { id: string; resource_id: string | null; title: string; status: string }[];
  alerts: { id: string; resource_id: string; metric: string; predicted_value: number }[];
  articles: { id: string; title: string }[];
}
export interface ProposalInput { project_id: string; resource_id: string; incident_id: string | null; predictive_alert_id: string | null; knowledge_article_id: string | null; action: OperationAction; request_key: string }
export async function loadOperations(projectId: string, signal: AbortSignal, offset = 0) {
  const [proposals, executions, context, control] = await Promise.all([
    api.get<Proposal[]>("/remediation/proposals", { params: { project_id: projectId, offset }, signal }),
    api.get<Execution[]>("/remediation/executions", { params: { project_id: projectId, offset }, signal }),
    api.get<Context>("/remediation/context", { params: { project_id: projectId }, signal }),
    api.get<Control>(`/remediation/projects/${projectId}/control`, { signal }),
  ]);
  return { proposals: proposals.data, executions: executions.data, context: context.data, control: control.data };
}
export const propose = async (payload: ProposalInput) => (await api.post<Proposal>("/remediation/proposals", payload)).data;
export const decide = async (proposal: Proposal, decision: "approve" | "reject" | "cancel", reason: string) =>
  (await api.post(`/remediation/proposals/${proposal.id}/decision`, { decision, reason, expected_version: proposal.version })).data;
export const execute = async (proposal: Proposal, dry_run: boolean, request_key: string) =>
  (await api.post<Execution>(`/remediation/proposals/${proposal.id}/execute`, { dry_run, request_key, expected_version: proposal.version }, { timeout: proposal.action === "minishop_restart" ? 195_000 : 35_000 })).data;
export const changeControl = async (projectId: string, control: Control, disabled: boolean) =>
  (await api.post(`/remediation/projects/${projectId}/control`, { disabled, expected_version: control.version })).data;
export const reconcile = async (projectId: string) => (await api.post(`/remediation/projects/${projectId}/reconcile`)).data;
