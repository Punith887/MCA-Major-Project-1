import { useCapabilities } from "../services/capabilities";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, getApiErrorMessage } from "../services/api";
import { useAuth } from "../context/AuthContext";
import type { User } from "../types/api";
import type { MonitoringResource, ProjectRecord } from "../services/monitoring";
import { changeControl, type Control } from "../services/remediation";
import DemonstrationMode from "../components/DemonstrationMode";

const btn = "rounded border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-blue-800 hover:bg-blue-50 disabled:opacity-50";
const field = "rounded border border-slate-300 p-2 text-sm";
const panel = "panel space-y-3 p-5 text-sm break-words";
const stamp = (value: string) => new Date(value).toLocaleString();

function useData<T>(path: string, revision: number) {
  const [loaded, setLoaded] = useState<{path:string; revision:number; value:T}>();
  const [error, setError] = useState("");
  useEffect(() => {
    const ctl = new AbortController();
    setError(""); setLoaded(undefined);
    if (path) api.get<T>(path, {signal: ctl.signal}).then(r => {
      if (!ctl.signal.aborted) setLoaded({path, revision, value:r.data});
    }).catch(e => {
      if (!ctl.signal.aborted) setError(getApiErrorMessage(e, "Unable to load data."));
    });
    return () => ctl.abort();
  }, [path, revision]);
  return {data: loaded?.path === path && loaded.revision === revision ? loaded.value : undefined, error};
}

function useActions() {
  const [revision, refresh] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function run(action: () => Promise<unknown>) {
    setBusy(true); setError("");
    try { await action(); refresh(n => n+1); }
    catch (e) { setError(String(getApiErrorMessage(e, "Outcome unknown. Refresh before taking further action."))); }
    finally { setBusy(false); }
  }
  return {revision, busy, run, toolbar: <div className="flex items-center gap-3">
    <button className={btn} disabled={busy} onClick={() => {setError(""); refresh(n => n+1);}}>Refresh</button>
    {error && <p role="alert" className="text-red-700">{error}</p>}</div>};
}

type Entry = {actor_source?:string; project_id?: string|null; id: number; at: string; actor: string|null; actor_id: string|null; action: string; resource: string; kind: string; outcome: string|null};
type Evidence = {id: string; proposal: string; mode: string; state: string; start: string; finish: string|null; samples: number; cycles: number[]; resource: string; actor: string};

function exportEvents(rows: Entry[]) {
  const columns: (keyof Entry)[] = ["id","at","project_id","actor","actor_id","actor_source","action","kind","resource","outcome"];
  function quote(value: unknown) {
    const text = String(value ?? "");
    const safe = /^[\s\u0000-\u001f]*[=+\-@]/.test(text) ? "'"+text : text;
    return '"'+safe.replaceAll('"','""')+'"';
  }
  const csv = [columns.join(","), ...rows.map(row => columns.map(k => quote(row[k])).join(","))].join("\r\n");
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([csv], {type:"text/csv;charset=utf-8"}));
  link.download = "audit-"+rows[0].id+".csv";
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

