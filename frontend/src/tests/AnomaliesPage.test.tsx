// @vitest-environment jsdom
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import AnomaliesPage from "../pages/AnomaliesPage";
import { detectResourceAnomalies, listAnomalies, listMonitoringResources } from "../services/monitoring";

const auth = vi.hoisted(() => ({role: "devops_engineer"}));
vi.mock("../context/AuthContext", () => ({useAuth: () => ({user: auth})}));

vi.mock("../services/monitoring", () => ({
  detectResourceAnomalies: vi.fn(), listAnomalies: vi.fn(), listMonitoringResources: vi.fn(),
}));
afterEach(() => { cleanup(); auth.role = "devops_engineer"; vi.resetAllMocks(); });
const resource = { id: "resource-1", project_id: "project-1", resource_name: "minishop:runtime",
  resource_type: "docker_container", prometheus_job: "docker-containers", environment: "local",
  status: "unknown" as const, created_at: "2026-11-23T12:00:00Z" };
const anomaly = { id: "anomaly-1", resource_id: resource.id, resource: resource.resource_name,
  incident_id: "incident-1", detected_at: "2026-11-23T12:00:00Z", anomaly_score: 0.125,
  detected_features: { cpu_cores: 2, memory_bytes: 1024 }, severity: "critical",
  status: "detected", created_at: "2026-11-23T12:00:00Z" };

it("loads persisted score, resource, timestamp, evidence and incident", async () => {
  vi.mocked(listMonitoringResources).mockResolvedValue([resource]);
  vi.mocked(listAnomalies).mockResolvedValue([anomaly]);
  render(<AnomaliesPage />);
  expect(await screen.findByText("Score 0.12500 (not probability)")).toBeTruthy();
  expect(screen.getByText(/Incident incident-1/).textContent).toContain(new Date(anomaly.detected_at).toLocaleString());
  expect(screen.getByText(/Observed features: cpu_cores=2/)).toBeTruthy();
  expect(screen.getByText("Unusual activity detected — MiniShop")).toBeTruthy();
  expect(screen.getByText(/2.0000 cores/)).toBeTruthy();
  expect(screen.getByText(/Resource ID: resource-1/)).toBeTruthy();
  expect(detectResourceAnomalies).not.toHaveBeenCalled();
});

it("shows empty state and disables inference without a resource", async () => {
  vi.mocked(listMonitoringResources).mockResolvedValue([]);
  vi.mocked(listAnomalies).mockResolvedValue([]);
  render(<AnomaliesPage />);
  await screen.findByText("No anomaly observations are recorded.");
  expect((screen.getByRole("button", { name: "Run detection" }) as HTMLButtonElement).disabled).toBe(true);
});

it("runs selected resource and refreshes persisted results after success", async () => {
  vi.mocked(listMonitoringResources).mockResolvedValue([resource]);
  vi.mocked(listAnomalies).mockResolvedValueOnce([]).mockResolvedValue([anomaly]);
  vi.mocked(detectResourceAnomalies).mockResolvedValue({ resource_id: resource.id,
    prometheus_job: "docker-containers", sample_count: 40, lookback_minutes: 60,
    anomaly_count: 1, incidents_created: 1, anomalies: [anomaly] });
  render(<AnomaliesPage />);
  await screen.findByText("No anomaly observations are recorded.");
  await userEvent.click(screen.getByRole("button", { name: "Run detection" }));
  await screen.findByText("Detection run completed");
  expect(detectResourceAnomalies).toHaveBeenCalledWith(resource.id);
  await waitFor(() => expect(listAnomalies).toHaveBeenCalledTimes(2));
  expect(await screen.findByText("Score 0.12500 (not probability)")).toBeTruthy();
});

it("reports API failure and preserves history without claiming a completed run", async () => {
  vi.mocked(listMonitoringResources).mockResolvedValue([resource]);
  vi.mocked(listAnomalies).mockResolvedValue([anomaly]);
  vi.mocked(detectResourceAnomalies).mockRejectedValue(new Error("unavailable"));
  render(<AnomaliesPage />);
  await screen.findByText("Score 0.12500 (not probability)");
  await userEvent.click(screen.getByRole("button", { name: "Run detection" }));
  expect(await screen.findByRole("alert")).toBeTruthy();
  expect(screen.queryByText("Detection run completed")).toBeNull();
  expect(screen.getByText("Score 0.12500 (not probability)")).toBeTruthy();
});

it("reports initial loading failure", async () => {
  vi.mocked(listMonitoringResources).mockRejectedValue(new Error("offline"));
  vi.mocked(listAnomalies).mockResolvedValue([]);
  render(<AnomaliesPage />);
  expect(await screen.findByRole("alert")).toBeTruthy();
  expect(detectResourceAnomalies).not.toHaveBeenCalled();
});

it("keeps the evidence visible and detection disabled for viewers", async () => {
  auth.role = "viewer";
  vi.mocked(listMonitoringResources).mockResolvedValue([resource]);
  vi.mocked(listAnomalies).mockResolvedValue([anomaly]);
  render(<AnomaliesPage/>);
  await screen.findByText("critical");
  const button = screen.getByRole("button", {name:"Run detection"}) as HTMLButtonElement;
  expect(button.disabled).toBe(true);
  await userEvent.click(button);
  expect(detectResourceAnomalies).not.toHaveBeenCalled();
});
