import {
  AlertTriangle,
  CheckCircle2,
  Clock3,
  RefreshCw,
  ShieldAlert,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useAuth } from "../context/AuthContext";
import { getApiErrorMessage } from "../services/api";
import {
  acknowledgeIncident,
  getRecentIncidents,
  resolveIncident,
} from "../services/dashboard";
import type { IncidentRecord } from "../types/api";
import IncidentExplanation from "../components/IncidentExplanation";
import IncidentSimulation from "../components/IncidentSimulation";

type IncidentStatus = IncidentRecord["status"];
type IncidentSeverity = IncidentRecord["severity"];
type FilterValue<T extends string> = T | "all";

const severityOptions: Array<{ value: IncidentSeverity; label: string }> = [
  { value: "critical", label: "Critical" },
  { value: "high", label: "High" },
  { value: "medium", label: "Medium" },
  { value: "low", label: "Low" },
];

const statusOptions: Array<{ value: IncidentStatus; label: string }> = [
  { value: "open", label: "Open" },
  { value: "acknowledged", label: "Acknowledged" },
  { value: "resolved", label: "Resolved" },
];

function formatDate(value: string | null) {
  return value ? new Date(value).toLocaleString() : "—";
}

function labelize(value: string) {
  return value.replaceAll("_", " ");
}

function severityClasses(severity: IncidentSeverity) {
  return {
    critical: "bg-rose-100 text-rose-700 ring-rose-200",
    high: "bg-orange-100 text-orange-700 ring-orange-200",
    medium: "bg-amber-100 text-amber-700 ring-amber-200",
    low: "bg-blue-100 text-blue-700 ring-blue-200",
  }[severity];
}

function statusClasses(status: IncidentStatus) {
  return {
    open: "bg-rose-50 text-rose-700 ring-rose-200",
    acknowledged: "bg-amber-50 text-amber-700 ring-amber-200",
    resolved: "bg-emerald-50 text-emerald-700 ring-emerald-200",
  }[status];
}

function StatusBadge({ status }: { status: IncidentStatus }) {
  return (
    <span
      className={`inline-flex items-center rounded-full px-2.5 py-1 text-[11px] font-semibold capitalize ring-1 ring-inset ${statusClasses(status)}`}
    >
      {labelize(status)}
    </span>
  );
}

function SeverityBadge({ severity }: { severity: IncidentSeverity }) {
  return (
    <span
      className={`inline-flex items-center rounded-full px-2.5 py-1 text-[11px] font-semibold capitalize ring-1 ring-inset ${severityClasses(severity)}`}
    >
      {severity}
    </span>
  );
}

function DetailRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-start justify-between gap-4 border-b border-slate-100 py-3 last:border-0">
      <dt className="text-xs font-medium text-slate-400">{label}</dt>
      <dd className="max-w-[68%] break-words text-right text-xs font-medium capitalize text-slate-600">
        {value}
      </dd>
    </div>
  );
}

