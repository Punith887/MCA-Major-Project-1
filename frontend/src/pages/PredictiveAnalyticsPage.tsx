import { useEffect, useState } from "react";
import AutomaticPredictiveMonitoring from "../components/AutomaticPredictiveMonitoring";
import { hostLabel } from "../types/host";
import { useAuth } from "../context/AuthContext";
import {
  Activity,
  Cpu,
  MemoryStick,
  RefreshCw,
  AlertTriangle,
  TrendingUp,
  TrendingDown,
  Minus,
} from "lucide-react";
import {
  ResponsiveContainer,
  LineChart,
  Line,
  CartesianGrid,
  XAxis,
  YAxis,
  Tooltip,
  Legend,
  BarChart,
  Bar,
} from "recharts";
import { getHostPredictions, getMiniShopPredictions } from "../services/predictions";
import { getPredictionError } from "../services/predictionErrors";
import type {
  PredictionResponse,
  PredictionResource,
  MetricForecast,
  DataQuality,
  PredictiveAlert,
  IntelligentRecommendation,
  PredictionErrorResponse,
  ForecastRisk,
} from "../types/predictions";

const riskStyles: Record<ForecastRisk, string> = {
  normal: "bg-emerald-50 text-emerald-700",
  moderate: "bg-amber-50 text-amber-700",
  high: "bg-orange-50 text-orange-700",
  critical: "bg-rose-50 text-rose-700",
};

function currentRisk(value: number): ForecastRisk {
  if (value >= 90) return "critical";
  if (value >= 80) return "high";
  if (value >= 60) return "moderate";
  return "normal";
}

function RiskBadge({ risk }: { risk: ForecastRisk }) {
  return (
    <span className={`rounded-full px-2.5 py-1 text-xs font-medium capitalize ${riskStyles[risk]}`}>
      {risk}
    </span>
  );
}

function DataQualityPanel({
  quality,
}: {
  quality: DataQuality;
}) {
  const valid = quality.status === "valid";

  return (
    <div className="space-y-3 rounded-lg border border-slate-200 p-3">
      <div className="flex items-center justify-between gap-2">
        <h4 className="text-sm font-semibold text-ink">
          Historical data quality
        </h4>
        <span className={`rounded-full px-2 py-1 text-xs font-medium ${
          valid
            ? "bg-emerald-50 text-emerald-700"
            : "bg-rose-50 text-rose-700"
        }`}>
          {valid ? "Valid data" : "Insufficient data"}
        </span>
      </div>

      <div className="flex justify-between text-xs">
        <span>Completeness</span>
        <span className="font-semibold">
          {quality.completeness_percent.toFixed(1)}%
        </span>
      </div>

      <div className="h-2 rounded-full bg-slate-100">
        <div
          className={`h-2 rounded-full ${
            valid ? "bg-emerald-500" : "bg-rose-500"
          }`}
          style={{ width: `${quality.completeness_percent}%` }}
        />
      </div>

      <div className="grid grid-cols-2 gap-3 text-sm">
        <div>
          <p className="text-xs text-slate-500">Valid samples</p>
          <p className="font-semibold">
            {quality.valid_samples}/{quality.expected_samples}
          </p>
        </div>
        <div>
          <p className="text-xs text-slate-500">Historical duration</p>
          <p className="font-semibold">
            {quality.history_minutes.toFixed(1)} min
          </p>
        </div>
        <div>
          <p className="text-xs text-slate-500">Latest sample age</p>
          <p className="font-semibold">
            {quality.latest_sample_age_seconds === null
              ? "Unavailable"
              : `${quality.latest_sample_age_seconds.toFixed(1)} sec`}
          </p>
        </div>
        <div>
          <p className="text-xs text-slate-500">Maximum historical gap</p>
          <p className="font-semibold">
            {quality.max_gap_seconds === null
              ? "Unavailable"
              : `${quality.max_gap_seconds.toFixed(1)} sec`}
          </p>
        </div>
      </div>

      <p className="text-xs text-slate-500">
        Completeness measures occupied one-minute intervals.
        Data quality does not guarantee forecast accuracy.
      </p>
    </div>
  );
}

