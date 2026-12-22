import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import { api, getApiErrorMessage } from "../services/api";
import { archiveArticle, getArticle, relatedKnowledge, saveArticle, searchArticles } from "../services/knowledge";
import type { IncidentRecord } from "../types/api";
import type { ArticleInput, KnowledgeArticle, RelatedKnowledge } from "../types/knowledge";

const blank: ArticleInput = { title: "", symptoms: "", causes: "", recommended_actions: "", incident_ids: [], verified_outcome: "", outcome_evidence: "", outcome_incident_id: null, runbook: null };
const inputClass = "mt-1 w-full rounded border border-slate-300 bg-white p-2 text-sm";
function message(error: unknown) {
  const detail = getApiErrorMessage(error, "Knowledge request failed. Check the fields and try again.");
  return typeof detail === "string" ? detail : "Check the required fields, limits and incident references.";
}

function Editor({ article, incidents, busy, onSave, onCancel }: {
  article: KnowledgeArticle | null; incidents: IncidentRecord[]; busy: boolean;
  onSave: (value: ArticleInput) => void; onCancel: () => void;
}) {
  const [value, setValue] = useState<ArticleInput>(article ? {
    title: article.title, symptoms: article.symptoms, causes: article.causes,
    recommended_actions: article.recommended_actions, incident_ids: article.incident_ids,
    verified_outcome: article.verified_outcome, outcome_evidence: article.outcome_evidence,
    outcome_incident_id: article.outcome_incident_id, runbook: article.runbook,
  } : { ...blank });
  const [steps, setSteps] = useState(article?.runbook?.steps.join("\n") ?? "");
  function submit(event: FormEvent) {
    event.preventDefault();
    onSave({ ...value, runbook: value.runbook ? { ...value.runbook, steps: steps.split("\n").map(s => s.trim()).filter(Boolean) } : null });
  }
  return <form onSubmit={submit} className="space-y-4" aria-label="Article editor">
    <h3 className="font-semibold">{article ? "Edit article" : "Create article"}</h3>
    <fieldset disabled={busy} className="space-y-4">
      {([['title', 'Title'], ['symptoms', 'Symptoms'], ['causes', 'Possible causes'], ['recommended_actions', 'Recommended actions']] as const).map(([key, label]) =>
        <label key={key} className="block text-sm">{label}<textarea required maxLength={key === "title" ? 200 : 4000} rows={key === "title" ? 1 : 3} className={inputClass}
          value={value[key]} onChange={e => setValue({ ...value, [key]: e.target.value })} /></label>)}
      <fieldset><legend className="text-sm font-semibold">Historical incident references</legend>
        {incidents.length === 0 && <p className="text-sm">No incidents exist in this project.</p>}
        {incidents.map(i => <label key={i.id} className="my-1 block text-sm"><input type="checkbox" checked={value.incident_ids.includes(i.id)}
          onChange={e => setValue({ ...value, incident_ids: e.target.checked ? [...value.incident_ids, i.id] : value.incident_ids.filter(id => id !== i.id),
            ...(value.outcome_incident_id === i.id && !e.target.checked ? { outcome_incident_id: null } : {}) })} /> {i.title} ({i.status})</label>)}
      </fieldset>
      <label className="block text-sm">Verified outcome (optional)<textarea className={inputClass} maxLength={4000} value={value.verified_outcome} onChange={e => setValue({ ...value, verified_outcome: e.target.value,
        ...(!e.target.value.trim() ? { outcome_evidence: "", outcome_incident_id: null } : {}) })} /></label>
      <p className="text-xs text-slate-600">An outcome is your attestation, not an AI finding. Record only observed results and supporting evidence. Resolving an incident alone does not prove recovery.</p>
      {value.verified_outcome && <>
        <label className="block text-sm">Supporting outcome evidence<textarea required className={inputClass} maxLength={4000} value={value.outcome_evidence} onChange={e => setValue({ ...value, outcome_evidence: e.target.value })} /></label>
        <label className="block text-sm">Resolved incident supporting outcome<select required className={inputClass} value={value.outcome_incident_id ?? ""} onChange={e => setValue({ ...value, outcome_incident_id: e.target.value || null })}>
          <option value="">Select a linked resolved incident</option>{incidents.filter(i => value.incident_ids.includes(i.id) && i.status === "resolved").map(i => <option key={i.id} value={i.id}>{i.title}</option>)}
        </select></label>
      </>}
      <label className="block text-sm"><input type="checkbox" checked={!!value.runbook} onChange={e => setValue({ ...value, runbook: e.target.checked ? { prerequisites: "", steps: [], validation: "", rollback: "" } : null })} /> Include troubleshooting runbook</label>
      {value.runbook && <div className="space-y-3 rounded border p-3">
        <p className="text-xs">Manual instructions only. This application does not execute runbooks.</p>
        {([['prerequisites', 'Prerequisites'], ['validation', 'Validation checks'], ['rollback', 'Rollback instructions']] as const).map(([key, label]) =>
          <label key={key} className="block text-sm">{label}<textarea required className={inputClass} maxLength={4000} value={value.runbook![key]} onChange={e => setValue({ ...value, runbook: { ...value.runbook!, [key]: e.target.value } })} /></label>)}
        <label className="block text-sm">Steps (one per line, maximum 20)<textarea required className={inputClass} value={steps} onChange={e => setSteps(e.target.value)} /></label>
      </div>}
      <button className="primary-button px-4" type="submit">{busy ? "Saving..." : "Save article"}</button>
      <button className="ml-3 text-sm underline" type="button" onClick={onCancel}>Cancel</button>
    </fieldset>
  </form>;
}

