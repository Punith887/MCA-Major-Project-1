// @vitest-environment jsdom

import {
  cleanup,
  render,
  screen,
  waitFor,
} from "@testing-library/react";

import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import AutomaticPredictiveMonitoring from "../components/AutomaticPredictiveMonitoring";

import {
  getAutomaticMonitorStatus,
  configureAutomaticMonitor,
  getPredictiveAlertHistory,
} from "../services/automaticPrediction";

import type {
  AutomaticMonitorStatus,
  PredictiveAlertHistory,
} from "../types/automaticPrediction";

vi.mock("../services/automaticPrediction", () => ({
  getAutomaticMonitorStatus: vi.fn(),
  configureAutomaticMonitor: vi.fn(),
  getPredictiveAlertHistory: vi.fn(),
}));

const paused: AutomaticMonitorStatus = {
  resource_id: "test-resource",
  enabled: false,
  scheduler_available: true,
  interval_seconds: 300,
  status: "pause_unverified",
  last_run: null,
};

const active: AutomaticMonitorStatus = {
  ...paused,
  enabled: true,
  status: "active",
  last_run: {
    finished_at: 1795773600,
    successful: true,
  },
};

const empty: PredictiveAlertHistory = {
  resource_id: "test-resource",
  limit: 10,
  offset: 0,
  has_more: false,
  items: [],
};

const populated: PredictiveAlertHistory = {
  ...empty,
  items: [{
    id: "alert-1",
    metric: "cpu",
    severity: "high",
    current_value: 65,
    predicted_value: 85,
    threshold: 80,
    horizon_minutes: 15,
    predicted_at: "2026-11-27T10:15:00Z",
    detected_at: "2026-11-27T10:00:00Z",
  }],
};

beforeEach(() => {
  vi.mocked(getAutomaticMonitorStatus)
    .mockResolvedValue(paused);

  vi.mocked(getPredictiveAlertHistory)
    .mockResolvedValue(empty);
});

afterEach(() => {
  cleanup();
  vi.resetAllMocks();
});

it("displays an unverified pause and forecast interval", async () => {
  render(<AutomaticPredictiveMonitoring />);

  expect(await screen.findByText("pause_unverified")).toBeTruthy();
  expect(screen.getByText("5 minutes")).toBeTruthy();
  expect(screen.getByText("Not started")).toBeTruthy();
});

it("enables monitoring", async () => {
  const user = userEvent.setup();

  vi.mocked(getAutomaticMonitorStatus)
    .mockResolvedValueOnce(paused)
    .mockResolvedValue(active);

  vi.mocked(configureAutomaticMonitor)
    .mockResolvedValue(active);

  render(<AutomaticPredictiveMonitoring />);

  await user.click(await screen.findByRole("button", {
    name: "Enable monitoring",
  }));

  expect(configureAutomaticMonitor)
    .toHaveBeenCalledWith({ enabled: true, resource_id: "test-resource" });

  expect(await screen.findByRole("button", {
    name: "Disable saved preference",
  })).toBeTruthy();
});

it("pauses monitoring", async () => {
  const user = userEvent.setup();

  vi.mocked(getAutomaticMonitorStatus)
    .mockResolvedValueOnce(active)
    .mockResolvedValue(paused);

  vi.mocked(configureAutomaticMonitor)
    .mockResolvedValue(paused);

  render(<AutomaticPredictiveMonitoring />);

  await user.click(await screen.findByRole("button", {
    name: "Disable saved preference",
  }));

  expect(configureAutomaticMonitor)
    .toHaveBeenCalledWith({ enabled: false, resource_id: "test-resource" });

  expect(await screen.findByRole("button", {
    name: "Enable monitoring",
  })).toBeTruthy();
});

it("blocks enabling an unavailable scheduler", async () => {
  vi.mocked(getAutomaticMonitorStatus)
    .mockResolvedValue({
      ...paused,
      scheduler_available: false,
      status: "unavailable",
    });

  render(<AutomaticPredictiveMonitoring />);

  const button = await screen.findByRole("button", {
    name: "Enable monitoring",
  }) as HTMLButtonElement;

  expect(button.disabled).toBe(true);
});