function Audit() {
  const { available, error: discoveryError } = useCapabilities();
  const {revision, toolbar, busy, run} = useActions();
  const [query, setQuery] = useState("");
  const [cursor, setCursor] = useState<number[]>([]);
  const events = useData<Entry[]>("/management/audit?"+query+(cursor.length ? "&before="+cursor.at(-1) : ""), revision);
  async function exportAll() {
    const rows: Entry[] = [];
    let before = "";
    while (true) {
      const {data} = await api.get<Entry[]>("/management/audit?"+query+before);
      if (!Array.isArray(data)) throw new Error("Invalid audit response");
      rows.push(...data);
      if (data.length < 50) break;
      const next = "&before="+data[49].id;
      if (next === before) throw new Error("Audit pagination did not advance");
      before = next;
    }
    if (!rows.length) throw new Error("No events available");
    exportEvents(rows);
  }
  const evidence = useData<Evidence[]>("/management/evidence", revision);
  return <div className="space-y-4">{toolbar}
    <section className={panel}><h2 className="font-semibold">Event history</h2>
      <form className="flex flex-wrap gap-2" onSubmit={e => {
        e.preventDefault(); const params = new URLSearchParams();
        new FormData(e.currentTarget).forEach((v,k) => v && params.set(k,String(v)));
        setQuery(params.toString()); setCursor([]);
      }}>
        <input className={field} aria-label="Search" name="q" maxLength={120} placeholder="Event, resource or ID"/>
        <input className={field} aria-label="Actor" name="actor" placeholder="Actor name"/>
        <input className={field} aria-label="Action" name="action" placeholder="Exact action"/>
        {available?.auditProject ? <input className={field} name="project" aria-label="Project UUID" placeholder="Project UUID"/>
          : <span className="self-center text-xs text-slate-500">{discoveryError || (available ? "Project filtering is unavailable on this server." : "Checking filters?")}</span>}
        <button className={btn}>Search</button>
      </form>
      {events.error || (events.data?.length === 0 && "No matching events.")}
      {!events.error && !events.data && <p role="status">Loading events...</p>}
      {events.data && events.data.length > 0 && <button className={btn} onClick={() => exportEvents(events.data!)}>Export page as CSV</button>}
      {!!events.data?.length && <button disabled={busy} className={btn} onClick={() => void run(exportAll)}>
        {busy ? "Exporting..." : "Export all filtered events"}
      </button>}
      {events.data?.map(r => <article className="border-t py-2" key={r.id}>
        <strong>#{r.id} · {r.action}</strong> · {r.outcome ?? "Outcome unrecorded"}
        <p>{stamp(r.at)} · {r.actor ?? "Unknown actor"} {(r.actor_source === "account" || r.actor_source === undefined) && r.actor_id} {r.actor_source === "unknown" && r.actor_id && "(associated account "+r.actor_id+")"}</p>
        <p className="text-slate-500">Project {r.project_id === undefined ? "unavailable" : r.project_id ?? "unlinked"} / {r.kind} {r.resource}</p>
      </article>)}
      {cursor.length > 0 && <button className={btn} onClick={() => setCursor(cursor.slice(0,-1))}>Newer</button>}
      {events.data?.length === 50 && <button className={btn} onClick={() => setCursor([...cursor,events.data![49].id])}>Older</button>}
    </section>
    <section className={panel}><h2 className="font-semibold">Latest recovery evidence</h2>
      {evidence.error || (evidence.data?.length === 0 && "No executions recorded.")}
      {evidence.data?.map(e => <details key={e.id}><summary>{stamp(e.start)} · {e.mode} · {e.state}</summary>
        <p>Execution {e.id} · Proposal {e.proposal}</p><p>Resource {e.resource} · Actor {e.actor}</p>
        <p>Finished {e.finish ? stamp(e.finish) : "—"} · Health samples {e.samples} · Cycles {e.cycles.join(", ") || "—"}</p>
      </details>)}
    </section>
  </div>;
}

type Release = {diagnostic?:string|null; id:string; project_id:string; environment:string; version:string; status:string; created_at:string; deployed_at:string|null};
type Candidate = {key:string; name:string; repository:string; commit:string; registered:boolean; image:string; validation:string};
function Releases() {
  const { available, error: discoveryError } = useCapabilities();
  const {user} = useAuth();
  const {revision, busy, run, toolbar} = useActions();
  const releases = useData<Release[]>("/deployments", revision);
  const integration = useData<{project:string|null; rollback:boolean; deploy:boolean; catalog?:Candidate[]}>("/management/integration",revision);
  const current = releases.data?.find(r => r.project_id === integration.data?.project && r.environment === "staging");
  return <section className={panel}>{toolbar}<h2 className="font-semibold">Staging applications</h2>
    {discoveryError && <p role="alert">{discoveryError}</p>}
    {available && !available.catalog && <p>Catalog registration and deployment are unavailable on this server.</p>}
    {integration.data?.catalog?.length === 0 && <p>No approved GitHub builds for this staging project.</p>}
    {!!integration.data?.catalog?.length && <p>Only operator-approved GitHub builds are available.
      Registration does not deploy an image. Each staging change requires owner approval.</p>}
    {integration.data?.catalog?.map(c => <article key={c.key} className="space-y-2 border-t py-3">
      <h3>{c.name} · {c.registered ? "Registered" : "Awaiting registration"}</h3>
      <p>Source <a className="underline" href={c.repository+"/commit/"+c.commit} target="_blank" rel="noreferrer">{c.repository}</a> · {c.commit}</p><p>{c.image}</p>
      {current?.version === c.key && <p>Latest release status {current.status}</p>}
      {c.registered && !integration.data?.deploy && <p>Deployment disabled by staging policy.</p>}
      <details><summary>Validation evidence</summary>SHA-256 {c.validation}</details>
      {available?.catalog && user && user.role !== "viewer" && <button className={btn} disabled={busy || !!releases.error ||
        !releases.data || (c.registered && (!integration.data?.deploy || ["queued","running","rolling_back"].includes(current?.status ?? "")))}
        onClick={() => {
          const action = c.registered ? "deploy" : "register";
          if (confirm("Approve "+action+" for "+c.name+" at "+c.commit+" in staging?"))
            void run(() => api.post("/management/catalog/"+c.key+"/"+action,null,{params:{expected:current?.id}}));
        }}>{c.registered ? "Approve deployment" : "Register application"}</button>}
    </article>)}
    <h2 className="font-semibold">Release history</h2>
    <p>{integration.error || (integration.data && (integration.data.project ? "Staging CI project "+integration.data.project : "No staging CI project configured for this account."))}</p>
    {releases.error || (releases.data?.length === 0 && "No releases recorded.")}
    {releases.data?.map(r => <article key={r.id} className="space-y-2 border-t py-3">
      <h3 className="font-semibold">{r.version} · {r.environment} · {r.status}</h3>
      {r.project_id === integration.data?.project && r.environment === "staging" &&
        integration.data.catalog?.filter(c => c.key === r.version).map(c => <p key={c.key}>{c.name} · {c.commit}</p>)}
      {r.diagnostic && <p className="text-red-700">{r.diagnostic}</p>}<p>Project {r.project_id} · Release {r.id}</p>
      <p>Recorded {stamp(r.created_at)} {r.deployed_at && " · Deployed "+stamp(r.deployed_at)}</p>
      {user?.role !== "viewer" && current && r.project_id === current.project_id && r.environment === "staging" &&
        (r.id === current.id ? ["verified","unverified"].includes(r.status) &&
          <button className={btn} disabled={busy} onClick={() => run(() => api.post("/management/releases/"+r.id+"/verify"))}>Verify health</button> :
          integration.data?.rollback && r.status === "verified" &&
          (!integration.data.catalog?.length || integration.data.catalog.some(c => c.key === r.version && c.registered)) && !["queued","running","rolling_back"].includes(current.status) &&
          <button className={btn} disabled={busy} onClick={() => {
            if (confirm("Request staging rollback to "+r.version+" through CI?"))
              void run(() => api.post("/management/releases/"+r.id+"/rollback",null,{params:{expected:current.id}}));
          }}>Request rollback</button>)}
    </article>)}
  </section>;
}

