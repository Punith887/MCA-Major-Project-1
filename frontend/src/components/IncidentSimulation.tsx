import { useState } from "react";
import { api, getApiErrorMessage } from "../services/api";

interface Plan { id: number; state: string; steps: string[]; expires_at: string; outcome?: string }

export default function IncidentSimulation({ incidentId }: { incidentId: string }) {
  const [plan, setPlan] = useState<Plan | null>(null);
  const [approved, setApproved] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function request(approve = false) {
    setBusy(true); setError("");
    try {
      const base = `/incidents/${incidentId}/simulation-plans`;
      const response = approve && plan
        ? await api.post<Plan>(`${base}/${plan.id}/approve`, { approve: true })
        : await api.post<Plan>(base);
      setPlan(response.data); setApproved(false);
    } catch (failure) { setError(getApiErrorMessage(failure, "Simulation request failed.")); }
    finally { setBusy(false); }
  }
  return <section className="mt-4 space-y-3 border-t pt-4" aria-label="Remediation simulation">
    <h4 className="text-sm font-semibold">Remediation simulation</h4>
    <p className="text-xs">Approval records a simulated outcome only. No services are changed.</p>
    <button disabled={busy} onClick={() => void request()} className="text-sm text-blue-700">Prepare simulation plan</button>
    {error && <p role="alert">{error}</p>}
    {plan && <>
      <ol className="list-inside list-decimal text-xs">{plan.steps.map((step) => <li key={step}>{step}</li>)}</ol>
      <p className="text-xs">Status: {plan.state} · Expires: {new Date(plan.expires_at).toLocaleString()}</p>
      {plan.state === "pending" && <>
        <label className="block text-xs"><input type="checkbox" checked={approved} onChange={(event) => setApproved(event.target.checked)} /> I approve this simulation plan.</label>
        <button disabled={busy || !approved} onClick={() => void request(true)} className="text-sm text-blue-700 disabled:opacity-50">Approve and simulate</button>
      </>}
      {plan.outcome && <p role="status" className="text-sm">{plan.outcome}</p>}
    </>}
  </section>;
}
