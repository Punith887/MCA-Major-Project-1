import { Skeleton } from "../components/common/Workspace";
import axios from "axios";
import { useAuth, useSignOutAndNavigate } from "../context/AuthContext";
import { RefreshCw, Search } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { getApiErrorMessage } from "../services/api";
import { searchLogs } from "../services/logs";
import { listProjects, type ProjectRecord } from "../services/monitoring";
import type { LogEvent, LogSeverity } from "../types/api";

const severities: Array<LogSeverity | "ALL"> = ["ALL", "DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL", "UNKNOWN"];

function severityClass(severity: LogSeverity) {
  if (severity === "INFO") return "bg-emerald-50 text-emerald-700 ring-emerald-200";
  if (severity === "WARNING") return "bg-amber-50 text-amber-700 ring-amber-200";
  if (severity === "ERROR" || severity === "CRITICAL") return "bg-rose-50 text-rose-700 ring-rose-200";
  return "bg-slate-100 text-slate-600 ring-slate-200";
}

function formatDate(value: string) {
  return new Date(value).toLocaleString();
}

export default function LogsPage() {
  const { user } = useAuth();
  const signOutAndNavigate = useSignOutAndNavigate();

  if (user?.role !== "admin") {
    return (
      <section className="panel flex min-h-[360px] flex-col items-center justify-center gap-4 p-8 text-center">
        <h2 className="text-xl font-semibold text-ink">
          Administrator Access Required
        </h2>
        <p className="max-w-md text-sm leading-6 text-slate-500">
          Application logs contain sensitive operational information.
          Sign in as an administrator to access log monitoring.
        </p>
        <button
          type="button"
          className="rounded-lg bg-brand px-5 py-3 text-sm font-semibold text-white"
          onClick={signOutAndNavigate}
        >
          Sign in as Administrator
        </button>
        <p className="text-xs text-slate-400">
          Viewer log access is planned for Phase 2.
        </p>
      </section>
    );
  }

  return <AdminLogsPage />;
}

