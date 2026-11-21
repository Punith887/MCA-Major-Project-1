import { useState } from "react";
import { api, getApiErrorMessage } from "../services/api";

interface Explanation {
  mode: "deterministic" | "local_model";
  summary: string;
  fallback_reason: string | null;
  evidence: { anomaly_id: string; observed_at: string; metrics: Record<string, number> }[];
}

export default function IncidentExplanation({ incidentId }: { incidentId: string }) {
  const [result, setResult] = useState<Explanation | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function explain() {
    setBusy(true); setError("");
    try { setResult((await api.get<Explanation>(`/incidents/${incidentId}/explanation`)).data); }
    catch (failure) { setError(getApiErrorMessage(failure, "Explanation unavailable.")); }
    finally { setBusy(false); }
  }
  return <section className="mt-4 space-y-2 border-t pt-4" aria-label="Incident explanation">
    <button disabled={busy} onClick={() => void explain()} className="text-sm text-blue-700">{busy ? "Preparing explanation..." : "Explain incident"}</button>
    {error && <p role="alert">{error}</p>}
    {result && <>
      <p className="text-xs font-semibold">{result.mode === "local_model" ? "Local model draft — verify against evidence" : "Deterministic evidence summary"}</p>
      <p className="whitespace-pre-wrap text-sm">{result.summary}</p>
      <p className="text-xs">Advisory only. No action is executed.</p>
      {result.fallback_reason && <p className="text-xs">{result.fallback_reason}</p>}
      <ul className="space-y-2 text-xs">{result.evidence.map((item) => <li key={item.anomaly_id}>
        {item.observed_at} · Anomaly {item.anomaly_id}<br />
        {Object.entries(item.metrics).map(([key, value]) => `${key}: ${value}`).join(" · ")}
      </li>)}</ul>
    </>}
  </section>;
}