export function IntelligentRecommendationsPanel({
  recommendations,
  hostName = "Host",
}: {
  recommendations: IntelligentRecommendation[];
  hostName?: string;
}) {
  return (
    <section className="panel space-y-4 p-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-lg font-semibold">
          Intelligent Recommendations
        </h3>
        <span className="text-sm text-slate-400">
          {recommendations.length} recommendations
        </span>
      </div>

      {recommendations.length === 0 ? (
        <p className="text-sm text-slate-400">
          No predictive alert-based recommendations at this time.
        </p>
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          {recommendations.map((item) => (
            <article
              key={`${item.resource}-${item.metric}`}
              className="space-y-3 rounded-xl border border-slate-700 p-4"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h4 className="font-semibold">{item.title}</h4>

                <span
                  className={`rounded-full px-3 py-1 text-xs font-medium ${
                    item.priority === "urgent"
                      ? "bg-rose-500/15 text-rose-400"
                      : "bg-amber-500/15 text-amber-400"
                  }`}
                >
                  {item.priority === "urgent" ? "Urgent" : "High"}
                </span>
              </div>

              <p className="text-xs text-slate-400">
                {item.resource === "host"
                  ? hostName
                  : "MiniShop Container"}
              </p>

              <p className="text-sm text-slate-300">
                {item.reason}
              </p>

              <div className="space-y-2">
                <p className="text-sm font-medium">
                  Recommended actions
                </p>

                <ol className="list-decimal space-y-2 pl-5 text-sm text-slate-300">
                  {item.actions.map((action, index) => (
                    <li key={index}>{action}</li>
                  ))}
                </ol>
              </div>

              <p className="border-t border-slate-700 pt-3 text-xs text-slate-400">
                Advisory only. Review and approve any infrastructure
                changes manually.
              </p>
            </article>
          ))}
        </div>
      )}

      <p className="text-xs text-slate-400">
        Recommendations are rule-based suggestions derived from
        predictive alerts. No actions are executed automatically.
      </p>
    </section>
  );
}


function PredictiveAlertsPanel({
  alerts,
  hostName,
}: {
  alerts: PredictiveAlert[];
  hostName: string;
}) {
  return (
    <section className="panel space-y-4 p-5">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <AlertTriangle size={20} className="text-amber-600" />
          <h3 className="font-semibold text-ink">
            Predictive Alerts
          </h3>
        </div>
        <span className="text-sm text-slate-500">
          {alerts.length} alerts
        </span>
      </div>

      {alerts.length === 0 && (
        <p className="rounded-lg bg-slate-50 p-4 text-sm text-slate-600">
          No new predictive threshold alerts detected.
          Review current utilization and forecast risks separately.
        </p>
      )}

      {alerts.map((alert) => (
        <article
          key={`${alert.resource}-${alert.metric}`}
          className={`space-y-3 rounded-lg border p-4 ${
            alert.severity === "critical"
              ? "border-rose-200 bg-rose-50"
              : "border-orange-200 bg-orange-50"
          }`}
        >
          <div className="flex items-center justify-between">
            <h4 className="font-semibold text-ink">
              {alert.metric === "cpu" ? "CPU" : "Memory"} utilization alert
            </h4>
            <RiskBadge risk={alert.severity} />
          </div>

          <p className="text-xs text-slate-600">
            {alert.resource === "host"
              ? hostName
              : "MiniShop Container"}
          </p>

          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <div>
              <p className="text-xs text-slate-500">Current</p>
              <p className="text-xl font-semibold">
                {alert.current_value.toFixed(2)}%
              </p>
            </div>
            <div>
              <p className="text-xs text-slate-500">Threshold</p>
              <p className="text-xl font-semibold">
                {alert.threshold}%
              </p>
            </div>
            <div>
              <p className="text-xs text-slate-500">Predicted peak</p>
              <p className="text-xl font-semibold">
                {alert.peak_predicted_value.toFixed(2)}%
              </p>
            </div>
            <div>
              <p className="text-xs text-slate-500">First crossing horizon</p>
              <p className="text-xl font-semibold">
                +{alert.minutes_until_threshold} min
              </p>
            </div>
          </div>

          <div className="h-2 rounded-full bg-white">
            <div
              className={`h-2 rounded-full ${
                alert.severity === "critical"
                  ? "bg-rose-500"
                  : "bg-orange-500"
              }`}
              style={{ width: `${alert.peak_predicted_value}%` }}
            />
          </div>

          <p className="text-sm text-slate-700">
            Estimated utilization of {alert.predicted_value.toFixed(2)}%
            at the +{alert.minutes_until_threshold}-minute forecast horizon.
            Predicted peak: {alert.peak_predicted_value.toFixed(2)}%
            at +{alert.peak_horizon_minutes} minutes.
          </p>

          <p className="text-xs text-slate-600">
            Model: {alert.algorithm}
            {" | "}Historical MAE: {alert.forecast_mae.toFixed(2)} pp
          </p>

          {alert.forecast_warnings.map((warning, index) => (
            <p key={index} className="text-xs text-amber-700">
              {warning}
            </p>
          ))}
        </article>
      ))}

      <p className="text-xs text-slate-500">
        Alerts are generated from the latest requested forecast.
        Severity reflects the predicted peak.
        Forecasts are estimates, not guaranteed future events.
      </p>
    </section>
  );
}


