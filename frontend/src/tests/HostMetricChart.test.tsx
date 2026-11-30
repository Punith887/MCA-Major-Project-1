// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { HostMetricChart } from "../components/dashboard/DemoMetricChart";
import type { HostMetricsProvider } from "../types/host";

afterEach(cleanup);

it.each([
  ["windows-exporter", "WINDOWS HOST", "Windows Exporter"],
  ["node-exporter", "LINUX HOST", "Node Exporter"],
] as const)("labels %s from the API provider", (provider: HostMetricsProvider, badge, exporter) => {
  render(<HostMetricChart provider={provider} metric="cpu" samples={[]}
    status="ready" error={null} lastUpdated={null} />);
  expect(screen.getByText(badge)).toBeTruthy();
  expect(screen.getByText(`Live ${exporter} telemetry`)).toBeTruthy();
});

it("does not guess a platform before receiving telemetry", () => {
  render(<HostMetricChart metric="memory" samples={[]} status="loading"
    error={null} lastUpdated={null} />);
  expect(screen.getByText("HOST")).toBeTruthy();
  expect(screen.queryByText("WINDOWS HOST")).toBeNull();
  expect(screen.queryByText("LINUX HOST")).toBeNull();
});
