import { useEffect, useRef, useState } from "react";
import { api, getApiErrorMessage } from "../services/api";

interface Evidence {
  action: string;
  armed?: boolean;
  expires_in_seconds?: number;
  http_status?: number | null;
  recovery_verified?: boolean;
  health_ok?: boolean;
  telemetry_after_stop?: boolean;
  detector_checkpoint: { state: string; incident_id?: string | null; counter: number; sample_time: number } | null;
}

export default function DemonstrationFault({ resourceId, canManage }: { resourceId: string; canManage: boolean }) {
  const [result, setResult] = useState<Evidence | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const sequence = useRef(0);
  useEffect(() => () => { ++sequence.current; }, []);
  async function control(action: "sustain" | "activate" | "probe" | "stop" | "status" | "verify" | "detect") {
    if (action === "sustain" && !window.confirm("Interrupt all MiniShop checkouts and fail private probes for up to 120 seconds?")) return;
    if (!canManage || (busy && action !== "stop")) return;
    const request = ++sequence.current;
    setBusy(true); setResult(null); setError("");
    try {
      if (action === "detect") {
        const response = await api.post(`/monitoring/resources/${resourceId}/http-detect`);
        if (request === sequence.current) setResult({ action, detector_checkpoint: response.data });
        return;
      }
      const response = await api.post<Evidence>(`/monitoring/resources/${resourceId}/demonstration-fault`, { action });
      if (request === sequence.current) setResult(response.data);
    } catch (cause) {
      if (request === sequence.current) setError(getApiErrorMessage(cause, "Demo outcome unconfirmed. Stop or await expiry (up to 120 seconds)."));
    } finally {
      if (request === sequence.current) setBusy(false);
    }
  }
  return <section className="space-y-3 border-t pt-3" aria-label="Controlled HTTP demonstration">
    <h4 className="font-semibold">Private HTTP fault controls</h4>
    <p>Disabled unless provisioned by an operator. A single probe consumes the 60-second arm. The separately enabled sustained demo fails all checkouts and private probes for up to 120 seconds. Stop cancels the fault.</p>
    <div className="flex flex-wrap gap-3">
      {([ ["detect", "Establish baseline / detect manually"], ["status", "Read fault status"], ["activate", "Arm for 60 seconds"], ["sustain", "Start sustained checkout fault"], ["probe", "Send one probe"],
        ["stop", "Stop fault"], ["verify", "Verify probe recovery"] ] as const).map(([action, label]) =>
        <button key={action} className="rounded border px-3 py-2 disabled:opacity-50"
          disabled={!canManage || (busy && action !== "stop")} onClick={() => void control(action)}>{label}</button>)}
    </div>
    {error && <p role="alert">{error}</p>}
    {result && <div>
      {result.armed !== undefined && <p>Last confirmed armed state: {result.armed ? "armed" : "disarmed"}. Remaining at response: {result.expires_in_seconds ?? 0}s. Refresh status; this is not a live timer.</p>}
      {result.http_status != null && <p>Actual probe HTTP status: {result.http_status}</p>}
      {result.recovery_verified !== undefined && <p>Probe recovery: {result.recovery_verified ? "verified at this check" : "not verified"}. Health: {result.health_ok ? "HTTP 200" : "not confirmed"}; telemetry after Stop: {result.telemetry_after_stop ? "observed" : "pending"}.</p>}
      <p>Latest recorded detector checkpoint: {result.detector_checkpoint?.state ?? "none"}.
        {result.detector_checkpoint && <> Counter: {result.detector_checkpoint.counter}; sampled {new Date(result.detector_checkpoint.sample_time * 1000).toLocaleString()}.</>}</p>
      <p>Recorded incident: {result.detector_checkpoint?.incident_id ?? "none in this checkpoint"}. Historical evidence is not proof of this probe.</p>
    </div>}
    <p>Traditional: establish a baseline, then detect manually after the scrape. AIOps: wait for a verified automatic cycle. Stop, wait for a fresh scrape, then verify recovery.</p>
    <p><a className="underline" href="/incidents">Recorded incidents</a> · <a className="underline" href="/ai-insights">Actual advisory insights and fallback reasons</a> · <a className="underline" href="/operations">Recorded remediation proposals and execution evidence</a></p>
    <p>No automatic resolution or remediation is claimed. Actual container restart remains disabled. HTTP-only incidents may have no linked AI measurements; that fallback is expected.</p>
  </section>;
}
