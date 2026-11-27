import { useEffect, useState } from "react";
import { api, getApiErrorMessage } from "../services/api";
import type { MonitoringResource } from "../services/monitoring";

interface MonitorStatus {
  enabled: boolean;
  interval_seconds: number;
  state: "active" | "paused" | "degraded" | "unavailable";
  worker_health: string;
  prometheus: string;
  detected_incidents: number;
  last_success_time: number | null;
  last_attempt: { finished_at: number; error: string | null; result: { state: string; incident_id: string | null } | null } | null;
}

export default function AutomaticDetection({ resources, canManage = false }: { resources: MonitoringResource[]; canManage?: boolean }) {
  const eligible = resources.filter(r => r.resource_type === "docker_container" && r.resource_name.startsWith("minishop:"));
  const [selected, setSelected] = useState("");
  const resourceId = eligible.some(r => r.id === selected) ? selected : (eligible[0]?.id ?? "");
  const [status, setStatus] = useState<MonitorStatus | null>(null);
  const [interval, setIntervalValue] = useState(15);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  useEffect(() => {
    let disposed = false;
    let timer: ReturnType<typeof setTimeout>;
    setStatus(null); setError("");
    if (!resourceId) return;
    async function refresh() {
      try {
        const response = await api.get<MonitorStatus>(`/monitoring/resources/${resourceId}/automatic-detection`);
        if (!disposed) { setStatus(response.data); setError(""); }
      } catch (cause) {
        if (!disposed) { setStatus(null); setError(getApiErrorMessage(cause, "Monitoring status unavailable.")); }
      } finally {
        if (!disposed) timer = setTimeout(() => void refresh(), 15000);
      }
    }
    void refresh();
    return () => { disposed = true; clearTimeout(timer); };
  }, [resourceId]);
  useEffect(() => { if (status) setIntervalValue(status.interval_seconds); }, [status?.interval_seconds]);

  async function save(enabled: boolean) {
    if (!canManage) return;
    setSaving(true); setError("");
    try {
      const response = await api.post<MonitorStatus>(`/monitoring/resources/${resourceId}/automatic-detection`, {
        enabled, interval_seconds: enabled ? interval : (status?.interval_seconds ?? 15),
      });
      setStatus(response.data);
    } catch (cause) { setError(getApiErrorMessage(cause, "Could not update monitoring.")); }
    finally { setSaving(false); }
  }
  return <section className="panel space-y-3 p-5" aria-label="Automatic HTTP detection">
    <h3 className="text-sm font-semibold">Automatic MiniShop HTTP detection</h3>
    <p className="text-xs text-slate-500">The backend monitors enabled resources even when this page is closed. This control does not enable recovery.</p>
    {!resourceId ? <p>No registered MiniShop resource in this project.</p> : <>
      <label className="block text-sm">Monitored resource
        <select className="block w-full border p-2" disabled={saving} value={resourceId} onChange={e => setSelected(e.target.value)}>
          {eligible.map(r => <option key={r.id} value={r.id}>{r.resource_name}</option>)}
        </select>
      </label>
      <p role="status">Monitoring {status?.state ?? "unavailable"}</p>
      {status && <>
        <p>Worker: {status.worker_health} · Prometheus: {status.prometheus}</p>
        <p>Last successful detection: {status.last_success_time ? new Date(status.last_success_time * 1000).toLocaleString() : "Unavailable"}</p>
        <p>Last result: {status.last_attempt?.result?.state ?? status.last_attempt?.error ?? "No attempt recorded"}</p>
        <p>HTTP incidents detected for this resource: {status.detected_incidents}</p>
        <label>Interval (seconds) <input aria-label="Detection interval" type="number" min={15} max={300} value={interval} onChange={e => setIntervalValue(Number(e.target.value))} /></label>
        <div className="flex gap-3">
          <button className="rounded bg-blue-600 px-3 py-2 text-white" disabled={!canManage || saving || !Number.isInteger(interval) || interval < 15 || interval > 300} onClick={() => void save(true)}>Enable / apply interval</button>
          <button className="rounded border px-3 py-2" disabled={!canManage || saving} onClick={() => void save(false)}>Pause detection</button>
        </div>
        {!canManage && <p className="text-xs">Admin or DevOps role required to change detection settings.</p>}
        <p className="text-xs text-slate-500">Pause takes effect after any in-flight cycle. Worker activation requires an approved backend deployment.</p>
      </>}
    </>}
    {error && <p role="alert">{error}</p>}
  </section>;
}