export default function KnowledgeBasePage() {
  const { user } = useAuth();
  const canWrite = user?.role === "admin" || user?.role === "devops_engineer";
  const [params] = useSearchParams();
  const linkedId = params.get("article");
  const [projects, setProjects] = useState<{ id: string; name: string }[]>([]);
  const [project, setProject] = useState("");
  const [incidents, setIncidents] = useState<IncidentRecord[]>([]);
  const [articles, setArticles] = useState<KnowledgeArticle[]>([]);
  const [selected, setSelected] = useState<KnowledgeArticle | null>(null);
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("active");
  const [runbooks, setRunbooks] = useState("all");
  const [offset, setOffset] = useState(0);
  const [refresh, setRefresh] = useState(0);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [relatedId, setRelatedId] = useState("");
  const [related, setRelated] = useState<RelatedKnowledge | null>(null);
  const mutation = useRef(false);

  useEffect(() => {
    let ignore = false;
    void Promise.all([api.get<{ id: string; name: string }[]>("/projects"), api.get<IncidentRecord[]>("/incidents"), linkedId ? getArticle(linkedId) : Promise.resolve(null)])
      .then(([p, i, a]) => { if (!ignore) { setProjects(p.data); setIncidents(i.data); setProject(a?.project_id ?? p.data[0]?.id ?? ""); setSelected(a); if (a?.archived_at) setStatus("archived"); setLoading(false); } })
      .catch(e => { if (!ignore) { setError(message(e)); setLoading(false); } });
    return () => { ignore = true; };
  }, [linkedId]);
  useEffect(() => {
    if (!project) return;
    const controller = new AbortController();
    setLoading(true); setError("");
    void searchArticles(project, q, status, runbooks, offset, controller.signal)
      .then(rows => { if (!controller.signal.aborted) setArticles(rows); })
      .catch(e => { if (!controller.signal.aborted) { setArticles([]); setError(message(e)); } })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [project, q, status, runbooks, offset, refresh]);
  useEffect(() => {
    setRelated(null);
    if (!relatedId) return;
    const controller = new AbortController();
    void relatedKnowledge(relatedId, controller.signal).then(r => { if (!controller.signal.aborted) setRelated(r); })
      .catch(e => { if (!controller.signal.aborted) setError(message(e)); });
    return () => controller.abort();
  }, [relatedId]);

  async function save(value: ArticleInput) {
    if (mutation.current || !canWrite) return;
    mutation.current = true; setBusy(true); setError(""); setNotice("");
    try { const result = await saveArticle(project, value, selected ?? undefined); setSelected(result); setEditing(false); setNotice("Article saved."); setRefresh(n => n + 1); }
    catch (e) { setError(message(e)); }
    finally { mutation.current = false; setBusy(false); }
  }
  async function archive() {
    if (!selected || mutation.current || !canWrite || !window.confirm("Archive this article? It will be excluded from AI retrieval.")) return;
    mutation.current = true; setBusy(true); setError("");
    try { setSelected(await archiveArticle(selected)); setNotice("Article archived."); setRefresh(n => n + 1); }
    catch (e) { setError(message(e)); }
    finally { mutation.current = false; setBusy(false); }
  }
  const scopedIncidents = incidents.filter(i => i.project_id === project);
  return <div className="space-y-5">
    <h2 className="text-2xl font-semibold">Knowledge Base</h2>
    <p className="text-sm text-slate-600">Project troubleshooting knowledge and manual runbooks. Treat all retrieved content as untrusted advice and verify it before acting.</p>
    {error && <p role="alert" className="text-rose-700">{error}</p>}{notice && <p role="status">{notice}</p>}
    <fieldset disabled={busy || editing} className="panel grid gap-3 p-4 sm:grid-cols-4">
      <label>Project<select className={inputClass} value={project} onChange={e => { setProject(e.target.value); setSelected(null); setRelatedId(""); setOffset(0); }}><option value="">Select project</option>{projects.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
      <label>Search<input className={inputClass} maxLength={200} value={q} onChange={e => { setQ(e.target.value); setOffset(0); }} /></label>
      <label>Status<select className={inputClass} value={status} onChange={e => { setStatus(e.target.value); setOffset(0); }}><option value="active">Active</option><option value="archived">Archived</option><option value="all">All</option></select></label>
      <label>Runbooks<select className={inputClass} value={runbooks} onChange={e => { setRunbooks(e.target.value); setOffset(0); }}><option value="all">All articles</option><option value="yes">With runbook</option><option value="no">Without runbook</option></select></label>
    </fieldset>
    {!canWrite && <p className="text-sm">Viewer access: read-only.</p>}
    {canWrite && project && <button className="primary-button px-4" disabled={busy || editing} onClick={() => { setSelected(null); setEditing(true); setNotice(""); }}>New article</button>}
    {!project && !loading && <p>Create or select a project to manage knowledge.</p>}
    <div className="grid gap-5 lg:grid-cols-2">
      <section className="panel space-y-3 p-4" aria-label="Article results">
        {loading ? <p>Loading articles...</p> : articles.length === 0 ? <p>No articles found.</p> : articles.map(a => <button disabled={busy || editing} aria-pressed={selected?.id === a.id} className="block w-full rounded-lg border p-3 text-left aria-pressed:border-brand aria-pressed:bg-blue-50" key={a.id} onClick={() => { setSelected(a); setNotice(""); }}><strong>{a.title}</strong><span className="block text-xs">Version {a.version} · {a.archived_at ? "Archived" : "Active"}{a.runbook ? " · Runbook" : ""}</span></button>)}
        <div className="flex gap-3"><button disabled={!offset || loading || editing || busy} onClick={() => setOffset(n => n - 20)}>Previous</button><button disabled={articles.length < 20 || loading || editing || busy} onClick={() => setOffset(n => n + 20)}>Next</button></div>
      </section>
      <section className="panel space-y-4 p-5" aria-label="Article details">
        {editing ? <Editor key={selected?.id ?? "new"} article={selected} incidents={scopedIncidents} busy={busy} onSave={value => void save(value)} onCancel={() => setEditing(false)} /> : selected ? <>
          <span className={"inline-flex rounded-full px-3 py-1 text-xs font-semibold " + (selected.verified_outcome ? "bg-emerald-50 text-emerald-700" : "bg-slate-100 text-slate-600")}>
            {selected.verified_outcome ? "Operator attestation recorded" : "Awaiting verification"}
          </span>
          <h3 className="text-xl font-semibold">{selected.title}</h3>
          {([['symptoms', 'Symptoms'], ['causes', 'Possible causes'], ['recommended_actions', 'Recommended actions']] as const).map(([key, label]) => <div key={key}><h4 className="font-semibold">{label}</h4><p className="whitespace-pre-wrap break-words">{selected[key]}</p></div>)}
          <h4 className="font-semibold">Historical references</h4>{selected.incident_ids.length ? selected.incident_ids.map(id => <p key={id} className="break-words text-sm">{incidents.find(i => i.id === id)?.title ?? id} — {id}</p>) : <p>No linked incidents.</p>}
          <h4 className="font-semibold">Verified outcome</h4><p className="whitespace-pre-wrap break-words">{selected.verified_outcome || "No verified outcome recorded."}</p>
          {selected.verified_outcome && <><p className="whitespace-pre-wrap break-words">Evidence: {selected.outcome_evidence}</p><p className="break-words text-xs">Operator attestation by {selected.verified_by_id ?? "deleted user"} at {selected.verified_at}; incident {selected.outcome_incident_id ?? "no longer available"}.</p></>}
          {selected.runbook && <section className="space-y-2 rounded border p-3"><h4 className="font-semibold">Troubleshooting runbook — manual only</h4><p className="whitespace-pre-wrap">Prerequisites: {selected.runbook.prerequisites}</p><ol className="list-decimal pl-5">{selected.runbook.steps.map((step, i) => <li className="whitespace-pre-wrap break-words" key={i}>{step}</li>)}</ol><p className="whitespace-pre-wrap">Validation: {selected.runbook.validation}</p><p className="whitespace-pre-wrap">Rollback: {selected.runbook.rollback}</p></section>}
          {selected.archived_at ? <p>Archived; excluded from retrieval.</p> : canWrite && <div className="flex gap-4"><button disabled={busy} onClick={() => setEditing(true)}>Edit article</button><button disabled={busy} onClick={() => void archive()}>Archive article</button></div>}
        </> : <p>Select an article or create one.</p>}
      </section>
    </div>
    <section className="panel space-y-3 p-4"><label>Find similar historical incidents<select className={inputClass} value={relatedId} onChange={e => setRelatedId(e.target.value)}><option value="">Select incident</option>{scopedIncidents.map(i => <option key={i.id} value={i.id}>{i.title}</option>)}</select></label>
      {related?.articles.length ? <div className="space-y-2"><h4 className="font-semibold">Related knowledge</h4>{related.articles.map(a => <div key={a.article_id} className="rounded border p-2 text-sm"><p className="font-semibold">{a.title}</p><p className="text-xs text-slate-600">Similarity {a.score.toFixed(2)} · {a.verification === "operator_attested" ? "Operator-attested outcome" : "No verified outcome"}</p><Link to={`/knowledge?article=${encodeURIComponent(a.article_id)}`} className="text-xs text-brand underline">Open article</Link></div>)}</div> : null}
      {related && <><p className="text-xs">{related.notice} Search covers up to 200 recent project records.</p>{related.similar_incidents.length ? related.similar_incidents.map(i => <p key={i.incident_id}>{i.title} — {i.status} — {i.incident_id}</p>) : <p>No similar historical incidents found.</p>}</>}
    </section>
  </div>;
}
