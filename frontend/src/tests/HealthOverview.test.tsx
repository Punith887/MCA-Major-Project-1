// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { HealthOverview } from "../components/dashboard/HealthOverview";

afterEach(cleanup);

vi.mock("recharts", () => ({
  ResponsiveContainer: () => null, PieChart: () => null, Pie: () => null,
  Cell: () => null, Tooltip: () => null,
}));

it("does not turn unknown resources into healthy resources", () => {
  render(<HealthOverview healthy={0} warning={0} critical={0} unknown={3} />);
  expect(screen.getByText("3 resources")).toBeTruthy();
  expect(screen.getByText("Unknown")).toBeTruthy();
  expect(screen.getByText("3")).toBeTruthy();
  expect(screen.getByText(/not a live health check/)).toBeTruthy();
});

it("does not infer monitoring connectivity from an empty resource list", () => {
  render(<HealthOverview healthy={0} warning={0} critical={0} unknown={0} />);
  expect(screen.getByText("No resources registered")).toBeTruthy();
  expect(screen.queryByText("Monitoring is not connected yet")).toBeNull();
});