it("displays empty alert history", async () => {
  render(<AutomaticPredictiveMonitoring />);

  expect(await screen.findByText(
    "No predictive alerts recorded on this page."
  )).toBeTruthy();
});

it("displays persistent predictive alerts", async () => {
  vi.mocked(getPredictiveAlertHistory)
    .mockResolvedValue(populated);

  render(<AutomaticPredictiveMonitoring />);

  expect(await screen.findByText("85.00%")).toBeTruthy();
  expect(screen.getByText("65.00%")).toBeTruthy();
  expect(screen.getByText("CPU")).toBeTruthy();
  expect(screen.getByText("high")).toBeTruthy();
});

it("loads the next alert history page", async () => {
  const user = userEvent.setup();

  vi.mocked(getPredictiveAlertHistory)
    .mockResolvedValueOnce({
      ...populated,
      has_more: true,
    })
    .mockResolvedValue({
      ...empty,
      offset: 10,
    });

  render(<AutomaticPredictiveMonitoring />);

  await user.click(await screen.findByRole("button", {
    name: "Next",
  }));

  await waitFor(() => {
    expect(getPredictiveAlertHistory)
      .toHaveBeenCalledWith(
        10, 10, expect.any(AbortSignal)
      );
  });

  expect(await screen.findByText("Page 2")).toBeTruthy();
});

it("handles monitoring API failure", async () => {
  vi.mocked(getAutomaticMonitorStatus)
    .mockRejectedValue(new Error("offline"));

  render(<AutomaticPredictiveMonitoring />);

  expect(await screen.findByRole("alert")).toBeTruthy();

  expect(screen.queryByRole("button", {
    name: "Enable monitoring",
  })).toBeNull();
});

it("rejects mismatched resource responses", async () => {
  vi.mocked(getPredictiveAlertHistory)
    .mockResolvedValue({
      ...populated,
      resource_id: "different-resource",
    });

  render(<AutomaticPredictiveMonitoring />);

  expect(await screen.findByRole("alert")).toBeTruthy();
  expect(screen.queryByText("85.00%")).toBeNull();
});

it("refreshes monitoring status", async () => {
  const user = userEvent.setup();

  render(<AutomaticPredictiveMonitoring />);

  await screen.findByText("pause_unverified");

  await user.click(screen.getByRole("button", {
    name: "Refresh monitoring",
  }));

  await waitFor(() => {
    expect(getAutomaticMonitorStatus)
      .toHaveBeenCalledTimes(2);
  });
});

it("can disable an old preference without changing the new resource", async () => {
  vi.mocked(getAutomaticMonitorStatus).mockResolvedValue({
    ...paused, scheduler_available:false,
    retired_preferences:[{resource_id:"old-resource",resource_name:"minishop:old-runtime"}],
  });
  vi.mocked(configureAutomaticMonitor).mockResolvedValue(paused);
  render(<AutomaticPredictiveMonitoring />);
  await userEvent.click(await screen.findByRole("button",{name:"Disable old preference"}));
  expect(configureAutomaticMonitor).toHaveBeenCalledWith({enabled:false,resource_id:"old-resource"});
});

it("allows disabling when the scheduler is unavailable without claiming execution paused", async () => {
  vi.mocked(getAutomaticMonitorStatus).mockResolvedValue({...active,scheduler_available:false,status:"unavailable"});
  vi.mocked(configureAutomaticMonitor).mockResolvedValue({...paused,scheduler_available:false});
  render(<AutomaticPredictiveMonitoring />);
  await userEvent.click(await screen.findByRole("button",{name:"Disable saved preference"}));
  expect(configureAutomaticMonitor).toHaveBeenCalledWith({enabled:false,resource_id:"test-resource"});
  expect(screen.queryByText("Automatic monitoring is paused.")).toBeNull();
});
