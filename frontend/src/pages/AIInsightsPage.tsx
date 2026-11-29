import axios from "axios";
import { BrainCircuit, RefreshCw, ShieldCheck } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import AIInsightResult from "../components/AIInsightResult";
import { getRecentIncidents } from "../services/dashboard";
import { boundedRetrySeconds, generateIncidentInsight, insightRequestError } from "../services/insights";
import type { IncidentRecord } from "../types/api";
import type { IncidentInsight } from "../types/insights";

export default function AIInsightsPage() {
  const [incidents, setIncidents] = useState<IncidentRecord[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [refresh, setRefresh] = useState(0);
  const [loading, setLoading] = useState(true);
  const [listError, setListError] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<IncidentInsight | null>(null);
  const [retryUntil, setRetryUntil] = useState(0);
  const [retrySeconds, setRetrySeconds] = useState(0);
  const request = useRef<AbortController | null>(null);
  const selected = incidents.find((incident) => incident.id === selectedId);

  useEffect(() => {
    let ignore = false;
    setLoading(true);
    setListError("");
    setResult(null);
    setError("");
    void getRecentIncidents().then((records) => {
      if (ignore) return;
      setIncidents(records);
      setSelectedId((current) => records.some((incident) => incident.id === current) ? current : records[0]?.id ?? "");
    }).catch((failure: unknown) => {
      if (ignore) return;
      setIncidents([]);
      setSelectedId("");
      setListError(axios.isAxiosError(failure) && failure.response?.status === 401
        ? "Your session has expired. Please sign in again." : "Incident data could not be loaded. Try refreshing the list.");
    }).finally(() => { if (!ignore) setLoading(false); });
    return () => { ignore = true; };
  }, [refresh]);

  useEffect(() => () => {
    request.current?.abort();
    request.current = null;
  }, []);

  useEffect(() => {
    const update = () => setRetrySeconds(Math.max(0, Math.ceil((retryUntil - Date.now()) / 1000)));
    update();
    if (retryUntil <= Date.now()) return;
    const timer = window.setInterval(() => {
      update();
      if (Date.now() >= retryUntil) window.clearInterval(timer);
    }, 1000);
    return () => window.clearInterval(timer);
  }, [retryUntil]);

  async function generate() {
    // Ref guard also prevents duplicate clicks before React commits disabled state.
    if (!selected || loading || request.current || Date.now() < retryUntil) return;
    const controller = new AbortController();
    request.current = controller;
    setBusy(true);
    setError("");
    setResult(null);
    try {
      const analysis = await generateIncidentInsight(selected.id, controller.signal);
      if (request.current !== controller) return;
      setResult(analysis);
      if (analysis.retry_after_seconds || ["rate_limited", "throttled"].includes(analysis.fallback_reason ?? "")) {
        setRetryUntil(Date.now() + boundedRetrySeconds(analysis.retry_after_seconds) * 1000);
      }
    } catch (failure: unknown) {
      if (request.current !== controller || controller.signal.aborted) return;
      const notice = insightRequestError(failure);
      setError(notice.message);
      if (notice.retrySeconds) setRetryUntil(Date.now() + notice.retrySeconds * 1000);
    } finally {
      if (request.current === controller) {
        request.current = null;
        setBusy(false);
      }
    }
  }

  function selectIncident(id: string) {
    if (request.current) return;
    setSelectedId(id);
    setResult(null);
    setError("");
  }

  return <div className="space-y-6">
    <header className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
      <div>
        <p className="text-xs font-medium uppercase tracking-[0.12em] text-brand">Incident intelligence</p>
        <h2 className="mt-1.5 text-2xl font-semibold tracking-tight text-ink">AI Insights</h2>
        <p className="mt-1 max-w-2xl text-sm text-slate-500">Analyze an incident using its linked measurements. Generation starts only when you request it.</p>
      </div>
      <button type="button" disabled={loading || busy} onClick={() => {
        if (request.current || loading) return;
        setLoading(true);
        setRefresh((value) => value + 1);
      }} className="inline-flex h-10 shrink-0 items-center justify-center gap-2 rounded-lg border border-slate-200 bg-white px-3.5 text-xs font-semibold text-slate-600 shadow-sm hover:bg-slate-50 disabled:opacity-60">
        <RefreshCw size={15} aria-hidden="true" className={loading ? "animate-spin" : ""} /> Refresh incidents
      </button>
    </header>

    <div className="flex items-start gap-3 rounded-lg border border-blue-100 bg-blue-50 p-4 text-sm text-slate-600">
      <ShieldCheck size={20} className="shrink-0 text-brand" aria-hidden="true" />
      <p><strong>Advisory only.</strong> Review recommendations against the evidence before making decisions. This page does not execute commands or change incident state.</p>
    </div>

    {listError && <p role="alert" className="rounded-lg border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700">{listError}</p>}
    {loading ? <p role="status" className="panel p-10 text-center text-sm text-slate-500">Loading incidents...</p>
      : !listError && incidents.length === 0 ? <section className="panel p-10 text-center">
        <BrainCircuit size={28} aria-hidden="true" className="mx-auto text-slate-400" />
        <h3 className="mt-4 text-sm font-semibold text-ink">No incidents available</h3>
        <p className="mt-2 text-sm text-slate-500">Incidents you are authorized to view will appear here when they become available.</p>
      </section> : !listError && <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,0.8fr)_minmax(0,1.6fr)]">
        <section className="panel min-w-0 p-5">
          <h3 className="text-sm font-semibold text-ink">Choose an incident</h3>
          <label htmlFor="insight-incident" className="form-label mt-4">Incident</label>
          <select id="insight-incident" value={selectedId} disabled={busy} onChange={(event) => selectIncident(event.target.value)}
            className="mt-2 w-full min-w-0 rounded-lg border border-slate-200 bg-white p-2.5 text-sm text-slate-700 focus:border-brand disabled:opacity-60">
            {incidents.map((incident) => <option key={incident.id} value={incident.id}>{incident.title} · {incident.severity} · {incident.status}</option>)}
          </select>
          {selected && <>
            <h4 className="mt-5 break-words text-base font-semibold text-ink">{selected.title}</h4>
            <div className="mt-3 flex flex-wrap gap-2 text-xs font-semibold capitalize">
              <span className={`rounded-full px-2.5 py-1 ${selected.severity === "critical" || selected.severity === "high"
                ? "bg-rose-50 text-rose-700" : "bg-amber-50 text-amber-700"}`}>Severity: {selected.severity}</span>
              <span className="rounded-full bg-slate-100 px-2.5 py-1 text-slate-600">{selected.status}</span>
            </div>
            <p className="mt-3 break-words text-xs text-slate-500">Detected {new Date(selected.detected_at).toLocaleString()}</p>
            {selected.description && <p className="mt-3 whitespace-pre-wrap break-words text-sm leading-6 text-slate-500">{selected.description}</p>}
          </>}
          <button type="button" onClick={() => void generate()} disabled={!selected || busy || retrySeconds > 0}
            className="primary-button mt-5 w-full gap-2 px-3">
            <BrainCircuit size={16} aria-hidden="true" />{busy ? "Generating analysis..." : "Generate AI Analysis"}
          </button>
          {retrySeconds > 0 && <p role="status" className="mt-3 text-xs text-amber-800">Try again in {retrySeconds} seconds. Generation will not restart automatically.</p>}
          <p className="mt-3 text-xs leading-5 text-slate-400">Analysis uses the configured provider. Results are temporary and are cleared when you change incidents or leave this page.</p>
          <Link to="/incidents" className="mt-4 inline-block text-xs font-semibold text-brand underline underline-offset-2">Open incident management</Link>
        </section>
        <section className="panel min-w-0 p-5 sm:p-6" aria-label="Incident analysis" aria-busy={busy}>
          {error && <p role="alert" className="mb-4 rounded-lg border border-rose-200 bg-rose-50 p-3 text-sm text-rose-700">{error}</p>}
          {busy ? <p role="status" className="py-12 text-center text-sm text-slate-500">Preparing analysis for {selected?.title}. This may take up to 35 seconds.</p>
            : result ? <AIInsightResult result={result} />
              : <div className="py-12 text-center">
                <BrainCircuit size={30} aria-hidden="true" className="mx-auto text-slate-300" />
                <h3 className="mt-4 text-sm font-semibold text-ink">Ready when you are</h3>
                <p className="mt-2 text-sm text-slate-500">Select an incident, then choose Generate AI Analysis to review its evidence.</p>
              </div>}
        </section>
      </div>}
  </div>;
}
