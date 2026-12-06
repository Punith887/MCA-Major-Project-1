import { api } from "./api";
import type { ArticleInput, KnowledgeArticle, RelatedKnowledge } from "../types/knowledge";

export async function searchArticles(project_id: string, q: string, status: string, runbooks: string, offset: number, signal?: AbortSignal) {
  return (await api.get<KnowledgeArticle[]>("/knowledge/articles", { params: {
    project_id, q, status, limit: 20, offset, has_runbook: runbooks === "all" ? undefined : runbooks === "yes",
  }, signal })).data;
}
export async function getArticle(id: string) {
  return (await api.get<KnowledgeArticle>(`/knowledge/articles/${id}`)).data;
}
export async function saveArticle(project_id: string, payload: ArticleInput, article?: KnowledgeArticle) {
  return article
    ? (await api.patch<KnowledgeArticle>(`/knowledge/articles/${article.id}`, { ...payload, expected_version: article.version })).data
    : (await api.post<KnowledgeArticle>("/knowledge/articles", { ...payload, project_id })).data;
}
export async function archiveArticle(article: KnowledgeArticle) {
  return (await api.post<KnowledgeArticle>(`/knowledge/articles/${article.id}/archive`, { expected_version: article.version })).data;
}
export async function relatedKnowledge(incidentId: string, signal?: AbortSignal) {
  return (await api.get<RelatedKnowledge>(`/knowledge/incidents/${incidentId}/related`, { signal })).data;
}