export default function IncidentsPage() {
  const { user } = useAuth();
  const [incidents, setIncidents] = useState<IncidentRecord[]>([]);
  const [selectedIncidentId, setSelectedIncidentId] = useState<string | null>(null);
  const [statusFilter, setStatusFilter] = useState<FilterValue<IncidentStatus>>("all");
  const [severityFilter, setSeverityFilter] = useState<FilterValue<IncidentSeverity>>("all");
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [actionId, setActionId] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const canMutate = user?.role === "admin" || user?.role === "devops_engineer";

  const loadIncidents = useCallback(async (showLoading = false) => {
    if (showLoading) setLoading(true);
    else setRefreshing(true);
    setError("");
    try {
      const records = await getRecentIncidents();
      setIncidents(records);
      setSelectedIncidentId((current) => {
        if (current && records.some((incident) => incident.id === current)) return current;
        return records[0]?.id ?? null;
      });
    } catch (requestError: unknown) {
      setError(getApiErrorMessage(requestError, "Incident data could not be loaded."));
    } finally {
      if (showLoading) setLoading(false);
      else setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    void loadIncidents(true);
  }, [loadIncidents]);

  const [query, setQuery] = useState("");
  const filteredIncidents = useMemo(
    () =>
      incidents.filter(
        (incident) =>
          [incident.title, incident.id].join(" ").toLowerCase().includes(query.trim().toLowerCase()) &&
          (statusFilter === "all" || incident.status === statusFilter) &&
          (severityFilter === "all" || incident.severity === severityFilter),
      ),
    [incidents, severityFilter, statusFilter, query],
  );

  const selectedIncident =
    filteredIncidents.find((incident) => incident.id === selectedIncidentId) ??
    filteredIncidents[0] ??
    null;

  const handleMutation = async (incident: IncidentRecord, action: "acknowledge" | "resolve") => {
    const actionLabel = action === "acknowledge" ? "acknowledge" : "resolve";
    if (!window.confirm(`Are you sure you want to ${actionLabel} this incident?`)) return;

    setActionId(incident.id);
    setError("");
    setNotice("");
    try {
      const updated =
        action === "acknowledge"
          ? await acknowledgeIncident(incident.id)
          : await resolveIncident(incident.id);
      setSelectedIncidentId(updated.id);
      setNotice(`Incident ${actionLabel}d successfully.`);
      await loadIncidents();
    } catch (requestError: unknown) {
      setError(getApiErrorMessage(requestError, `Incident could not be ${actionLabel}d.`));
    } finally {
      setActionId(null);
    }
  };

  const totalActive = incidents.filter((incident) => incident.status !== "resolved").length;
  const criticalCount = incidents.filter((incident) => incident.severity === "critical").length;

  return (
    <div className="space-y-6">
      <section className="flex flex-col justify-between gap-4 lg:flex-row lg:items-end">
        <div>
          <p className="text-xs font-medium uppercase tracking-[0.12em] text-brand">Operations control</p>
          <h2 className="mt-1.5 text-2xl font-semibold tracking-tight text-ink">Incident management</h2>
          <p className="mt-1 max-w-2xl text-sm text-slate-500">
            Review anomaly-driven incidents, track ownership, and move active work through its lifecycle.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void loadIncidents()}
          disabled={loading || refreshing}
          className="inline-flex h-10 items-center justify-center gap-2 rounded-lg border border-slate-200 bg-white px-3.5 text-xs font-semibold text-slate-600 shadow-sm transition hover:bg-slate-50 disabled:cursor-wait disabled:opacity-60"
        >
          <RefreshCw size={15} className={refreshing ? "animate-spin" : ""} />
          Refresh incidents
        </button>
      </section>

      {notice && (
        <div role="status" className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-700">
          {notice}
        </div>
      )}
      {error && (
        <div role="alert" className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">
          {error}
        </div>
      )}

      <section className="grid gap-3 sm:grid-cols-3">
        <div className="panel flex items-center gap-3 p-4">
          <span className="rounded-lg bg-amber-50 p-2 text-amber-700"><Clock3 size={17} /></span>
          <div><p className="text-xs text-slate-400">Active incidents</p><p className="mt-0.5 text-xl font-semibold text-ink">{totalActive}</p></div>
        </div>
        <div className="panel flex items-center gap-3 p-4">
          <span className="rounded-lg bg-rose-50 p-2 text-rose-700"><ShieldAlert size={17} /></span>
          <div><p className="text-xs text-slate-400">Critical severity</p><p className="mt-0.5 text-xl font-semibold text-ink">{criticalCount}</p></div>
        </div>
        <div className="panel flex items-center gap-3 p-4">
          <span className="rounded-lg bg-emerald-50 p-2 text-emerald-700"><CheckCircle2 size={17} /></span>
          <div><p className="text-xs text-slate-400">Total records</p><p className="mt-0.5 text-xl font-semibold text-ink">{incidents.length}</p></div>
        </div>
      </section>

      <section className="panel overflow-hidden">
        <input className="m-4 w-[calc(100%-2rem)]" type="search" aria-label="Search incidents" placeholder="Search by incident title or ID" value={query} onChange={e => setQuery(e.target.value)}/>
        <div className="flex flex-col gap-3 border-b border-slate-100 p-4 sm:flex-row sm:items-center sm:justify-between sm:px-5">
          <div>
            <h3 className="text-sm font-semibold text-ink">Incident queue</h3>
            <p className="mt-0.5 text-xs text-slate-400">{filteredIncidents.length} matching record{filteredIncidents.length === 1 ? "" : "s"}</p>
          </div>
          <div className="flex flex-col gap-2 sm:flex-row">
            <label className="flex items-center gap-2 text-xs text-slate-500">
              Status
              <select value={statusFilter} onChange={(event) => setStatusFilter(event.target.value as FilterValue<IncidentStatus>)} className="rounded-lg border border-slate-200 bg-white px-2.5 py-2 text-xs text-slate-600 outline-none focus:border-brand">
                <option value="all">All statuses</option>
                {statusOptions.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
              </select>
            </label>
            <label className="flex items-center gap-2 text-xs text-slate-500">
              Severity
              <select value={severityFilter} onChange={(event) => setSeverityFilter(event.target.value as FilterValue<IncidentSeverity>)} className="rounded-lg border border-slate-200 bg-white px-2.5 py-2 text-xs text-slate-600 outline-none focus:border-brand">
                <option value="all">All severities</option>
                {severityOptions.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
              </select>
            </label>
          </div>
        </div>

        {loading ? (
          <p className="py-16 text-center text-xs text-slate-400">Loading incidents...</p>
        ) : incidents.length === 0 ? (
          <div className="flex flex-col items-center justify-center px-6 py-16 text-center">
            <span className="rounded-2xl bg-slate-100 p-4 text-slate-400"><AlertTriangle size={24} /></span>
            <p className="mt-4 text-sm font-medium text-slate-600">No incident records are available.</p>
            <p className="mt-1 text-xs text-slate-400">Detected anomalies will appear here when they create incidents.</p>
          </div>
        ) : filteredIncidents.length === 0 ? (
          <p className="py-16 text-center text-xs text-slate-400">No incidents match the selected filters.</p>
        ) : (
          <div className="grid lg:grid-cols-[minmax(0,1.1fr)_minmax(340px,0.9fr)]">
            <div className="divide-y divide-slate-100 lg:border-r lg:border-slate-100">
              {filteredIncidents.map((incident) => (
                <button
                  type="button"
                  key={incident.id}
                  onClick={() => setSelectedIncidentId(incident.id)}
                  className={`block w-full p-4 text-left transition hover:bg-slate-50 sm:p-5 ${selectedIncident?.id === incident.id ? "bg-blue-50/50" : ""}`}
                  aria-pressed={selectedIncident?.id === incident.id}
                >
                  <div className="flex items-start gap-3">
                    <span className={`mt-0.5 rounded-lg p-2 ${incident.severity === "critical" || incident.severity === "high" ? "bg-rose-50 text-rose-700" : "bg-amber-50 text-amber-700"}`}>
                      <AlertTriangle size={16} />
                    </span>
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <p className="truncate text-sm font-semibold text-slate-700">{incident.title}</p>
                        <SeverityBadge severity={incident.severity} />
                      </div>
                      <div className="mt-2 flex flex-wrap items-center gap-2">
                        <StatusBadge status={incident.status} />
                        <span className="text-[11px] text-slate-400">Detected {formatDate(incident.detected_at)}</span>
                      </div>
                    </div>
                  </div>
                </button>
              ))}
            </div>

            <aside className="border-t border-slate-100 bg-slate-50/40 p-4 sm:p-5 lg:border-t-0">
              {selectedIncident ? (
                <div>
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <p className="text-[10px] font-semibold uppercase tracking-[0.14em] text-brand">Incident detail</p>
                      <h3 className="mt-1 text-base font-semibold text-ink">{selectedIncident.title}</h3>
                    </div>
                    <StatusBadge status={selectedIncident.status} />
                  </div>
                  <div className="mt-4 flex flex-wrap gap-2"><SeverityBadge severity={selectedIncident.severity} /><span className="rounded-full bg-white px-2.5 py-1 text-[11px] font-medium capitalize text-slate-500 ring-1 ring-inset ring-slate-200">{selectedIncident.status}</span></div>
                  {selectedIncident.description && <p className="mt-4 whitespace-pre-wrap break-words text-xs leading-5 text-slate-500">{selectedIncident.description}</p>}
                  <IncidentExplanation key={selectedIncident.id} incidentId={selectedIncident.id} />
                  {canMutate && selectedIncident.status !== "resolved" && <IncidentSimulation key={`simulation-${selectedIncident.id}`} incidentId={selectedIncident.id} />}
                  <h4 className="mt-4 border-t pt-3 font-semibold">Lifecycle timeline</h4>
                  <dl className="mt-2 border-l-2 border-blue-200 pl-3">
                    <DetailRow label="Detected" value={formatDate(selectedIncident.detected_at)} />
                    <DetailRow label="Acknowledged" value={formatDate(selectedIncident.acknowledged_at)} />
                    <DetailRow label="Acknowledged by" value={selectedIncident.acknowledged_by_id ?? "—"} />
                    <DetailRow label="Resolved" value={formatDate(selectedIncident.resolved_at)} />
                    <DetailRow label="Resolved by" value={selectedIncident.resolved_by_id ?? "—"} />
                    <DetailRow label="Last updated" value={formatDate(selectedIncident.updated_at)} />
                    <DetailRow label="Resource" value={selectedIncident.resource_id ?? "—"} />
                  </dl>
                  {canMutate && selectedIncident.status !== "resolved" && (
                    <div className="mt-5 flex flex-col gap-2 sm:flex-row">
                      {selectedIncident.status === "open" && <button type="button" onClick={() => void handleMutation(selectedIncident, "acknowledge")} disabled={actionId === selectedIncident.id} className="primary-button flex-1 px-4">{actionId === selectedIncident.id ? "Updating..." : "Acknowledge"}</button>}
                      <button type="button" onClick={() => void handleMutation(selectedIncident, "resolve")} disabled={actionId === selectedIncident.id} className="flex h-11 flex-1 items-center justify-center rounded-[0.55rem] bg-emerald-600 px-4 text-xs font-semibold text-white transition hover:bg-emerald-700 disabled:cursor-wait disabled:opacity-60">{actionId === selectedIncident.id ? "Updating..." : "Resolve incident"}</button>
                    </div>
                  )}
                  {!canMutate && selectedIncident.status !== "resolved" && <p className="mt-5 rounded-lg border border-slate-200 bg-white px-3 py-2.5 text-xs text-slate-500">Viewer access is read-only for incident lifecycle actions.</p>}
                </div>
              ) : <p className="py-12 text-center text-xs text-slate-400">Select an incident to view its details.</p>}
            </aside>
          </div>
        )}
      </section>
    </div>
  );
}
