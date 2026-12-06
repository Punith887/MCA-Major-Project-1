// @vitest-environment jsdom
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import ContainerMonitoring from "../components/ContainerMonitoring";
import { getContainerMetrics, registerContainerResource } from "../services/monitoring";

vi.mock("../services/monitoring", () => ({ getContainerMetrics: vi.fn(), registerContainerResource: vi.fn() }));
vi.mock("recharts", () => ({
  ResponsiveContainer: () => <div>Chart</div>, LineChart: () => null,
  CartesianGrid: () => null, XAxis: () => null, YAxis: () => null, Tooltip: () => null, Line: () => null,
}));
afterEach(() => { cleanup(); vi.resetAllMocks(); });

it("shows real units and registers the selected runtime with the project", async () => {
  vi.mocked(getContainerMetrics).mockResolvedValue([{
    service: "backend", container_id: "a".repeat(64), sampled_at: "2026-11-19T10:00:00Z",
    cpu_percent: 150, memory_working_set_bytes: 1048576, memory_usage_bytes: 2097152, memory_limit_bytes: 4194304,
  }]);
  vi.mocked(registerContainerResource).mockResolvedValue({} as never);
  const refresh = vi.fn().mockResolvedValue(undefined);
  render(<MemoryRouter><ContainerMonitoring projectId="project-1" onRegistered={refresh} /></MemoryRouter>);
  await screen.findByText(/CPU: 150.00%/);
  expect(screen.getByRole("option", {name: "minishop"})).toBeTruthy();
  expect(screen.getByText(/RAM: 1.00 MiB/)).toBeTruthy();
  await userEvent.click(screen.getByRole("button", { name: "Register selected container" }));
  await waitFor(() => expect(registerContainerResource).toHaveBeenCalledWith("project-1", "backend", "a".repeat(64)));
  expect(refresh).toHaveBeenCalled();
  expect(screen.getByRole("link", { name: "View linked incidents" }).getAttribute("href")).toBe("/incidents");
});

it("shows unavailable without fabricated zero measurements", async () => {
  vi.mocked(getContainerMetrics).mockRejectedValue(new Error("offline"));
  render(<MemoryRouter><ContainerMonitoring projectId="" onRegistered={async () => {}} /></MemoryRouter>);
  expect(await screen.findByRole("alert")).toBeTruthy();
  expect(screen.queryByText(/CPU: 0/)).toBeNull();
});

it("shows warm-up explicitly and prevents registration without a project", async () => {
  vi.mocked(getContainerMetrics).mockResolvedValue([{
    service: "backend", container_id: "a".repeat(64), sampled_at: "2026-11-19T10:00:00Z",
    cpu_percent: null, memory_working_set_bytes: 1048576, memory_usage_bytes: 2097152, memory_limit_bytes: 4194304,
  }]);
  render(<MemoryRouter><ContainerMonitoring projectId="" onRegistered={async () => {}} /></MemoryRouter>);
  await screen.findByText(/Warming up/);
  expect((screen.getByRole("button") as HTMLButtonElement).disabled).toBe(true);
});


it("reports missing optional telemetry as unknown rather than healthy", async () => {
  vi.mocked(getContainerMetrics).mockResolvedValue([]);
  render(<MemoryRouter><ContainerMonitoring projectId="" onRegistered={async () => {}} /></MemoryRouter>);
  expect(await screen.findByText(/Application health is unknown/)).toBeTruthy();
  expect(screen.queryByText(/CPU: 0/)).toBeNull();
});
