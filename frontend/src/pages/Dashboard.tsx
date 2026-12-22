import { Skeleton } from "../components/common/Workspace";
import { getHostPredictions } from "../services/predictions";
import type { HostPredictionResponse } from "../types/predictions";
import { DEPLOYMENT_LABEL } from "../utils/deployment";
import {
  Activity,
  AlertTriangle,
  ArrowUpRight,
  Boxes,
  CheckCircle2,
  Clock3,
  Rocket,
} from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { HostMetricChart } from "../components/dashboard/DemoMetricChart";
import { HealthOverview } from "../components/dashboard/HealthOverview";
import { MetricCard } from "../components/dashboard/MetricCard";
import { getApiErrorMessage } from "../services/api";
import {
  getDashboardOverview,
  getRecentDeployments,
  getRecentIncidents,
  getHostMetrics,
} from "../services/dashboard";
import type {
  DashboardOverview,
  DeploymentRecord,
  HostMetricsResponse,
  IncidentRecord,
} from "../types/api";

export default function Dashboard() {
  const [overview, setOverview] = useState<DashboardOverview | null>(null);
  const [incidents, setIncidents] = useState<IncidentRecord[]>([]);
  const [deployments, setDeployments] = useState<DeploymentRecord[]>([]);
  const [error, setError] = useState("");
  const [hostMetrics, setHostMetrics] = useState<HostMetricsResponse | null>(null);
  const [hostMetricsLoading, setHostMetricsLoading] = useState(true);
  const [hostMetricsError, setHostMetricsError] = useState<string | null>(null);

  const [forecast, setForecast] = useState<HostPredictionResponse | null>();
  const [updated, setUpdated] = useState<Date>();
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    async function refresh() {
      if (signal.aborted) return;
      try {
        const [dashboard, recentIncidents, recentDeployments] = await Promise.all([
          getDashboardOverview(), getRecentIncidents(), getRecentDeployments()
        ]);
        if (signal.aborted) return;
        setOverview(dashboard);
        setIncidents(recentIncidents.slice(0, 5));
        setDeployments(recentDeployments.slice(0, 5));
        setUpdated(new Date());
        setError("");
      } catch (cause) {
        if (!signal.aborted) setError(getApiErrorMessage(cause, "Dashboard refresh failed."));
      }
    }
    async function predict() {
      if (signal.aborted) return;
      const result = await getHostPredictions(signal).catch(() => null);
      const age = result ? Date.now() - Date.parse(result.generated_at) : NaN;
      if (!signal.aborted) setForecast(age >= -30000 && age <= 300000 ? result : null);
    }
    const start = setTimeout(() => { void refresh(); void predict(); }, 0);
    const onVisibility = () => {
      if (!document.hidden) {
        setForecast(previous => previous && Date.now() - Date.parse(previous.generated_at) > 300000 ? null : previous);
      }
    };
    document.addEventListener("visibilitychange", onVisibility);
    const summaryTimer = setInterval(() => { if (!document.hidden) void refresh(); }, 60000);
    const predictionTimer = setInterval(() => { if (!document.hidden) void predict(); }, 300000);
    return () => {
      controller.abort();
      clearTimeout(start);
      document.removeEventListener("visibilitychange", onVisibility);
      clearInterval(summaryTimer);
      clearInterval(predictionTimer);
    };
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    let disposed = false;
    let timeoutId: ReturnType<typeof setTimeout>;

    const loadHostMetrics = async () => {
      try {
        if (document.hidden) {
          setHostMetrics(null);
          setHostMetricsError("Telemetry paused while the workspace is hidden.");
          return;
        }
        const result = await getHostMetrics(controller.signal);
        if (disposed) return;
        const age = Date.now() - Date.parse(result.queried_at);
        const latest = Math.max(...result.samples.map(sample => Date.parse(sample.timestamp)));
        const lag = Date.parse(result.queried_at) - latest;
        if (!Number.isFinite(age) || age > 60000 || age < -30000 ||
            (result.samples.length && (!Number.isFinite(lag) || lag > Math.max(60000, result.step_seconds * 3000) || lag < -30000))) {
          setHostMetrics(null);
          setHostMetricsError("Host telemetry is stale or clocks disagree.");
          return;
        }
        setHostMetrics(result);
        setHostMetricsError(null);
      } catch (requestError: unknown) {
        if (disposed || controller.signal.aborted) return;
        setHostMetrics(null);
        setHostMetricsError(
          getApiErrorMessage(requestError, "Host metrics could not be loaded."),
        );
      } finally {
        if (!disposed) {
          setHostMetricsLoading(false);
          timeoutId = setTimeout(() => {
            void loadHostMetrics();
          }, 15_000);
        }
      }
    };

    timeoutId = setTimeout(loadHostMetrics, 0);
    return () => {
      disposed = true;
      controller.abort();
      clearTimeout(timeoutId);
    };
  }, []);

  const hostMetricStatus = hostMetricsLoading
    ? "loading"
    : hostMetricsError
      ? "error"
      : "ready";

  return (
    <div className="space-y-6">
      <section className="flex flex-col justify-between gap-3 sm:flex-row sm:items-end">
        <div>
          <p className="text-xs font-medium uppercase tracking-[0.12em] text-brand">{DEPLOYMENT_LABEL}</p>
          <h2 className="mt-1.5 text-2xl font-semibold tracking-tight text-ink">Operations overview</h2>
          <p className="mt-1 text-sm text-slate-500">Resource snapshot {updated ? updated.toLocaleString() : "pending"} &middot; Host telemetry refreshes every 15s</p>
        </div>
        <Link className="primary-button gap-2 px-4" to="/monitoring">Infrastructure <ArrowUpRight size={15}/></Link>
      </section>

      {error && <div role="alert" className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">{error}</div>}

      <section className="panel flex flex-wrap items-center gap-4 p-4">
        <div className="mr-auto"><h3 className="font-semibold">Host risk forecast</h3>
          <p className="text-xs text-slate-500">{forecast ? "Generated " + new Date(forecast.generated_at).toLocaleString() : forecast === null ? "Forecast unavailable" : "Loading forecast?"}</p>
        </div>
        {forecast && (["cpu","memory"] as const).map(metric =>
          <div key={metric} className="flex flex-wrap items-center gap-2 text-xs">
            <strong className="uppercase">{metric}</strong>
            {([5,15,30] as const).map(minutes => {
              const risk = forecast[metric]?.data_quality?.status === "valid"
                ? forecast[metric].predictions.find(point => point.minutes === minutes)?.risk : undefined;
              const tone = !risk ? "bg-slate-100" : risk === "normal" ? "bg-emerald-50 text-emerald-700"
                : risk === "moderate" ? "bg-amber-50 text-amber-800" : "bg-rose-50 text-rose-700";
              return <span key={minutes} className={"rounded-md px-2 py-1 " + tone}>{minutes}m &middot; {risk ?? "unavailable"}</span>;
            })}
          </div>)}
        <Link className="inline-flex items-center gap-1 text-xs font-semibold text-brand" to="/predictions">View models <ArrowUpRight size={14} aria-hidden="true" /></Link>
      </section>
      {!overview && !error ? (
        <Skeleton label="Loading dashboard data..."/>
      ) : overview ? (
        <>
          <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <MetricCard label="Monitored resources" value={overview.total_monitored_resources} detail="Registered in the application database" icon={Boxes} accent="blue" />
            <MetricCard label="Recorded healthy resources" value={overview.healthy_resources} detail="Status recorded in the database" icon={CheckCircle2} accent="green" />
            <MetricCard label="Active incidents" value={overview.open_incidents} detail="Open or acknowledged incidents" icon={AlertTriangle} accent="amber" />
            <MetricCard label="Recent deployments" value={overview.recent_deployments} detail="Database records from the last 7 days" icon={Rocket} accent="red" />
          </section>

          <section className="grid gap-4 xl:grid-cols-2">
            <HostMetricChart
              metric="cpu"
              provider={hostMetrics?.job}
              samples={hostMetrics?.samples ?? []}
              status={hostMetricStatus}
              error={hostMetricsError}
              lastUpdated={hostMetrics?.queried_at ?? null}
            />
            <HostMetricChart
              metric="memory"
              provider={hostMetrics?.job}
              samples={hostMetrics?.samples ?? []}
              status={hostMetricStatus}
              error={hostMetricsError}
              lastUpdated={hostMetrics?.queried_at ?? null}
            />
          </section>

          <section className="grid gap-4 xl:grid-cols-[1.05fr_0.95fr]">
            <HealthOverview
              healthy={overview.healthy_resources}
              warning={overview.warning_resources}
              critical={overview.critical_resources}
              unknown={Math.max(
                0,
                overview.total_monitored_resources -
                  overview.healthy_resources -
                  overview.warning_resources -
                  overview.critical_resources,
              )}
            />
            <div className="panel p-5">
              <div className="flex items-center justify-between">
                <div>
                  <h3 className="text-sm font-semibold text-ink">Recent activity</h3>
                  <p className="mt-1 text-xs text-slate-400">Latest recorded platform events</p>
                </div>
                <Clock3 size={17} className="text-slate-400" />
              </div>
              {overview.recent_activity.length === 0 ? (
                <EmptyList message="No platform activity recorded yet." />
              ) : (
                <div className="mt-4 divide-y divide-slate-100">
                  {overview.recent_activity.map((activity, index) => (
                    <div key={`${activity.action}-${activity.created_at}-${index}`} className="flex items-center gap-3 py-3 first:pt-1">
                      <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-blue-50 text-blue-600"><Activity size={15} /></span>
                      <div className="min-w-0 flex-1">
                        <p className="truncate text-xs font-medium capitalize text-slate-700">{activity.action.replaceAll("_", " ")}</p>
                        <p className="mt-0.5 text-[10px] capitalize text-slate-400">{activity.resource_type}</p>
                      </div>
                      <time className="whitespace-nowrap text-[10px] text-slate-400">{new Date(activity.created_at).toLocaleString()}</time>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </section>

          <section className="grid gap-4 md:grid-cols-2">
            <RecentIncidents incidents={incidents} />
            <RecentDeployments deployments={deployments} />
          </section>
          <div className="flex items-center gap-2 rounded-lg border border-slate-200 bg-white px-4 py-3 text-xs text-slate-500">
            <span className="rounded bg-slate-100 p-1 text-slate-500"><ArrowUpRight size={13} /></span>
            Summary cards reflect database records. Trend charts show live host CPU and physical memory usage.
          </div>
        </>
      ) : null}
    </div>
  );
}

function EmptyList({ message }: { message: string }) {
  return <p className="py-12 text-center text-xs text-slate-400">{message}</p>;
}

function RecentIncidents({ incidents }: { incidents: IncidentRecord[] }) {
  return (
    <section className="panel p-5">
      <div className="flex items-center justify-between">
        <h3 className="text-sm font-semibold text-ink">Recent incidents</h3>
        <Link to="/incidents" className="text-[11px] font-medium text-brand hover:text-blue-700">View all</Link>
      </div>
      {incidents.length === 0 ? (
        <p className="flex min-h-[115px] items-center justify-center text-center text-xs text-slate-400">No incident records in the database.</p>
      ) : (
        <div className="mt-3 divide-y divide-slate-100">
          {incidents.map((incident) => (
            <div key={incident.id} className="flex items-center gap-3 py-3">
              <span className={`h-2 w-2 shrink-0 rounded-full ${incident.severity === "critical" || incident.severity === "high" ? "bg-rose-500" : incident.severity === "medium" ? "bg-amber-500" : "bg-blue-400"}`} />
              <div className="min-w-0 flex-1">
                <p className="truncate text-xs font-medium text-slate-700">{incident.title}</p>
                <p className="mt-0.5 text-[10px] capitalize text-slate-400">{incident.severity} · {incident.status}</p>
              </div>
              <time className="whitespace-nowrap text-[10px] text-slate-400">{new Date(incident.detected_at).toLocaleDateString()}</time>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}

function RecentDeployments({ deployments }: { deployments: DeploymentRecord[] }) {
  return (
    <section className="panel p-5">
      <div className="flex items-center justify-between">
        <h3 className="text-sm font-semibold text-ink">Recent deployments</h3>
        <Link to="/deployments" className="text-[11px] font-medium text-brand hover:text-blue-700">View all</Link>
      </div>
      {deployments.length === 0 ? (
        <p className="flex min-h-[115px] items-center justify-center text-center text-xs text-slate-400">No deployment records in the database.</p>
      ) : (
        <div className="mt-3 divide-y divide-slate-100">
          {deployments.map((deployment) => (
            <div key={deployment.id} className="flex items-center gap-3 py-3">
              <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-indigo-50 text-indigo-600"><Rocket size={15} /></span>
              <div className="min-w-0 flex-1">
                <p className="truncate text-xs font-medium text-slate-700">Version {deployment.version}</p>
                <p className="mt-0.5 text-[10px] capitalize text-slate-400">{deployment.environment} · {deployment.status}</p>
              </div>
              <time className="whitespace-nowrap text-[10px] text-slate-400">{new Date(deployment.created_at).toLocaleDateString()}</time>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
