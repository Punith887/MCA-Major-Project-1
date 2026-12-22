import { useCapabilities } from "../services/capabilities";
import { useEffect, useRef, useState } from "react";
import Comparison from "../components/Comparison";
import { Link } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import { api } from "../services/api";
import { changeControl, decide, execute, loadOperations, propose, reconcile, type OperationAction, type Proposal } from "../services/remediation";

const input = "mt-1 w-full rounded border border-slate-300 bg-white p-2 text-sm";
const labels: Record<OperationAction, string> = { minishop_restart: "Restart MiniShop (service interruption)", health_check: "Health check", resource_diagnostics: "Resource diagnostics", minishop_restart_prepare: "MiniShop restart preparation" };

export default function AutonomousOperationsPage() {
  const { user } = useAuth();
  const canOperate = user?.role === "admin" || user?.role === "devops_engineer";
  const [projects, setProjects] = useState<{ id: string; name: string }[]>([]);
  const [project, setProject] = useState("");
  const [data, setData] = useState<Awaited<ReturnType<typeof loadOperations>> | null>(null);
  const [resource, setResource] = useState("");
  const [incident, setIncident] = useState("");
  const [alert, setAlert] = useState("");
  const [article, setArticle] = useState("");
  const [action, setAction] = useState<OperationAction>("health_check");
  const [reason, setReason] = useState("");
  const [confirmed, setConfirmed] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [stopping, setStopping] = useState(false);
  const stopInFlight = useRef(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [refresh, setRefresh] = useState(0);
  const [offset, setOffset] = useState(0);
  const mutation = useRef(false);
  const keys = useRef(new Map<string, string>());
  const keyFor = (operation: string) => {
    let key = keys.current.get(operation);
    if (!key) { key = crypto.randomUUID(); keys.current.set(operation, key); }
    return key;
  };
  useEffect(() => {
    const controller = new AbortController();
    void api.get<{ id: string; name: string }[]>("/projects", { signal: controller.signal }).then(r => {
      if (!controller.signal.aborted) { setProjects(r.data); setProject(r.data[0]?.id ?? ""); setLoading(false); }
    }).catch(() => { if (!controller.signal.aborted) { setError("Projects could not be loaded. Reload this page to retry."); setLoading(false); } });
    return () => controller.abort();
  }, []);
  useEffect(() => {
    setData(null); setConfirmed(null);
    if (!project) { setLoading(false); return; }
    const controller = new AbortController();
    setLoading(true);
    void loadOperations(project, controller.signal, offset).then(result => {
      if (!controller.signal.aborted) {
        setData(result);
        // Refresh can remove resolved evidence, archived articles or old resources.
        // Never retain hidden selections and submit them under a new context.
        setResource(current => result.context.resources.some(row => row.id === current) ? current : "");
        setIncident(current => result.context.incidents.some(row => row.id === current && row.resource_id === resource && row.status !== "resolved") ? current : "");
        setAlert(current => result.context.alerts.some(row => row.id === current && row.resource_id === resource) ? current : "");
        setArticle(current => result.context.articles.some(row => row.id === current) ? current : "");
      }
    }).catch(() => { if (!controller.signal.aborted) setError("Operations could not be loaded. Refresh to retry."); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [project, refresh, offset]);

  async function mutate(work: () => Promise<unknown>, success: string) {
    if (mutation.current || stopInFlight.current || !canOperate) return;
    mutation.current = true; setBusy(true); setError(""); setNotice("");
    try { await work(); setNotice(success); setConfirmed(null); setReason(""); }
    catch { setError("Operation was not confirmed. Refresh history before retrying; permissions, policy, evidence, version or cooldown may have changed."); }
    finally { mutation.current = false; setBusy(false); setRefresh(n => n + 1); }
  }
  function run(p: Proposal, dryRun: boolean) {
    if (!dryRun && p.action === "minishop_restart") return;
    return mutate(() => execute(p, dryRun, keyFor("execute:" + p.id + ":" + dryRun)), "Execution recorded. Review its mode, outcome and health verification below.");
  }
  async function emergencyStop() {
    if (!data || !canOperate || stopInFlight.current) return;
    stopInFlight.current = true; setStopping(true);
    try {
      await changeControl(project, data.control, true);
      setNotice("Emergency stop recorded. Remediation cancellation recorded; already-sent reads may finish. Stop any armed demonstration separately or await its expiry.");
    } catch { setError("Emergency stop was not confirmed. Refresh controls and retry."); }
    finally { stopInFlight.current = false; setStopping(false); setRefresh(n => n + 1); }
  }
  const { available, error: discoveryError } = useCapabilities();
  const [showArchive, setShowArchive] = useState(false);
  const disabled = busy || stopping || loading || !data || data.control.effective_disabled;
  return <div className="space-y-5">
    <header><h2 className="text-2xl font-semibold">Autonomous Operations</h2><p className="mt-2 text-sm text-slate-600">Actual restart and automatic restart authorization are disabled in this workspace. Dry-runs do not contact infrastructure; read-only checks and restart preparation never change it.</p></header>
    {busy && confirmed && data?.proposals.some(p => p.id === confirmed && p.action === "minishop_restart" && p.state === "APPROVED") && <p role="status">Request in progress. Wait for evidence before assuming recovery.</p>}
    {error && <p role="alert" className="text-rose-700">{error}</p>}
    {notice && <p role="status">{notice}</p>}
    <div className="flex items-end gap-4"><label className="flex-1">Project<select className={input} value={project} disabled={busy || stopping} onChange={e => { setProject(e.target.value); setResource(""); setIncident(""); setAlert(""); setArticle(""); setOffset(0); setError(""); }}><option value="">Select project</option>{projects.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label><button disabled={busy || loading || !project} onClick={() => { setError(""); setRefresh(n => n + 1); }}>Refresh</button></div>
    {discoveryError && <p role="alert">{discoveryError}</p>}
    {available && !available.comparison && <p className="panel p-4">Manual DevOps vs Intelligent AIOps comparison evidence is unavailable on this server.</p>}
    {available?.archive && user?.role === "admin" && <details className="panel p-4" onToggle={e => setShowArchive(e.currentTarget.open)}>
      <summary className="cursor-pointer font-semibold">View isolated GCP comparison</summary>
      {showArchive && <Comparison project="isolated" revision={refresh}/>}
    </details>}
    {available?.comparison && project && <Comparison key={project} project={project} revision={refresh}/> }
    {loading && <p role="status">Loading operations...</p>}
    {!loading && !project && <p>No projects available.</p>}
    {data && <>
      <section className="panel space-y-3 border-l-4 border-l-amber-500 p-4"><h3 className="font-semibold">Execution controls</h3><p>Emergency stop: {data.control.effective_disabled ? "ACTIVE" : "inactive"}. Read-only executor: {data.control.readonly_enabled ? "enabled" : "disabled"}. Server restart setting: {data.control.actual_restart_enabled ? "enabled" : "disabled"}. Emergency stop cannot undo an accepted restart.</p>
        {data.control.autonomy && <div className="space-y-2 rounded border p-3">
          <h4 className="font-semibold">Autonomous MiniShop recovery {data.control.autonomy.enabled ? "ON" : "OFF"}</h4>
          <p>{data.control.autonomy.reason}</p>
          <p className="break-all text-xs">Pinned resource {data.control.autonomy.resource_id ?? "unavailable"}</p>
          <p>Three consecutive HTTP failure intervals over at least 15 seconds permit one restart. Service will be interrupted. One attempt per hour, no retries. Re-arming is disabled here. Manual DevOps cancels authorization. Gemini is advisory only.</p>
          {canOperate && <button className="rounded border px-3 py-2" disabled={busy || !data.control.autonomy.enabled}
            onClick={() => {
              const policy = data.control.autonomy;
              if (!policy?.enabled) return;
              void mutate(async () => { await api.post(`/remediation/projects/${project}/autonomy`, {
                enabled: false, expected_revision: policy.revision, resource_id: policy.resource_id
              }); }, "Recovery policy updated.");
            }}>{data.control.autonomy.enabled ? "Disable automatic restart" : "Authorize one automatic restart"}</button>}
        </div>}
        {canOperate ? <div className="flex flex-wrap items-center gap-4"><button className="rounded-lg bg-red-700 px-4 py-2 font-semibold text-white" disabled={stopping} onClick={() => void emergencyStop()}>Emergency disable</button><button disabled={busy || !data.control.disabled} onClick={() => void mutate(() => changeControl(project, data.control, false), "Project stop cleared. Global configuration still applies.")}>Clear project stop</button><button disabled={busy} onClick={() => void mutate(() => reconcile(project), "Expired running executions reconciled without retrying them.")}>Reconcile timed-out executions</button></div> : <p>Viewer access: read-only.</p>}
      </section>
      {canOperate && <form className="panel space-y-3 p-4" onSubmit={e => {
        e.preventDefault();
        const body = { project_id: project, resource_id: resource, incident_id: incident || null, predictive_alert_id: alert || null, knowledge_article_id: article || null, action };
        const operation = "create:" + JSON.stringify(body);
        if (action === "minishop_restart") return;
        void mutate(() => propose({ ...body, request_key: keyFor(operation) }).then(r => { keys.current.delete(operation); return r; }), "Proposal created for review.");
      }}><h3 className="font-semibold">New remediation proposal</h3><fieldset disabled={disabled} className="grid gap-3 sm:grid-cols-2">
        <label>Resource<select required className={input} value={resource} onChange={e => { setResource(e.target.value); setIncident(""); setAlert(""); }}><option value="">Select resource</option>{data.context.resources.map(r => <option key={r.id} value={r.id}>{r.name}</option>)}</select></label>
        <label>Action<select className={input} value={action} onChange={e => setAction(e.target.value as OperationAction)}>{Object.entries(labels).map(([id, label]) => <option disabled={id === "minishop_restart"} key={id} value={id}>{label}</option>)}</select></label>
        <label>Incident evidence<select className={input} value={incident} onChange={e => setIncident(e.target.value)}><option value="">None</option>{data.context.incidents.filter(i => i.resource_id === resource && i.status !== "resolved").map(i => <option key={i.id} value={i.id}>{i.title}</option>)}</select></label>
        <label>Predictive risk evidence<select className={input} value={alert} onChange={e => setAlert(e.target.value)}><option value="">None</option>{data.context.alerts.filter(a => a.resource_id === resource).map(a => <option key={a.id} value={a.id}>{a.metric}: {a.predicted_value}%</option>)}</select></label>
        <label>Knowledge reference<select className={input} value={article} onChange={e => setArticle(e.target.value)}><option value="">None</option>{data.context.articles.map(a => <option key={a.id} value={a.id}>{a.title}</option>)}</select></label>
        <button className="primary-button px-4" disabled={!resource || (!incident && !alert) || (action === "minishop_restart")}>Create proposal</button>
      </fieldset><p className="text-xs">At least one current evidence reference is required. Only the operator-pinned MiniShop runtime passes policy validation. Knowledge text is not executable.</p></form>}
      <section className="space-y-3"><h3 className="text-lg font-semibold">Remediation proposals</h3>
        {!data.proposals.length && <p>No remediation proposals found.</p>}
        {data.proposals.map(p => <article key={p.id} className="panel space-y-3 p-4" aria-label={"Proposal " + p.id}>
          <h4 className="font-semibold">{labels[p.action]} — {p.state}</h4><p className="break-all text-xs">{p.id} · Runtime {p.runtime_id} · Expires {p.expires_at}</p>
          {p.evidence.incident && <p>Incident: {p.evidence.incident.title} ({p.evidence.incident.status})</p>}
          {p.evidence.predictive_alert && <p>Predictive risk: {p.evidence.predictive_alert.metric} {p.evidence.predictive_alert.current_value}% → {p.evidence.predictive_alert.predicted_value}%</p>}
          {p.knowledge_article_id && <Link className="text-brand underline" to={"/knowledge?article=" + encodeURIComponent(p.knowledge_article_id)}>Knowledge: {p.evidence.knowledge?.title ?? p.knowledge_article_id} (untrusted reference)</Link>}
          {p.policy.autonomous && <p>Autonomous recovery under owner policy #{p.policy.autonomous.revision} / {p.state}</p>}<p>Policy: {p.policy.allowed ? "Validated at proposal creation" : "Blocked"}. Revalidated before approval and execution. Cooldown: {p.policy.cooldown_seconds}s.</p><ul className="list-disc pl-5 text-xs">{p.policy.checks.map(check => <li key={check}>{check}</li>)}</ul>
          {p.action === "minishop_restart" && p.state === "APPROVED" && <p className="text-amber-800">Actual restart is disabled. Dry-run only.</p>}
          {p.decision_reason && <p>Decision: {p.decision_reason}</p>}
          {canOperate && ["PENDING", "APPROVED"].includes(p.state) && <div className="space-y-2">
            <label className="block text-sm"><input type="checkbox" disabled={busy} checked={confirmed === p.id} onChange={e => { setConfirmed(e.target.checked ? p.id : null); setReason(""); }} /> I reviewed proposal {p.id} and its evidence.</label>
            {confirmed === p.id && <><label>Decision reason<input maxLength={500} className={input} value={reason} disabled={busy} onChange={e => setReason(e.target.value)} /></label><div className="flex flex-wrap gap-4">
              {p.state === "PENDING" && <><button disabled={disabled || p.action === "minishop_restart" || !reason.trim()} onClick={() => void mutate(() => decide(p, "approve", reason), "Proposal approved; nothing executed.")}>Approve</button><button disabled={busy || !reason.trim()} onClick={() => void mutate(() => decide(p, "reject", reason), "Proposal rejected.")}>Reject</button></>}
              <button disabled={busy || !reason.trim()} onClick={() => void mutate(() => decide(p, "cancel", reason), "Proposal cancelled.")}>Cancel proposal</button>
              {p.state === "APPROVED" && <><button disabled={disabled} onClick={() => void run(p, true)}>Execute dry-run</button><button disabled={disabled || !data.control.readonly_enabled || (p.action === "minishop_restart")} onClick={() => void run(p, false)}>{p.action === "minishop_restart" ? "Restart MiniShop now" : p.action === "minishop_restart_prepare" ? "Prepare restart (no changes)" : "Run read-only checks"}</button></>}
            </div></>}
          </div>}
        </article>)}
      </section>
      <section className="space-y-3"><h3 className="text-lg font-semibold">Execution history</h3>{!data.executions.length && <p>No execution history yet.</p>}{data.executions.map(e => <article key={e.id} className="panel space-y-2 p-4"><h4 className="font-semibold">{e.mode === "restart" ? "MiniShop restart" : e.mode === "dry_run" ? "Simulated / dry-run" : e.mode === "preparation" ? "Restart preparation only" : "Read-only execution"} — {e.state}</h4><p className="break-all text-xs">Proposal {e.proposal_id} · Started {e.started_at} · Deadline {e.deadline_at}</p><p>Outcome: {e.result.code ?? "In progress"}</p><p>Health verification: {e.health.status ?? "not_verified"}</p>{e.health.after && <p className="text-xs">Observed {e.health.after.observed_at}: {e.health.after.healthy ? "healthy" : "unhealthy"}, {e.health.after.running ? "running" : "not running"}. This is not evidence of recovery by remediation.</p>}{e.mode === "restart" ? <p role="status">{e.health.samples?.length ?? 0} verified HTTP and Prometheus samples. {e.state === "SUCCEEDED" && e.health.recovery_claimed ? "Service recovery verified. Review incident resolution separately." : e.state === "RUNNING" ? "Verification pending. Refresh to check progress." : "Recovery unverified. Check the escalated incident and runtime before retrying."}</p> : <p className="text-xs">No infrastructure changes are performed by these operations.</p>}</article>)}</section>
      <div className="flex gap-4"><button disabled={busy || loading || offset === 0} onClick={() => setOffset(n => n - 20)}>Previous</button><button disabled={busy || loading || (data.proposals.length < 20 && data.executions.length < 20)} onClick={() => setOffset(n => n + 20)}>Next</button></div>
    </>}
  </div>;
}
