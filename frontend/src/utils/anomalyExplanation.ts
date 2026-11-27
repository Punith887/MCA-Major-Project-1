import type { AnomalyRecord } from "../services/monitoring";

function formatMetric(value: unknown, divisor: number, digits: number, unit: string): string {
  if (typeof value !== "number" || !Number.isFinite(value) || value < 0) return "Not recorded";
  const converted = value / divisor;
  const minimum = 10 ** -digits;
  return converted > 0 && converted < minimum
    ? `<${minimum} ${unit}`
    : `${converted.toFixed(digits)} ${unit}`;
}

/** Describe recorded evidence only; the API supplies no baseline or feature attribution. */
export function explainAnomaly(anomaly: Pick<AnomalyRecord, "resource" | "detected_features" | "incident_id">) {
  return {
    title: `Unusual activity detected — ${anomaly.resource.startsWith("minishop:") ? "MiniShop" : anomaly.resource}`,
    whatHappened: "The ML model flagged this recorded observation as unusual.",
    whyUnusual: "Its combination of metrics differs from patterns in the analyzed monitoring data. No baseline comparison or specific cause is available in this record.",
    cpu: formatMetric(anomaly.detected_features.cpu_cores, 1, 4, "cores"),
    memory: formatMetric(anomaly.detected_features.memory_bytes, 1024 ** 2, 1, "MiB"),
    action: "Review CPU and memory trends around the detection time"
      + (anomaly.incident_id ? " and inspect the linked incident." : ". No incident is linked to this record."),
  };
}