function MetricCard({
  name,
  metric,
}: {
  name: string;
  metric: MetricForecast;
}) {
  const Icon = name === "CPU" ? Cpu : MemoryStick;
  const TrendIcon =
    metric.trend === "increasing"
      ? TrendingUp
      : metric.trend === "decreasing"
        ? TrendingDown
        : Minus;

  return (
    <section className="panel space-y-4 p-5">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <Icon size={20} className="text-brand" />
          <h3 className="font-semibold text-ink">
            {name} utilization
          </h3>
        </div>
        <RiskBadge risk={currentRisk(metric.current_value)} />
      </div>

      <p className="text-3xl font-semibold text-ink">
        {metric.current_value.toFixed(2)}%
      </p>

      <div className="flex items-center gap-2 text-sm text-slate-500">
        <TrendIcon size={16} />
        Historical trend: {metric.trend}
      </div>

      <div className="rounded-full bg-slate-100">
        <div
          className="h-2 rounded-full bg-brand"
          style={{ width: `${metric.current_value}%` }}
        />
      </div>

      <DataQualityPanel quality={metric.data_quality} />

      <div className="border-t border-slate-100 pt-3">
        <p className="text-xs text-slate-500">Selected model</p>
        <p className="mt-1 text-sm font-semibold text-ink">
          {metric.algorithm}
        </p>
      </div>

      <div className="grid grid-cols-3 gap-2 text-sm">
        <div>
          <p className="text-xs text-slate-500">MAE (pp)</p>
          <p className="font-semibold">{metric.validation.mae.toFixed(2)}</p>
        </div>
        <div>
          <p className="text-xs text-slate-500">RMSE (pp)</p>
          <p className="font-semibold">{metric.validation.rmse.toFixed(2)}</p>
        </div>
        <div>
          <p className="text-xs text-slate-500">Samples</p>
          <p className="font-semibold">{metric.sample_count}</p>
        </div>
      </div>
    </section>
  );
}

