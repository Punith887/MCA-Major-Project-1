import { useEffect, useState } from "react";
import { Activity, RefreshCw, Play, Pause } from "lucide-react";

import {
  getAutomaticMonitorStatus,
  configureAutomaticMonitor,
  getPredictiveAlertHistory,
} from "../services/automaticPrediction";

import { getPredictionError } from "../services/predictionErrors";

import type {
  AutomaticMonitorStatus,
  PredictiveAlertHistory,
} from "../types/automaticPrediction";

const PAGE_SIZE = 10;

const statusStyles = {
  active: "bg-emerald-50 text-emerald-700",
  paused: "bg-slate-100 text-slate-700",
  pause_unverified: "bg-slate-100 text-slate-700",
  runtime_mismatch: "bg-amber-50 text-amber-700",
  waiting: "bg-blue-50 text-blue-700",
  delayed: "bg-amber-50 text-amber-700",
  degraded: "bg-rose-50 text-rose-700",
  unavailable: "bg-slate-100 text-slate-600",
};

export default function AutomaticPredictiveMonitoring() {
  const [status, setStatus] =
    useState<AutomaticMonitorStatus | null>(null);

  const [history, setHistory] =
    useState<PredictiveAlertHistory | null>(null);

  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [configError, setConfigError] = useState("");
  const [offset, setOffset] = useState(0);
  const [refreshKey, setRefreshKey] = useState(0);

  useEffect(() => {
    const controller = new AbortController();

    setLoading(true);
    setError("");
    setStatus(null);
    setHistory(null);

    async function load() {
      try {
        const [nextStatus, nextHistory] = await Promise.all([
          getAutomaticMonitorStatus(controller.signal),
          getPredictiveAlertHistory(
            PAGE_SIZE,
            offset,
            controller.signal,
          ),
        ]);

        if (controller.signal.aborted) return;

        if (nextStatus.resource_id !== nextHistory.resource_id) {
          throw new Error("Monitoring resource changed.");
        }

        setStatus(nextStatus);
        setHistory(nextHistory);
      } catch (failure: unknown) {
        if (!controller.signal.aborted) {
          setError(getPredictionError(
            failure,
            "Automatic predictive monitoring is unavailable.",
          ).detail);
        }
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      }
    }

    void load();

    return () => controller.abort();
  }, [offset, refreshKey]);

  async function toggleMonitoring(resourceId = status?.resource_id, enabled = !status?.enabled) {
    if (!status || !resourceId || saving || loading) return;

    setSaving(true);
    setConfigError("");

    try {
      await configureAutomaticMonitor({
        enabled, resource_id: resourceId,
      });
    } catch (failure: unknown) {
      setConfigError(getPredictionError(
        failure,
        "Monitoring configuration could not be confirmed.",
      ).detail);
    } finally {
      setSaving(false);
      setOffset(0);
      setRefreshKey((value) => value + 1);
    }
  }

  function refresh() {
    setConfigError("");
    setOffset(0);
    setRefreshKey((value) => value + 1);
  }

  return (
    <section className="panel space-y-5 p-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <Activity size={20} className="text-brand" />
          <h3 className="font-semibold text-ink">
            Automatic Predictive Monitoring
          </h3>
        </div>

        <button
          type="button"
          disabled={loading || saving}
          onClick={refresh}
          className="inline-flex items-center gap-2 rounded-lg border border-slate-200 px-3 py-2 text-sm disabled:opacity-50"
        >
          <RefreshCw
            size={16}
            className={loading ? "animate-spin" : ""}
          />
          Refresh monitoring
        </button>
      </div>

      <p className="text-sm text-slate-500">
        Periodic CPU and memory forecasting for the configured
        MiniShop container. No automatic remediation is performed.
      </p>

      {loading && (
        <p role="status" className="text-sm text-slate-500">
          Loading automatic monitoring...
        </p>
      )}

      {error && (
        <p role="alert" className="rounded-lg bg-rose-50 p-3 text-sm text-rose-700">
          {error}
        </p>
      )}

      {configError && (
        <p role="alert" className="rounded-lg bg-rose-50 p-3 text-sm text-rose-700">
          {configError}
        </p>
      )}

      {status && (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div>
              <p className="text-xs text-slate-500">Resource</p>
              <p className="font-semibold">MiniShop Container</p>
            </div>

            <div>
              <p className="text-xs text-slate-500">Scheduler status</p>
              <span className={`inline-block rounded-full px-3 py-1 text-xs font-medium capitalize ${statusStyles[status.status]}`}>
                {status.status}
              </span>
            </div>

            <div>
              <p className="text-xs text-slate-500">Forecast interval</p>
              <p className="font-semibold">
                {status.interval_seconds / 60} minutes
              </p>
            </div>

            <div>
              <p className="text-xs text-slate-500">Last execution</p>
              <p className="text-sm font-semibold">
                {status.last_run
                  ? new Date(
                      status.last_run.finished_at * 1000
                    ).toLocaleString()
                  : "Not started"}
              </p>
              {status.last_run && (
                <p className="text-xs text-slate-500">
                  {status.last_run.successful
                    ? "Successful"
                    : "Failed"}
                </p>
              )}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <button
              type="button"
              disabled={
                loading ||
                saving ||
                (!status.scheduler_available && !status.enabled)
              }
              onClick={() => void toggleMonitoring()}
              className="inline-flex items-center gap-2 rounded-lg bg-brand px-4 py-2 text-sm font-medium text-white disabled:opacity-50"
            >
              {status.enabled ? <Pause size={16} /> : <Play size={16} />}
              {saving
                ? "Updating..."
                : status.enabled
                  ? "Disable saved preference"
                  : "Enable monitoring"}
            </button>

            <p className="text-xs text-slate-500">
              {status.enabled
                ? "Saved preference: enabled. Worker availability and runtime identity determine execution."
                : "Saved preference: disabled. Execution pause is unverified; an in-flight cycle may finish."}
            </p>
          </div>

          {status.status === "runtime_mismatch" && <p>Retired or mismatched runtime. Disable its saved preference; an operator must select the current resource.</p>}
          {!!status.retired_preferences?.length && <div className="space-y-2">
            <p>Previous resources retain enabled preferences. These are not transferred to the current resource.</p>
            {status.retired_preferences.map(resource => <div key={resource.resource_id}>
              <p className="break-all">{resource.resource_name}</p>
              <button disabled={saving || loading} onClick={() => void toggleMonitoring(resource.resource_id, false)}>
                Disable old preference
              </button>
            </div>)}
          </div>}
          {!status.scheduler_available && (
            <p className="rounded-lg bg-amber-50 p-3 text-sm text-amber-700">
              The predictive scheduler is disabled in backend configuration.
            </p>
          )}

          <p className="text-xs text-slate-500">
            Scheduler status is based on recorded executions.
            Refresh to retrieve the latest status.
            Pausing monitoring does not delete historical alerts.
          </p>
        </>
      )}

      {history && (
        <div className="space-y-3 border-t border-slate-200 pt-4">
          <h4 className="font-semibold text-ink">
            Persistent Predictive Alert History
          </h4>

          {history.items.length === 0 ? (
            <p className="rounded-lg bg-slate-50 p-4 text-sm text-slate-600">
              No predictive alerts recorded on this page.
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b text-xs text-slate-500">
                  <tr>
                    <th className="py-3 pr-3">Detected</th>
                    <th className="pr-3">Metric</th>
                    <th className="pr-3">Risk</th>
                    <th className="pr-3">Observed</th>
                    <th className="pr-3">Forecast</th>
                    <th className="pr-3">Threshold</th>
                    <th>Horizon</th>
                  </tr>
                </thead>

                <tbody>
                  {history.items.map((alert) => (
                    <tr key={alert.id} className="border-b border-slate-100">
                      <td className="py-3 pr-3">
                        {new Date(alert.detected_at).toLocaleString()}
                      </td>
                      <td className="pr-3">
                        {alert.metric === "cpu" ? "CPU" : "Memory"}
                      </td>
                      <td className="pr-3">
                        <span className={`rounded-full px-2 py-1 text-xs font-medium capitalize ${
                          alert.severity === "critical"
                            ? "bg-rose-50 text-rose-700"
                            : "bg-orange-50 text-orange-700"
                        }`}>
                          {alert.severity}
                        </span>
                      </td>
                      <td className="pr-3">
                        {alert.current_value.toFixed(2)}%
                      </td>
                      <td className="pr-3">
                        {alert.predicted_value.toFixed(2)}%
                      </td>
                      <td className="pr-3">{alert.threshold}%</td>
                      <td>+{alert.horizon_minutes} min</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          <div className="flex items-center justify-between gap-3">
            <button
              type="button"
              disabled={offset === 0 || loading || saving}
              onClick={() => setOffset(
                (value) => Math.max(0, value - PAGE_SIZE)
              )}
              className="rounded-lg border px-3 py-2 text-sm disabled:opacity-40"
            >
              Previous
            </button>

            <span className="text-xs text-slate-500">
              Page {Math.floor(offset / PAGE_SIZE) + 1}
            </span>

            <button
              type="button"
              disabled={
                !history.has_more ||
                offset + PAGE_SIZE > 10000 ||
                loading ||
                saving
              }
              onClick={() => setOffset(
                (value) => value + PAGE_SIZE
              )}
              className="rounded-lg border px-3 py-2 text-sm disabled:opacity-40"
            >
              Next
            </button>
          </div>

          <p className="text-xs text-slate-500">
            Historical alerts are not necessarily active risks.
            Forecast values are estimates, not confirmed future events.
          </p>
        </div>
      )}
    </section>
  );
}