function AdminLogsPage() {
  const [minutes, setMinutes] = useState(60);
  const [warning, setWarning] = useState("");
  const [projects, setProjects] = useState<ProjectRecord[]>([]);
  const [projectId, setProjectId] = useState("");
  const [source, setSource] = useState<"backend" | "minishop">("backend");
  const [severity, setSeverity] = useState<LogSeverity | "ALL">("ALL");
  const [category, setCategory] = useState("ALL");
  const [search, setSearch] = useState("");
  const [events, setEvents] = useState<LogEvent[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState("");
  const [unavailable, setUnavailable] = useState(false);

  const refresh = useCallback(async (selectedProjectId = projectId) => {
    if (!selectedProjectId) {
      setEvents([]);
      setUnavailable(true);
      setLoading(false);
      return;
    }
    setRefreshing(true);
    setEvents([]);
    setWarning("");
    setError("");
    setUnavailable(false);
    const end = new Date();
    const start = new Date(end.getTime() - minutes * 60 * 1000);
    try {
      const result = await searchLogs({
        projectId: selectedProjectId,
        source,
        start: start.toISOString(),
        end: end.toISOString(),
        severity: severity === "ALL" ? undefined : severity,
        search: search.trim() || undefined,
      });
      setEvents(result.events);
      setWarning([
        result.truncated || result.has_more ? "Results are incomplete: the record or scan limit was reached. Narrow the time range." : "",
        result.invalid_entries ? `${result.invalid_entries} malformed or partial records were skipped.` : "",
      ].filter(Boolean).join(" "));
    } catch (requestError: unknown) {
      setEvents([]);
      if (axios.isAxiosError(requestError) && [404, 503].includes(requestError.response?.status ?? 0)) {
        setUnavailable(true);
      } else {
        setError(getApiErrorMessage(requestError, "Logs could not be retrieved."));
      }
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [projectId, search, severity, source, minutes]);

  useEffect(() => {
    listProjects()
      .then((nextProjects) => {
        setProjects(nextProjects);
        const nextId = nextProjects[0]?.id ?? "";
        setProjectId(nextId);
        void refresh(nextId);
      })
      .catch((requestError: unknown) => {
        setError(getApiErrorMessage(requestError, "Projects could not be loaded."));
        setLoading(false);
      });
    // Load once; subsequent retrieval is manual.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const visibleEvents = useMemo(
    () => events.filter((event) =>
      (category === "ALL" || event.category === category) &&
      (severity === "ALL" || event.severity === severity),
    ),
    [category, events, severity],
  );
  const counts = useMemo(() => ({
    total: visibleEvents.length,
    info: visibleEvents.filter((event) => event.severity === "INFO").length,
    warning: visibleEvents.filter((event) => event.severity === "WARNING").length,
    error: visibleEvents.filter((event) => event.severity === "ERROR" || event.severity === "CRITICAL").length,
  }), [visibleEvents]);

  return (
    <div className="space-y-6">
      <section>
        <p className="text-xs font-medium uppercase tracking-[0.12em] text-brand">Bounded application telemetry</p>
        <h2 className="mt-1.5 text-2xl font-semibold tracking-tight text-ink">Application logs</h2>
        <p className="mt-1 max-w-3xl text-sm leading-6 text-slate-500">Up to 100 recent records. Select filters, then Refresh to retrieve matching logs. Shared logs are restricted to authorized administrators.</p>
      </section>

      <fieldset disabled={refreshing} onChange={() => { setEvents([]); setWarning(""); }} className="panel grid gap-4 p-5 md:grid-cols-5">
        <label className="form-label">Time range<select className="input-wrap w-full bg-white text-sm" value={minutes} onChange={(event) => { setMinutes(Number(event.target.value)); setEvents([]); }}>{[5, 15, 30, 60].map(value => <option key={value} value={value}>Last {value} minutes</option>)}</select></label>
        <button type="button" className="rounded-lg border px-4 py-2 text-sm" onClick={() => { setSeverity("ALL"); setCategory("ALL"); setSearch(""); setMinutes(60); setEvents([]); setWarning(""); setError(""); setUnavailable(false); }}>Clear filters</button>
        <label className="form-label">Project<select className="input-wrap w-full bg-white text-sm" value={projectId} onChange={(event) => setProjectId(event.target.value)}>{projects.map((project) => <option key={project.id} value={project.id}>{project.name}</option>)}</select></label>
        <label className="form-label">Service<select className="input-wrap w-full bg-white text-sm" value={source} onChange={(event) => setSource(event.target.value as "backend" | "minishop")}><option value="backend">Backend API</option><option value="minishop">MiniShop</option></select></label>
        <label className="form-label">Category<select className="input-wrap w-full bg-white text-sm" value={category} onChange={(event) => setCategory(event.target.value)}><option value="ALL">All categories</option><option value="backend">Backend API</option><option value="minishop">MiniShop</option><option value="authentication">Authentication</option><option value="ml_engine">ML Engine</option><option value="incident_management">Incident Management</option></select></label>
        <label className="form-label">Severity<select className="input-wrap w-full bg-white text-sm" value={severity} onChange={(event) => setSeverity(event.target.value as LogSeverity | "ALL")}>{severities.map((item) => <option key={item} value={item}>{item}</option>)}</select></label>
        <label className="form-label">Search message<div className="input-wrap"><Search size={15} /><input className="min-w-0 flex-1 bg-transparent text-sm text-ink outline-none" value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search" /></div></label>
        <button className="inline-flex h-11 items-center justify-center gap-2 rounded-lg bg-brand px-4 text-sm font-semibold text-white disabled:opacity-50 md:col-start-5" onClick={() => void refresh()} disabled={refreshing || !projectId}><RefreshCw size={15} />Refresh</button>
      </fieldset>

      {error && <div role="alert" className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">{error}</div>}
      {warning && <p role="status" className="rounded-lg bg-amber-50 p-4 text-sm text-amber-800">{warning}</p>}
      {visibleEvents.length > 0 && <section className="panel p-4"><h3 className="mb-3 font-semibold">Event details</h3>{visibleEvents.map(event => <details key={event.event_id} className="border-t py-3 text-sm"><summary className="cursor-pointer">{formatDate(event.timestamp)} · {event.service} · {event.message}</summary><dl className="mt-2 grid gap-2 break-all text-slate-600 sm:grid-cols-2">{Object.entries({"HTTP method": event.method, "HTTP status": event.status_code, "Request ID": event.request_id, "Error category": event.error_category, "Incident ID": event.incident_id, "Severity": event.severity}).map(([label, value]) => <div key={label}><dt className="font-medium">{label}</dt><dd>{value ?? "Not recorded"}</dd></div>)}</dl></details>)}</section>}
      {loading ? <Skeleton label="Loading logs..."/> : unavailable ? <div className="panel flex min-h-[260px] flex-col items-center justify-center px-6 text-center"><h3 className="text-lg font-semibold text-ink">Log source unavailable</h3><p className="mt-2 max-w-md text-sm leading-6 text-slate-500">This source is not securely configured for the selected project, or log storage is disabled. No records were fabricated.</p></div> : <>
        <section className="grid gap-4 sm:grid-cols-4"><Summary label="Total retrieved logs" value={counts.total} /><Summary label="Information" value={counts.info} tone="text-emerald-600" /><Summary label="Warnings" value={counts.warning} tone="text-amber-600" /><Summary label="Errors" value={counts.error} tone="text-rose-600" /></section>
        <section className="panel overflow-hidden"><div className="overflow-x-auto"><table className="w-full min-w-[760px] text-left text-sm"><thead className="border-b border-slate-100 bg-slate-50 text-xs uppercase tracking-wide text-slate-400"><tr><th className="px-5 py-3">Timestamp</th><th className="px-5 py-3">Service</th><th className="px-5 py-3">Severity</th><th className="px-5 py-3">Message</th><th className="px-5 py-3">HTTP</th><th className="px-5 py-3">Related incident</th></tr></thead><tbody className="divide-y divide-slate-100">{visibleEvents.map((event) => <tr key={event.event_id} className="align-top"><td className="whitespace-nowrap px-5 py-4 text-xs text-slate-500">{formatDate(event.timestamp)}</td><td className="px-5 py-4 font-medium capitalize text-slate-700">{event.service}</td><td className="px-5 py-4"><span className={`inline-flex rounded-full px-2.5 py-1 text-[11px] font-semibold ring-1 ring-inset ${severityClass(event.severity)}`}>{event.severity}</span></td><td className="max-w-[420px] px-5 py-4 text-slate-700"><details>
            <summary className="max-w-[360px] truncate" title={event.message}>{event.message}</summary>
            <div className="mt-2 space-y-1 whitespace-pre-wrap break-all rounded-lg bg-slate-50 p-3">
              <p>{event.message}</p>
              <p>Event ID &middot; {event.event_id}</p>
              <p>Request &middot; {event.request_id ?? "Unavailable"}</p>
              <p>Category &middot; {event.category}</p>
              <p>Method &middot; {event.method ?? "Unavailable"}</p>
              {event.error_category && <p>Error &middot; {event.error_category}</p>}
            </div>
          </details></td><td className="px-5 py-4 text-slate-500">{event.status_code ?? "—"}</td><td className="px-5 py-4 text-xs text-slate-500">{event.incident_id ?? "—"}</td></tr>)}</tbody></table></div>{visibleEvents.length === 0 && <p className="px-5 py-10 text-center text-sm text-slate-500">No logs match the selected filters.</p>}</section>
      </>}
    </div>
  );
}

function Summary({ label, value, tone = "text-ink" }: { label: string; value: number; tone?: string }) {
  return <div className="panel p-4"><p className="text-xs font-medium text-slate-500">{label}</p><p className={`mt-2 text-2xl font-semibold ${tone}`}>{value}</p></div>;
}
