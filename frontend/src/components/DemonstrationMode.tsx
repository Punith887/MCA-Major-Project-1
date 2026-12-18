import { useEffect, useRef, useState } from "react";
import { api, getApiErrorMessage } from "../services/api";
import type { MonitoringResource } from "../services/monitoring";
import DemonstrationFault from "./DemonstrationFault";

interface ModeStatus {
  resource_id: string;
  revision: number;
  requested_mode: "manual" | "aiops" | null;
  effective_state: string;
  configuration_conflict: boolean;
  original_configuration: { enabled: boolean; interval_seconds: number } | null;
  restore_available: boolean;
  restored: boolean;
  monitor: {
    enabled: boolean; interval_seconds: number; worker_health: string; worker_enabled?: boolean;
    state?: string;
    prometheus: string; detected_incidents: number; last_success_time: number | null;
  };
}

const labels = {
  manual: "Manual DevOps", aiops: "Intelligent AIOps",
};

function ResourceMode({ resourceId, canManage }: { resourceId: string; canManage: boolean }) {
  const [status, setStatus] = useState<ModeStatus | null>(null);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const busy = useRef(false);
  const sequence = useRef(0);
  const mounted = useRef(true);
  const path = `/monitoring/resources/${resourceId}/demonstration-mode`;

  useEffect(() => {
    mounted.current = true;
    let disposed = false;
    let timer: ReturnType<typeof setTimeout>;
    async function refresh() {
      if (!busy.current) {
        const request = ++sequence.current;
        try {
          const response = await api.get<ModeStatus>(path);
          if (!disposed && mounted.current && request === sequence.current) {
            setStatus(response.data); setError("");
          }
        } catch (cause) {
          if (!disposed && mounted.current && request === sequence.current) {
            setStatus(null); setError(getApiErrorMessage(cause, "Mode status unavailable."));
          }
        }
      }
      if (!disposed && mounted.current) timer = setTimeout(() => void refresh(), 5000);
    }
    void refresh();
    return () => { disposed = true; mounted.current = false; ++sequence.current; clearTimeout(timer); };
  }, [path]);

  async function change(mode: "manual" | "aiops" | "restore") {
    if (!status || !canManage || busy.current) return;
    busy.current = true; ++sequence.current; setSaving(true); setError("");
    try {
      const response = await api.post<ModeStatus>(path, {mode, expected_revision: status.revision});
      if (mounted.current) setStatus(response.data);
    } catch (cause) {
      if (mounted.current) {
        setStatus(null);
        setError(getApiErrorMessage(cause, "Mode update not confirmed. Waiting for backend status."));
      }
    } finally {
      busy.current = false;
      if (mounted.current) setSaving(false);
    }
  }

  return <div className="space-y-3">
    <p>Requested mode: {status?.requested_mode ? labels[status.requested_mode] : status ? "No active mode override" : "Unavailable"}</p>
    <p role="status">Verified backend state: {status?.effective_state ?? "unavailable"}</p>
    <p className="text-xs">Pausing may include an in-flight cycle. “Paused” requires a backend exclusion check; unavailable status is not confirmation.</p>
    {status && <>
      <p>Detector preference: {status.monitor.enabled ? "enabled" : "disabled"} · Interval: {status.monitor.interval_seconds}s</p>
      <p>Worker: {status.monitor.worker_health} · Last telemetry assessment: {status.monitor.prometheus}</p>
      {status.monitor.worker_enabled === false && <p>The global worker is unavailable; Manual DevOps can still disable the saved preference.</p>}
      {status.monitor.state === "runtime_mismatch" && <p>Retired or mismatched runtime. Manual DevOps disables its preference without requiring telemetry.</p>}
      <p>Recorded HTTP incidents: {status.monitor.detected_incidents}</p>
      <p>Last successful cycle: {status.monitor.last_success_time ? new Date(status.monitor.last_success_time * 1000).toLocaleString() : "Unavailable"}</p>
      {status.original_configuration && <p>Original configuration: {status.original_configuration.enabled ? "enabled" : "disabled"}, {status.original_configuration.interval_seconds}s</p>}
      {status.restored && <p>Original configuration restored.</p>}
      {status.configuration_conflict && <p role="alert">Detector settings changed outside mode control. Restoration is blocked to preserve those changes. Manual DevOps can still disable the current preference with a new snapshot.</p>}
    </>}
    {!canManage && <p>Admin or DevOps role required to change modes.</p>}
    <div className="flex flex-wrap gap-3">
      <button className="rounded border px-3 py-2 disabled:opacity-50" disabled={!canManage || !status || saving} onClick={() => void change("manual")}>Manual DevOps</button>
      <button className="rounded border px-3 py-2 disabled:opacity-50" disabled={!canManage || !status || saving || status.configuration_conflict || status.monitor.worker_enabled === false} onClick={() => void change("aiops")}>Intelligent AIOps</button>
      <button className="rounded border px-3 py-2 disabled:opacity-50" disabled={!canManage || !status?.restore_available || saving || (status.original_configuration?.enabled === true && status.monitor.worker_enabled === false)} onClick={() => void change("restore")}>Restore original configuration</button>
    </div>
    {error && <p role="alert">{error}</p>}
  </div>;
}

export default function DemonstrationMode({ resources, canManage }: { resources: MonitoringResource[]; canManage: boolean }) {
  const eligible = resources.filter(r => r.resource_type === "docker_container" && r.resource_name.startsWith("minishop:"));
  const [selected, setSelected] = useState("");
  const resourceId = eligible.some(r => r.id === selected) ? selected : eligible[0]?.id;
  return <section className="panel space-y-3 p-5" aria-label="Protected demonstration mode">
    <h3 className="font-semibold">Traditional DevOps vs Intelligent AIOps — Mode Control</h3>
    <p className="text-sm">Mode changes control automatic HTTP detection for this resource. Intelligent AIOps also permits scheduled CPU and memory anomaly detection when configured for this runtime. Manual DevOps pauses both. Telemetry collection continues. Private probe controls are separately opt-in; autonomous recovery requires separate owner authorization in Autonomous Operations.</p>
    {resourceId ? <>
      <label className="block">Demonstration resource
        <select className="block w-full border p-2" value={resourceId} onChange={e => setSelected(e.target.value)}>
          {eligible.map(r => <option key={r.id} value={r.id}>{r.resource_name}</option>)}
        </select>
      </label>
      <ResourceMode key={resourceId} resourceId={resourceId} canManage={canManage} />
      <DemonstrationFault key={`fault-${resourceId}`} resourceId={resourceId} canManage={canManage} />
    </> : <p>No registered MiniShop resource in this project.</p>}
  </section>;
}