export default function PredictiveAnalyticsPage() {
  const { user } = useAuth();

  const canManageMonitoring =
    user?.is_active === true &&
    (user.role === "admin" || user.role === "devops_engineer");
  const [resource, setResource] = useState<PredictionResource>("host");
  const [data, setData] = useState<PredictionResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [diagnostics, setDiagnostics] = useState<PredictionErrorResponse | null>(null);
  const [refreshKey, setRefreshKey] = useState(0);
  const hostName = hostLabel(data?.source);

  useEffect(() => {
    const controller = new AbortController();

    setLoading(true);
    setError("");
    setDiagnostics(null);
    setData(null);

    const request = resource === "host"
      ? getHostPredictions(controller.signal)
      : getMiniShopPredictions(controller.signal);

    request
      .then((result) => {
        if (!controller.signal.aborted) setData(result);
      })
      .catch((requestError: unknown) => {
        if (!controller.signal.aborted) {
          const failure = getPredictionError(
            requestError,
            "Infrastructure forecasts could not be loaded.",
          );
          setError(failure.detail);
          setDiagnostics(failure.data_quality ? failure : null);
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });

    return () => controller.abort();
  }, [refreshKey, resource]);

  const chartData = data
    ? [
        {
          time: "Current",
          CPU: data.cpu.current_value,
          Memory: data.memory.current_value,
        },
        ...([5, 15, 30] as const).map((minutes) => ({
          time: `+${minutes} min`,
          CPU: data.cpu.predictions.find(
            (p) => p.minutes === minutes,
          )?.predicted_value,
          Memory: data.memory.predictions.find(
            (p) => p.minutes === minutes,
          )?.predicted_value,
        })),
      ]
    : [];

  const comparisonData = data
    ? [
        {
          metric: "CPU",
          Regression: data.cpu.model_comparison.linear_regression.mae,
          Persistence: data.cpu.model_comparison.persistence_baseline.mae,
        },
        {
          metric: "Memory",
          Regression: data.memory.model_comparison.linear_regression.mae,
          Persistence: data.memory.model_comparison.persistence_baseline.mae,
        },
      ]
    : [];

  return (
    <div className="space-y-6">
      <section className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <p className="text-xs font-medium uppercase tracking-[0.12em] text-brand">
            Intelligent forecasting
          </p>
          <h2 className="mt-1.5 text-2xl font-semibold tracking-tight text-ink">
            Predictive Analytics
          </h2>
          <p className="mt-1 text-sm text-slate-500">
            {resource === "host"
              ? `${hostName} CPU and memory forecasts using real Prometheus observations.`
              : "MiniShop container CPU and working-set memory forecasts using Prometheus observations."}
          </p>
        </div>

        <div className="flex items-center gap-2">
          <label htmlFor="prediction-resource" className="text-sm font-medium">
            Resource
          </label>
          <select
            id="prediction-resource"
            value={resource}
            onChange={(event) => {
              const next = event.target.value;
              if (next !== "host" && next !== "minishop") return;
              if (next === resource) return;
              setData(null);
              setError("");
    setDiagnostics(null);
              setLoading(true);
              setResource(next);
            }}
            className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm"
          >
            <option value="host">{hostName}</option>
            <option value="minishop">MiniShop Container</option>
          </select>
        </div>

        <button
          type="button"
          disabled={loading}
          onClick={() => setRefreshKey((value) => value + 1)}
          className="inline-flex items-center gap-2 rounded-lg bg-brand px-4 py-2 text-sm font-medium text-white disabled:opacity-50"
        >
          <RefreshCw size={16} className={loading ? "animate-spin" : ""} />
          Refresh forecasts
        </button>
      </section>

      {resource === "minishop" && canManageMonitoring && (
        <AutomaticPredictiveMonitoring key={user?.id} />
      )}

      {loading && (
        <div role="status" className="panel flex h-36 items-center justify-center text-sm text-slate-500">
          Analyzing historical infrastructure metrics...
        </div>
      )}

      {error && (
        <div role="alert" className="rounded-lg border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700">
          <p>{error}</p>
          {diagnostics?.data_quality && (
            <div className="mt-4 space-y-3">
              <p className="font-semibold">
                {diagnostics.metric === "cpu"
                  ? "CPU prediction unavailable"
                  : diagnostics.metric === "memory"
                    ? "Memory prediction unavailable"
                    : "Prediction unavailable"}
              </p>
              <div className="rounded-lg bg-white p-2 text-slate-700">
                <DataQualityPanel quality={diagnostics.data_quality} />
              </div>
            </div>
          )}
        </div>
      )}

      {data && (
        <>
          <p className="text-xs text-slate-500">
            Generated: {new Date(data.generated_at).toLocaleString()}
            {" | "}Source: {data.source}
            {" | "}History: {data.lookback_minutes} minutes
            {" | "}{data.source !== "minishop"
              ? `${hostName} telemetry`
              : "MiniShop container telemetry"}
          </p>

          {data.source === "minishop" && (
            <section className="panel grid gap-3 p-4 sm:grid-cols-2">
              <div>
                <p className="text-xs text-slate-500">
                  CPU capacity assumption
                </p>
                <p className="font-semibold text-ink">
                  {data.cpu_capacity_cores} cores
                </p>
              </div>
              <div>
                <p className="text-xs text-slate-500">
                  Container memory limit
                </p>
                <p className="font-semibold text-ink">
                  {data.memory_limit_bytes / (1024 * 1024)} MiB
                </p>
                <p className="text-xs text-slate-500">
                  Utilization uses working-set memory.
                </p>
              </div>
            </section>
          )}

          <PredictiveAlertsPanel alerts={data.alerts} hostName={hostName} />
          <IntelligentRecommendationsPanel recommendations={data.recommendations} hostName={hostName} />

          <div className="grid gap-4 xl:grid-cols-2">
            <MetricCard name="CPU" metric={data.cpu} />
            <MetricCard name="Memory" metric={data.memory} />
          </div>

          <section className="panel p-5">
            <div className="mb-5 flex items-center gap-2">
              <Activity size={18} className="text-brand" />
              <h3 className="font-semibold text-ink">
                Resource utilization forecast
              </h3>
            </div>

            <div className="h-72 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={chartData}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="time" />
                  <YAxis domain={[0, 100]} unit="%" />
                  <Tooltip cursor={{ stroke: "var(--quiet)", strokeDasharray: "4 4" }} />
                  <Legend />
                  <Line
                    type="linear"
                    dataKey="CPU"
                    stroke="#2563eb"
                    strokeWidth={2}
                    strokeDasharray="5 4"
                    isAnimationActive={false}
                  />
                  <Line
                    type="linear"
                    dataKey="Memory"
                    stroke="#f59e0b"
                    strokeWidth={2}
                    strokeDasharray="5 4"
                    isAnimationActive={false}
                  />
                </LineChart>
              </ResponsiveContainer>
            </div>

            <p className="mt-3 text-xs text-slate-500">
              Current values are historical observations.
              Dashed lines represent forecast estimates.
            </p>
          </section>

          <section className="panel overflow-x-auto p-5">
            <h3 className="mb-4 font-semibold text-ink">
              Forecast timeline
            </h3>

            <table className="w-full text-left text-sm">
              <thead className="border-b text-xs text-slate-500">
                <tr>
                  <th className="py-3">Horizon</th>
                  <th>CPU</th>
                  <th>CPU risk</th>
                  <th>Memory</th>
                  <th>Memory risk</th>
                </tr>
              </thead>
              <tbody>
                {([5, 15, 30] as const).map((minutes) => {
                  const cpu = data.cpu.predictions.find(
                    (p) => p.minutes === minutes,
                  );
                  const memory = data.memory.predictions.find(
                    (p) => p.minutes === minutes,
                  );

                  if (!cpu || !memory) return null;

                  return (
                    <tr key={minutes} className="border-b border-slate-100">
                      <td className="py-4">{minutes} min</td>
                      <td>{cpu.predicted_value.toFixed(2)}%</td>
                      <td><RiskBadge risk={cpu.risk} /></td>
                      <td>{memory.predicted_value.toFixed(2)}%</td>
                      <td><RiskBadge risk={memory.risk} /></td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </section>

          <section className="panel space-y-3 p-5">
            <div className="flex items-center gap-2">
              <AlertTriangle size={18} className="text-amber-600" />
              <h3 className="font-semibold text-ink">
                Predictive risk and reliability
              </h3>
            </div>

            {([
              ["CPU", data.cpu],
              ["Memory", data.memory],
            ] as const).map(([name, metric]) => (
              <div key={name} className="rounded-lg border border-slate-200 p-3">
                <p className="text-sm font-semibold">{name}</p>

                {metric.predictions.some(
                  (p) => p.risk === "high" || p.risk === "critical",
                ) ? (
                  <p className="mt-1 text-sm text-orange-700">
                    High or critical utilization is forecast.
                    Review resource consumption.
                  </p>
                ) : (
                  <p className="mt-1 text-sm text-slate-600">
                    No high or critical forecast threshold detected.
                  </p>
                )}

                {metric.warnings.map((warning) => (
                  <p key={warning} className="mt-1 text-xs text-amber-700">
                    {warning}
                  </p>
                ))}
              </div>
            ))}
          </section>

          <section className="panel p-5">
            <h3 className="mb-4 font-semibold text-ink">
              Historical model comparison
            </h3>

            <div className="h-64 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={comparisonData}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="metric" />
                  <YAxis />
                  <Tooltip cursor={{ stroke: "var(--quiet)", strokeDasharray: "4 4" }} />
                  <Legend />
                  <Bar
                    dataKey="Regression"
                    fill="#2563eb"
                    isAnimationActive={false}
                  />
                  <Bar
                    dataKey="Persistence"
                    fill="#64748b"
                    isAnimationActive={false}
                  />
                </BarChart>
              </ResponsiveContainer>
            </div>

            <p className="mt-3 text-xs text-slate-500">
              Historical MAE in percentage points. Lower is better.
            </p>

            <div className="mt-4 overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b text-slate-500">
                  <tr>
                    <th className="py-2">Metric</th>
                    <th>Model</th>
                    <th>MAE (pp)</th>
                    <th>RMSE (pp)</th>
                  </tr>
                </thead>
                <tbody>
                  {([
                    ["CPU", data.cpu],
                    ["Memory", data.memory],
                  ] as const).flatMap(([name, metric]) =>
                    ([
                      ["Linear Regression", metric.model_comparison.linear_regression],
                      ["Persistence Baseline", metric.model_comparison.persistence_baseline],
                    ] as const).map(([model, errors]) => (
                      <tr key={`${name}-${model}`} className="border-b border-slate-100">
                        <td className="py-3">{name}</td>
                        <td>{model}</td>
                        <td>{errors.mae.toFixed(2)}</td>
                        <td>{errors.rmse.toFixed(2)}</td>
                      </tr>
                    )),
                  )}
                </tbody>
              </table>
            </div>
          </section>

          <section className="panel p-5">
            <h3 className="mb-3 font-semibold text-ink">
              Forecast limitations
            </h3>
            <ul className="list-disc space-y-2 pl-5 text-xs leading-5 text-slate-500">
              {data.limitations.map((limitation) => (
                <li key={limitation}>{limitation}</li>
              ))}
            </ul>
          </section>
        </>
      )}
    </div>
  );
}








