export type HostMetricsProvider = "windows-exporter" | "node-exporter";

export function hostLabel(provider?: string): string {
  if (provider === "windows-exporter") return "Windows Host";
  if (provider === "node-exporter") return "Linux Host";
  return "Host";
}

export function exporterLabel(provider?: HostMetricsProvider): string {
  if (provider === "windows-exporter") return "Windows Exporter";
  if (provider === "node-exporter") return "Node Exporter";
  return "host";
}
