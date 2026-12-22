import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Line, LineChart, CartesianGrid, XAxis, YAxis, Tooltip, ResponsiveContainer } from "recharts";
import { getContainerMetrics, registerContainerResource, type ContainerSample } from "../services/monitoring";
import { getApiErrorMessage } from "../services/api";

export default function ContainerMonitoring({ projectId, onRegistered }: {
  projectId: string; onRegistered: () => Promise<void>;
}) {
  const [samples, setSamples] = useState<ContainerSample[]>([]);
  const [history, setHistory] = useState<Record<string, ContainerSample[]>>({});
  const [service, setService] = useState("backend");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      try {
        const next = await getContainerMetrics();
        if (!active) return;
        setSamples(next);
        setError("");
        setHistory((previous) => Object.fromEntries(next.map((sample) => {
          const prior = previous[sample.container_id] ?? [];
          const points = prior.at(-1)?.sampled_at === sample.sampled_at ? prior : [...prior, sample].slice(-60);
          return [sample.container_id, points];
        })));
      } catch (failure) {
        if (!active) return;
        setSamples([]);
        setError(getApiErrorMessage(failure, "Live container metrics are unavailable."));
      } finally {
        if (active) {
          setLoading(false);
          timer = setTimeout(poll, 15000);
        }
      }
    }
    void poll();
    return () => { active = false; clearTimeout(timer); };
  }, []);

  const selected = samples.find((sample) => sample.service === service);
  const points = selected ? (history[selected.container_id] ?? []).map((sample) => ({
    time: new Date(sample.sampled_at).toLocaleTimeString(),
    cpu: sample.cpu_percent,
    ram: sample.memory_working_set_bytes / 1048576,
  })) : [];

  async function register() {
    if (!selected || saving) return;
    setSaving(true); setNotice("");
    try {
      await registerContainerResource(projectId, service, selected.container_id);
      await onRegistered();
      setNotice("Container registered. Run detection from Anomalies when at least 30 history samples are available.");
    } catch (failure) {
      setNotice(getApiErrorMessage(failure, "Container registration failed."));
    } finally { setSaving(false); }
  }

  return <section className="panel space-y-4 p-5" aria-label="Live container monitoring">
    <h3 className="font-semibold">Live container CPU and RAM</h3>
    <p className="text-sm text-slate-500">Refreshes every 15 seconds. Charts retain up to 60 observations from this page session. One CPU core is 100%; RAM shows working set in MiB.</p>
    {loading && <p role="status">Loading container metrics...</p>}
    {error && <p role="alert">{error}</p>}
    <label className="block">Container service <select aria-label="Container service" value={service} onChange={(event) => setService(event.target.value)}>
      {["backend", "frontend", "postgres", "prometheus", "grafana", "minishop"].map((name) => <option key={name}>{name}</option>)}
    </select></label>
    {!loading && !error && !selected && <p role="status">No fresh telemetry for this service. Application health is unknown.</p>}
    {selected && <>
      <p>Fresh running-container telemetry available. Application health is not assessed by CPU/RAM metrics.</p>
      <p>CPU: {selected.cpu_percent === null ? "Warming up" : `${selected.cpu_percent.toFixed(2)}%`} · RAM: {(selected.memory_working_set_bytes / 1048576).toFixed(2)} MiB</p>
      <p className="break-all text-xs text-slate-500">Runtime: <span title={selected.container_id}>{selected.container_id.slice(0, 12)}…</span> · Sampled: {new Date(selected.sampled_at).toLocaleString()}</p>
      <div style={{ height: 240 }}>
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={points}><CartesianGrid strokeDasharray="3 3" /><XAxis dataKey="time" />
            <YAxis yAxisId="cpu" unit="%" /><YAxis yAxisId="ram" orientation="right" unit=" MiB" />
            <Tooltip cursor={{ stroke: "var(--quiet)", strokeDasharray: "4 4" }} /><Line yAxisId="cpu" dataKey="cpu" name="CPU %" stroke="#2563eb" connectNulls={false} isAnimationActive={false} />
            <Line yAxisId="ram" dataKey="ram" name="RAM MiB" stroke="#059669" isAnimationActive={false} />
          </LineChart>
        </ResponsiveContainer>
      </div>
      <button className="rounded bg-blue-600 px-3 py-2 text-white disabled:opacity-50" disabled={!projectId || saving} onClick={() => void register()}>Register selected container</button>
      {!projectId && <p>Create or select a project below to register this container.</p>}
    </>}
    {notice && <p role="status">{notice}</p>}
    <div className="flex gap-4"><Link to="/anomalies">View anomalies and run detection</Link><Link to="/incidents">View linked incidents</Link></div>
  </section>;
}