type AppTarget = {id?:string; project:string; service:string; runtime:string; path?:string; status?:string; checked?:string};
type Preferences = {revision:number; provider:string; values:{
  prediction_seconds:number; interval_seconds:number; latency_ms:number; local_only:boolean; lock_stop:boolean
}};

function Settings() {
  const { available, error: discoveryError } = useCapabilities();
  const {user} = useAuth();
  const {revision, busy, run, toolbar} = useActions();
  const manage = user?.role === "admin" || user?.role === "devops_engineer";
  const [selected, choose] = useState("");
  const projects = useData<ProjectRecord[]>("/projects",revision);
  const project = selected || projects.data?.[0]?.id || "";
  const resources = useData<MonitoringResource[]>("/monitoring/resources",revision);
  const apps = useData<AppTarget[]>("/management/applications",revision);
  const users = useData<User[]>(user?.role === "admin" ? "/admin/users" : "",revision);
  const control = useData<Control>(project ? "/remediation/projects/"+project+"/control" : "", revision);
  const prefs = useData<Preferences>(available?.preferences && project ? "/management/preferences/"+project : "",revision);
  const record = projects.data?.find(p => p.id === project);
  const targets = apps.data?.filter(t => t.project === project);
  return <div className="space-y-4">{toolbar}
    <section className={panel}><h2 className="font-semibold">{user?.full_name} · {user?.role}</h2>
      {discoveryError && <p role="alert">{discoveryError}</p>}
      {available && !available.profile && <p>Display name editing is unavailable on this server.</p>}
      {available?.profile && user && <form className="flex flex-wrap gap-2" onSubmit={e => {
        e.preventDefault();
        const full_name = new FormData(e.currentTarget).get("full_name");
        void run(async () => {
          await api.put("/management/profile",{full_name,expected:user.full_name});
          window.location.reload();
        });
      }}>
        <label>Display name <input className={field} name="full_name" required maxLength={120} defaultValue={user.full_name}/></label>
        <button className={btn} disabled={busy}>Save profile</button>
      </form>}
      {!projects.data && !projects.error && <p role="status">Loading projects...</p>}
      {projects.error || (projects.data?.length === 0 ? <Link className="underline" to="/monitoring">Create a project in Monitoring</Link> :
        <select className={field} aria-label="Project" disabled={busy} value={project} onChange={e => choose(e.target.value)}>
          {projects.data?.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}</select>)}
      {manage && record && available && !available.project && <p>Project editing is unavailable on this server.</p>}
      {available?.project && manage && record && <form key={record.id} className="flex flex-wrap gap-2" onSubmit={e => {
        e.preventDefault();
        const values = new FormData(e.currentTarget);
        void run(() => api.put("/management/projects/"+record.id,{
          name:values.get("name"), description:values.get("description") || null,
          expected_name:record.name, expected_description:record.description
        }));
      }}>
        <label>Project name <input className={field} name="name" required maxLength={160} defaultValue={record.name}/></label>
        <label>Description <textarea className={field} name="description" maxLength={4000} defaultValue={record.description ?? ""}/></label>
        <button className={btn} disabled={busy}>Save project</button>
      </form>}
      {control.error || (control.data && <div className="space-y-2">
        <p>Emergency STOP {control.data.effective_disabled ? "active" : "inactive"} · Restart {control.data.actual_restart_enabled ? "enabled" : "off"}</p>
        {manage && !control.data.disabled && <button className={btn} disabled={busy} onClick={() => run(() => changeControl(project,control.data!,true))}>Emergency disable</button>}
        <Link className="ml-3 underline" to="/operations">Review recovery controls</Link>
      </div>)}
    </section>
    {project && available && !available.preferences && <p className={panel}>Project preferences are unavailable on this server.</p>}
    {project && available?.preferences && <section className={panel}>
      <h2 className="font-semibold">Project policies</h2>
      {prefs.error || (!prefs.data ? <p role="status">Loading policies...</p> :
        <form key={project+prefs.data.revision} className="space-y-3" onSubmit={e => {
          e.preventDefault();
          if (!available.savePreferences || !manage) return;
          const fields = new FormData(e.currentTarget);
          void run(() => api.put("/management/preferences/"+project,{
            prediction_seconds:Number(fields.get("prediction")), interval_seconds:Number(fields.get("interval")), latency_ms:Number(fields.get("latency")),
            local_only:fields.has("local"), lock_stop:fields.has("lock")
          },{params:{expected:prefs.data!.revision}}));
        }}>
          <fieldset disabled={busy || !manage || !available.savePreferences} className="grid gap-3">
            <legend>Scheduled Docker application health checks</legend>
            <label>Minimum interval in seconds <input className={field} name="interval" required type="number" min={15} max={900} defaultValue={prefs.data.values.interval_seconds}/></label>
            <label>Minimum forecast interval in seconds (server minimum also applies) <input className={field} name="prediction" required type="number" min={300} max={3600} defaultValue={prefs.data.values.prediction_seconds}/></label>
            <label>Latency warning in milliseconds <input className={field} name="latency" required type="number" min={50} max={3000} defaultValue={prefs.data.values.latency_ms}/></label>
            <label><input type="checkbox" name="local" defaultChecked={prefs.data.values.local_only}/> Use deterministic incident insights only (server provider {prefs.data.provider})</label>
            <label><input type="checkbox" name="lock" defaultChecked={prefs.data.values.lock_stop}/> Lock project STOP after activating it. Unlocking leaves STOP active.</label>
            {manage && available.savePreferences && <button className={btn}>Save policies</button>}
          </fieldset>
        </form>)}
    </section>}
    {project && (resources.error || <DemonstrationMode key={project} resources={(resources.data ?? []).filter(r => r.project_id === project)} canManage={manage}/>)}
    <section className={panel}><h2 className="font-semibold">Docker applications · monitoring only</h2>
      {apps.error || (targets?.length === 0 && "No operator-approved health endpoints for this project.")}
      {targets?.map(t => <div key={t.service+t.runtime} className="space-y-2 border-t py-2">
        <strong>{t.service} {t.path} · {t.status ?? "Not registered"}</strong>
        <p>Runtime {t.runtime}</p>{t.checked && <p>Last check {stamp(t.checked)}</p>}
        {manage && t.path && <button className={btn} disabled={busy} onClick={() => run(() => api.post(
          "/management/applications/"+project+"/"+t.service+"/"+t.runtime))}>{t.id ? "Check health" : "Verify and register"}</button>}
      </div>)}
    </section>
    {user?.role === "admin" && <section className={panel}><h2 className="font-semibold">Access management</h2>
      {users.error || users.data?.map(u => <div key={u.id} className="flex flex-wrap items-center justify-between gap-2">
        <span>{u.email} · {u.role}</span>
        {u.role !== "admin" && <button className={btn} disabled={busy} onClick={() => {
          const role = u.role === "viewer" ? "devops_engineer" : "viewer";
          if (confirm("Change "+u.email+" to "+role+"?")) void run(() => api.put("/management/users/"+u.id,{role,expected:u.role}));
        }}>{u.role === "viewer" ? "Grant DevOps" : "Restrict to viewer"}</button>}
      </div>)}
    </section>}
  </div>;
}

export function FeaturePage({title}: {title:"Deployments"|"Audit Logs"|"Settings"}) {
  const descriptions = {
    Deployments: "Review release history and staging activity.",
    "Audit Logs": "Trace recorded actions and recovery evidence.",
    Settings: "Manage your profile, project policies and monitored applications.",
  };
  return <div className="space-y-5">
    <header><h2 className="text-2xl font-semibold">{title}</h2>
      <p className="mt-1 text-sm text-slate-500">{descriptions[title]}</p>
    </header>
    {title === "Deployments" ? <Releases/> : title === "Audit Logs" ? <Audit/> : <Settings/>}
  </div>;
}
