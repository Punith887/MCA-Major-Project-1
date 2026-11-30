// @vitest-environment jsdom
import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import PredictiveAnalyticsPage from "../pages/PredictiveAnalyticsPage";
import { getHostPredictions, getMiniShopPredictions } from "../services/predictions";
import type {
  HostPredictionResponse,
  MiniShopPredictionResponse,
  MetricForecast,
  PredictiveAlert,
} from "../types/predictions";

vi.mock("../services/predictions", () => ({
  getHostPredictions: vi.fn(),
  getMiniShopPredictions: vi.fn(),
}));

vi.mock("recharts", () => ({
  ResponsiveContainer: () => <div>Chart</div>,
  LineChart: () => null,
  Line: () => null,
  CartesianGrid: () => null,
  XAxis: () => null,
  YAxis: () => null,
  Tooltip: () => null,
  Legend: () => null,
  BarChart: () => null,
  Bar: () => null,
}));

afterEach(() => {
  cleanup();
  vi.resetAllMocks();
});

function makeMetric(
  current: number,
  predicted: number,
): MetricForecast {
  return {
    data_quality: {
      valid_samples: 60,
      expected_samples: 60,
      completeness_percent: 100,
      history_minutes: 59,
      latest_sample_age_seconds: 0,
      max_gap_seconds: 60,
      status: "valid",
    },
    algorithm: "Linear Regression",
    warnings: [],
    model_comparison: {
      linear_regression: { mae: 1.2, rmse: 1.5 },
      persistence_baseline: { mae: 3.2, rmse: 4.1 },
    },
    sample_count: 60,
    latest_sample_at: "2026-11-26T10:00:00Z",
    current_value: current,
    trend: "increasing",
    slope_per_minute: 0.2,
    validation: {
      mae: 1.2,
      rmse: 1.5,
      test_samples: 12,
    },
    predictions: ([5, 15, 30] as const).map((minutes) => ({
      minutes,
      timestamp: new Date(
        Date.parse("2026-11-26T10:00:00Z") + minutes * 60000,
      ).toISOString(),
      predicted_value: predicted,
      risk: predicted >= 90
        ? "critical"
        : predicted >= 80
          ? "high"
          : predicted >= 60
            ? "moderate"
            : "normal",
      clipped: false,
    })),
  };
}

function makeResponse(): HostPredictionResponse {
  return {
    source: "windows-exporter",
    generated_at: "2026-11-26T10:00:00Z",
    lookback_minutes: 60,
    step_seconds: 60,
    cpu: makeMetric(25, 35),
    memory: makeMetric(75, 85),
    alerts: [],
    recommendations: [],
    limitations: [
      "Forecasts are estimates, not guaranteed future values.",
    ],
  };
}

it("uses Linux response labels in forecasts, alerts and recommendations", async () => {
  const response = makeResponse();
  response.source = "node-exporter";
  response.alerts = [makeAlert()];
  response.recommendations = [makeRecommendation()];
  vi.mocked(getHostPredictions).mockResolvedValue(response);
  render(<PredictiveAnalyticsPage />);
  await screen.findByText("25.00%");
  expect(screen.getAllByText("Linux Host")).toHaveLength(3);
  expect(screen.queryByText("Windows Host")).toBeNull();
  expect(screen.getByText(/Linux Host telemetry/)).toBeTruthy();
});

it("displays CPU and memory forecasts with model results", async () => {
  vi.mocked(getHostPredictions).mockResolvedValue(makeResponse());

  render(<PredictiveAnalyticsPage />);

  expect(await screen.findByText("25.00%")).toBeTruthy();
  expect(screen.getByText("75.00%")).toBeTruthy();
  expect(screen.getByText("5 min")).toBeTruthy();
  expect(screen.getByText("15 min")).toBeTruthy();
  expect(screen.getByText("30 min")).toBeTruthy();
  expect(screen.getAllByText("35.00%")).toHaveLength(3);
  expect(screen.getAllByText("85.00%")).toHaveLength(3);
  expect(screen.getAllByText("Linear Regression")).toHaveLength(4);
  expect(screen.getAllByText("high")).toHaveLength(3);
  expect(screen.getByText("Historical model comparison")).toBeTruthy();
  expect(screen.getByText("Forecasts are estimates, not guaranteed future values.")).toBeTruthy();
});

it("displays loading while forecasts are pending", () => {
  vi.mocked(getHostPredictions).mockImplementation(
    () => new Promise(() => {}),
  );

  render(<PredictiveAnalyticsPage />);

  expect(screen.getByRole("status").textContent).toContain(
    "Analyzing historical infrastructure metrics",
  );

  expect(
    (screen.getByRole("button", {
      name: "Refresh forecasts",
    }) as HTMLButtonElement).disabled,
  ).toBe(true);
});

it("shows an error without fabricated measurements", async () => {
  vi.mocked(getHostPredictions).mockRejectedValue(
    new Error("offline"),
  );

  render(<PredictiveAnalyticsPage />);

  expect((await screen.findByRole("alert")).textContent).toContain(
    "Infrastructure forecasts could not be loaded.",
  );

  expect(screen.queryByText("0.00%")).toBeNull();
  expect(screen.queryByText("Forecast timeline")).toBeNull();
});

it("displays insufficient historical data errors", async () => {
  vi.mocked(getHostPredictions).mockRejectedValue({
    isAxiosError: true,
    response: {
      status: 503,
      data: {
        detail: "At least 30 valid historical samples are required.",
      },
    },
  });

  render(<PredictiveAnalyticsPage />);

  expect((await screen.findByRole("alert")).textContent).toContain(
    "At least 30 valid historical samples are required.",
  );
});

it("refreshes forecasts with updated observations", async () => {
  const updated = makeResponse();
  updated.cpu.current_value = 42;

  vi.mocked(getHostPredictions)
    .mockResolvedValueOnce(makeResponse())
    .mockResolvedValueOnce(updated);

  render(<PredictiveAnalyticsPage />);

  await screen.findByText("25.00%");

  await userEvent.click(
    screen.getByRole("button", { name: "Refresh forecasts" }),
  );

  expect(await screen.findByText("42.00%")).toBeTruthy();
  expect(screen.queryByText("25.00%")).toBeNull();

  await waitFor(() =>
    expect(getHostPredictions).toHaveBeenCalledTimes(2),
  );
});

it("cancels pending requests when leaving the page", () => {
  vi.mocked(getHostPredictions).mockImplementation(
    () => new Promise(() => {}),
  );

  const { unmount } = render(<PredictiveAnalyticsPage />);
  const signal = vi.mocked(getHostPredictions).mock.calls[0]?.[0];

  expect(signal?.aborted).toBe(false);

  unmount();

  expect(signal?.aborted).toBe(true);
});


function makeMiniShopResponse(): MiniShopPredictionResponse {
  return {
    ...makeResponse(),
    source: "minishop",
    container_id: "a".repeat(64),
    cpu_capacity_cores: 0.5,
    memory_limit_bytes: 268435456,
    cpu: makeMetric(12, 18),
    memory: makeMetric(22, 28),
  };
}

it("switches between host and MiniShop forecasts", async () => {
  vi.mocked(getHostPredictions).mockResolvedValue(makeResponse());
  vi.mocked(getMiniShopPredictions).mockResolvedValue(
    makeMiniShopResponse(),
  );

  render(<PredictiveAnalyticsPage />);

  await screen.findByText("25.00%");
  expect(getMiniShopPredictions).not.toHaveBeenCalled();

  const selector = screen.getByRole("combobox", {
    name: "Resource",
  });

  await userEvent.selectOptions(selector, "minishop");

  expect(await screen.findByText("12.00%")).toBeTruthy();
  expect(screen.getByText("22.00%")).toBeTruthy();
  expect(screen.queryByText("25.00%")).toBeNull();
  expect(screen.getByText("0.5 cores")).toBeTruthy();
  expect(screen.getByText("256 MiB")).toBeTruthy();

  await userEvent.selectOptions(selector, "host");

  expect(await screen.findByText("25.00%")).toBeTruthy();
  expect(screen.queryByText("12.00%")).toBeNull();
  expect(screen.queryByText("256 MiB")).toBeNull();
});

it("refreshes only the selected MiniShop resource", async () => {
  vi.mocked(getHostPredictions).mockResolvedValue(makeResponse());

  const updated = makeMiniShopResponse();
  updated.cpu.current_value = 16;

  vi.mocked(getMiniShopPredictions)
    .mockResolvedValueOnce(makeMiniShopResponse())
    .mockResolvedValueOnce(updated);

  render(<PredictiveAnalyticsPage />);

  await screen.findByText("25.00%");

  await userEvent.selectOptions(
    screen.getByRole("combobox", { name: "Resource" }),
    "minishop",
  );

  await screen.findByText("12.00%");

  await userEvent.click(
    screen.getByRole("button", { name: "Refresh forecasts" }),
  );

  expect(await screen.findByText("16.00%")).toBeTruthy();
  expect(getHostPredictions).toHaveBeenCalledTimes(1);
  expect(getMiniShopPredictions).toHaveBeenCalledTimes(2);
});

it("clears previous forecasts when MiniShop is unavailable", async () => {
  vi.mocked(getHostPredictions).mockResolvedValue(makeResponse());

  vi.mocked(getMiniShopPredictions).mockRejectedValue({
    isAxiosError: true,
    response: {
      status: 503,
      data: {
        detail: "Historical MiniShop metrics are unavailable.",
      },
    },
  });

  render(<PredictiveAnalyticsPage />);

  await screen.findByText("25.00%");

  await userEvent.selectOptions(
    screen.getByRole("combobox", { name: "Resource" }),
    "minishop",
  );

  expect((await screen.findByRole("alert")).textContent).toContain(
    "Historical MiniShop metrics are unavailable.",
  );

  expect(screen.queryByText("25.00%")).toBeNull();
  expect(screen.queryByText("Forecast timeline")).toBeNull();
});

it("cancels the previous request when switching resources", async () => {
  vi.mocked(getHostPredictions).mockImplementation(
    () => new Promise(() => {}),
  );

  vi.mocked(getMiniShopPredictions).mockResolvedValue(
    makeMiniShopResponse(),
  );

  render(<PredictiveAnalyticsPage />);

  const signal = vi.mocked(getHostPredictions).mock.calls[0]?.[0];

  expect(signal?.aborted).toBe(false);

  await userEvent.selectOptions(
    screen.getByRole("combobox", { name: "Resource" }),
    "minishop",
  );

  expect(await screen.findByText("12.00%")).toBeTruthy();
  expect(signal?.aborted).toBe(true);
});


it("ignores a late host response after switching to MiniShop", async () => {
  let resolveHost!: (value: HostPredictionResponse) => void;

  vi.mocked(getHostPredictions).mockImplementation(
    () => new Promise<HostPredictionResponse>((resolve) => {
      resolveHost = resolve;
    }),
  );

  vi.mocked(getMiniShopPredictions).mockResolvedValue(
    makeMiniShopResponse(),
  );

  render(<PredictiveAnalyticsPage />);

  const signal = vi.mocked(getHostPredictions).mock.calls[0]?.[0];

  await userEvent.selectOptions(
    screen.getByRole("combobox", { name: "Resource" }),
    "minishop",
  );

  expect(await screen.findByText("12.00%")).toBeTruthy();
  expect(signal?.aborted).toBe(true);

  await act(async () => {
    resolveHost(makeResponse());
  });

  expect(screen.getByText("12.00%")).toBeTruthy();
  expect(screen.getByText("22.00%")).toBeTruthy();
  expect(screen.getByText("256 MiB")).toBeTruthy();
  expect(screen.queryByText("25.00%")).toBeNull();
  expect(screen.queryByText("75.00%")).toBeNull();
  expect(screen.queryByRole("alert")).toBeNull();
  expect(screen.queryByRole("status")).toBeNull();
});

it("displays historical data quality for both metrics", async () => {
  vi.mocked(getHostPredictions).mockResolvedValue(makeResponse());

  render(<PredictiveAnalyticsPage />);

  await screen.findByText("25.00%");

  expect(screen.getAllByText("Historical data quality")).toHaveLength(2);
  expect(screen.getAllByText("100.0%")).toHaveLength(2);
});

function makeQualityError(metric: "cpu" | "memory") {
  return {
    isAxiosError: true,
    response: {
      status: 503,
      data: {
        detail: "At least 30 valid historical samples are required.",
        code: "insufficient_samples",
        metric,
        data_quality: {
          valid_samples: 10,
          expected_samples: 60,
          completeness_percent: 16.67,
          history_minutes: 9,
          latest_sample_age_seconds: 0,
          max_gap_seconds: 60,
          status: "insufficient",
        },
      },
    },
  };
}

it("displays CPU data-quality diagnostics", async () => {
  vi.mocked(getHostPredictions).mockRejectedValue(
    makeQualityError("cpu"),
  );

  render(<PredictiveAnalyticsPage />);

  await screen.findByRole("alert");

  expect(screen.getByText("CPU prediction unavailable")).toBeTruthy();
  expect(screen.getByText("16.7%")).toBeTruthy();
  expect(screen.queryByText("Forecast timeline")).toBeNull();
});

it("clears diagnostics when switching resources", async () => {
  vi.mocked(getHostPredictions).mockRejectedValue(
    makeQualityError("cpu"),
  );

  vi.mocked(getMiniShopPredictions).mockResolvedValue(
    makeMiniShopResponse(),
  );

  render(<PredictiveAnalyticsPage />);

  await screen.findByText("CPU prediction unavailable");

  await userEvent.selectOptions(
    screen.getByRole("combobox", { name: "Resource" }),
    "minishop",
  );

  await screen.findByText("12.00%");

  expect(screen.queryByRole("alert")).toBeNull();
  expect(screen.queryByText("16.7%")).toBeNull();
  expect(screen.getAllByText("Historical data quality")).toHaveLength(2);
});

it("safely handles malformed prediction errors", async () => {
  vi.mocked(getHostPredictions).mockRejectedValue({
    isAxiosError: true,
    response: {
      status: 503,
      data: {
        detail: { invalid: true },
        code: "insufficient_samples",
        data_quality: { completeness_percent: "invalid" },
      },
    },
  });

  render(<PredictiveAnalyticsPage />);

  expect((await screen.findByRole("alert")).textContent).toContain(
    "Infrastructure forecasts could not be loaded.",
  );

  expect(screen.queryByText("Historical data quality")).toBeNull();
});

it("clears memory diagnostics after successful refresh", async () => {
  vi.mocked(getHostPredictions)
    .mockRejectedValueOnce(makeQualityError("memory"))
    .mockResolvedValueOnce(makeResponse());

  render(<PredictiveAnalyticsPage />);

  await screen.findByText("Memory prediction unavailable");

  await userEvent.click(
    screen.getByRole("button", { name: "Refresh forecasts" }),
  );

  await screen.findByText("25.00%");

  expect(screen.queryByRole("alert")).toBeNull();
  expect(screen.queryByText("16.7%")).toBeNull();
});


function makeAlert(
  metric: "cpu" | "memory" = "cpu",
  severity: "high" | "critical" = "high",
  resource: "host" | "minishop" = "host",
): PredictiveAlert {
  return {
    alert_type: "predictive_utilization",
    resource,
    metric,
    severity,
    current_value: 45,
    threshold: 80,
    predicted_value: 83,
    minutes_until_threshold: 15,
    predicted_at: "2026-11-26T10:15:00Z",
    peak_predicted_value: severity === "critical" ? 94 : 88,
    peak_horizon_minutes: 30,
    algorithm: "Linear Regression",
    forecast_mae: 2,
    forecast_warnings: [],
    message: "Predictive utilization alert.",
  };
}

it("displays the empty predictive alert state", async () => {
  vi.mocked(getHostPredictions).mockResolvedValue(makeResponse());

  render(<PredictiveAnalyticsPage />);

  expect(await screen.findByText("Predictive Alerts")).toBeTruthy();
  expect(screen.getByText("0 alerts")).toBeTruthy();
  expect(screen.getByText(
    /No new predictive threshold alerts detected/
  )).toBeTruthy();
});

it("displays a high CPU predictive alert", async () => {
  const response = makeResponse();
  response.alerts = [makeAlert()];

  vi.mocked(getHostPredictions).mockResolvedValue(response);

  render(<PredictiveAnalyticsPage />);

  expect(await screen.findByText(
    "CPU utilization alert"
  )).toBeTruthy();

  expect(screen.getByText("88.00%")).toBeTruthy();
  expect(screen.getByText("+15 min")).toBeTruthy();
});

it("displays a critical memory predictive alert", async () => {
  const response = makeResponse();
  response.alerts = [makeAlert("memory", "critical")];

  vi.mocked(getHostPredictions).mockResolvedValue(response);

  render(<PredictiveAnalyticsPage />);

  expect(await screen.findByText(
    "Memory utilization alert"
  )).toBeTruthy();

  expect(screen.getByText("94.00%")).toBeTruthy();
  expect(screen.getByText("critical")).toBeTruthy();
});

it("displays independent CPU and memory alerts", async () => {
  const response = makeResponse();
  response.alerts = [
    makeAlert("cpu", "high"),
    makeAlert("memory", "critical"),
  ];

  vi.mocked(getHostPredictions).mockResolvedValue(response);

  render(<PredictiveAnalyticsPage />);

  expect(await screen.findByText(
    "CPU utilization alert"
  )).toBeTruthy();

  expect(screen.getByText(
    "Memory utilization alert"
  )).toBeTruthy();

  expect(screen.getByText("2 alerts")).toBeTruthy();
});

it("replaces host alerts when switching to MiniShop", async () => {
  const host = makeResponse();
  host.alerts = [makeAlert("cpu")];

  const shop = makeMiniShopResponse();
  shop.alerts = [makeAlert("memory", "critical", "minishop")];

  vi.mocked(getHostPredictions).mockResolvedValue(host);
  vi.mocked(getMiniShopPredictions).mockResolvedValue(shop);

  render(<PredictiveAnalyticsPage />);

  await screen.findByText("CPU utilization alert");

  await userEvent.selectOptions(
    screen.getByRole("combobox", { name: "Resource" }),
    "minishop",
  );

  expect(await screen.findByText(
    "Memory utilization alert"
  )).toBeTruthy();

  expect(screen.queryByText("CPU utilization alert")).toBeNull();
});

it("clears predictive alerts when refresh fails", async () => {
  const response = makeResponse();
  response.alerts = [makeAlert()];

  vi.mocked(getHostPredictions)
    .mockResolvedValueOnce(response)
    .mockRejectedValueOnce(new Error("offline"));

  render(<PredictiveAnalyticsPage />);

  await screen.findByText("CPU utilization alert");

  await userEvent.click(
    screen.getByRole("button", { name: "Refresh forecasts" }),
  );

  await screen.findByRole("alert");

  expect(screen.queryByText("CPU utilization alert")).toBeNull();
  expect(screen.queryByText("Predictive Alerts")).toBeNull();
});

it("updates predictive alerts after successful refresh", async () => {
  const initial = makeResponse();
  initial.alerts = [makeAlert("cpu", "high")];

  const updated = makeResponse();
  updated.alerts = [makeAlert("cpu", "critical")];

  vi.mocked(getHostPredictions)
    .mockResolvedValueOnce(initial)
    .mockResolvedValueOnce(updated);

  render(<PredictiveAnalyticsPage />);

  await screen.findByText("88.00%");

  await userEvent.click(
    screen.getByRole("button", { name: "Refresh forecasts" }),
  );

  expect(await screen.findByText("94.00%")).toBeTruthy();
  expect(screen.queryByText("88.00%")).toBeNull();
});




function makeRecommendation(
  metric: "cpu" | "memory" = "cpu",
  priority: "high" | "urgent" = "high",
  resource: "host" | "minishop" = "host",
) {
  return {
    resource,
    metric,
    priority,
    title: `Prevent potential ${metric === "cpu" ? "CPU" : "memory"} saturation`,
    reason: "Predicted peak utilization requires review.",
    actions: ["Inspect current resource utilization."],
    requires_approval: true as const,
    execution_mode: "advisory" as const,
  };
}

it("renders the recommendation empty state", async () => {
  const { IntelligentRecommendationsPanel } = await import(
    "../pages/PredictiveAnalyticsPage"
  );

  render(<IntelligentRecommendationsPanel recommendations={[]} />);

  expect(screen.getByText("0 recommendations")).toBeTruthy();
  expect(
    screen.getByText("No predictive alert-based recommendations at this time.")
  ).toBeTruthy();
});

it("renders a high priority CPU recommendation", async () => {
  const { IntelligentRecommendationsPanel } = await import(
    "../pages/PredictiveAnalyticsPage"
  );

  render(
    <IntelligentRecommendationsPanel
      recommendations={[makeRecommendation()]}
      hostName="Windows Host"
    />
  );

  expect(screen.getByText("Prevent potential CPU saturation")).toBeTruthy();
  expect(screen.getByText("High")).toBeTruthy();
  expect(screen.getByText("Windows Host")).toBeTruthy();
});

it("renders an urgent MiniShop memory recommendation", async () => {
  const { IntelligentRecommendationsPanel } = await import(
    "../pages/PredictiveAnalyticsPage"
  );

  render(
    <IntelligentRecommendationsPanel
      recommendations={[makeRecommendation("memory", "urgent", "minishop")]}
    />
  );

  expect(screen.getByText("Prevent potential memory saturation")).toBeTruthy();
  expect(screen.getByText("Urgent")).toBeTruthy();
  expect(screen.getByText("MiniShop Container")).toBeTruthy();
});

it("renders multiple recommendations", async () => {
  const { IntelligentRecommendationsPanel } = await import(
    "../pages/PredictiveAnalyticsPage"
  );

  render(
    <IntelligentRecommendationsPanel
      recommendations={[
        makeRecommendation("cpu"),
        makeRecommendation("memory", "urgent"),
      ]}
    />
  );

  expect(screen.getByText("2 recommendations")).toBeTruthy();
  expect(screen.getByText("Prevent potential CPU saturation")).toBeTruthy();
  expect(screen.getByText("Prevent potential memory saturation")).toBeTruthy();
});

it("displays suggested actions and advisory restrictions", async () => {
  const { IntelligentRecommendationsPanel } = await import(
    "../pages/PredictiveAnalyticsPage"
  );

  render(
    <IntelligentRecommendationsPanel
      recommendations={[makeRecommendation()]}
    />
  );

  expect(screen.getByText("Inspect current resource utilization.")).toBeTruthy();
  expect(screen.getByText(/Advisory only/)).toBeTruthy();
  expect(screen.getByText(/No actions are executed automatically/)).toBeTruthy();
});



const authState = vi.hoisted(() => ({
  user: {
    id: "test-user",
    role: "viewer",
    is_active: true,
  } as {
    id: string;
    role: string;
    is_active: boolean;
  } | null,
}));

vi.mock("../context/AuthContext", () => ({
  useAuth: () => ({
    user: authState.user,
    isLoading: false,
  }),
}));

vi.mock("../components/AutomaticPredictiveMonitoring", () => ({
  default: () => <div>Automatic Predictive Monitoring</div>,
}));

afterEach(() => {
  authState.user = {
    id: "test-user",
    role: "viewer",
    is_active: true,
  };
});



async function selectMiniShop() {
  vi.mocked(getHostPredictions)
    .mockResolvedValue(makeResponse());

  vi.mocked(getMiniShopPredictions)
    .mockResolvedValue(makeMiniShopResponse());

  render(<PredictiveAnalyticsPage />);

  await screen.findByText("25.00%");

  await userEvent.selectOptions(
    screen.getByRole("combobox", { name: "Resource" }),
    "minishop",
  );

  await screen.findByText("12.00%");
}

it.each(["admin", "devops_engineer"])(
  "shows automatic monitoring for active %s",
  async (role) => {
    authState.user = {
      id: "authorized-user",
      role,
      is_active: true,
    };

    await selectMiniShop();

    expect(screen.getByText(
      "Automatic Predictive Monitoring"
    )).toBeTruthy();
  },
);

it("hides automatic monitoring from viewers", async () => {
  await selectMiniShop();

  expect(screen.queryByText(
    "Automatic Predictive Monitoring"
  )).toBeNull();
});

it("hides monitoring from inactive administrators", async () => {
  authState.user = {
    id: "inactive-admin",
    role: "admin",
    is_active: false,
  };

  await selectMiniShop();

  expect(screen.queryByText(
    "Automatic Predictive Monitoring"
  )).toBeNull();
});

it("hides monitoring without an authenticated user", async () => {
  authState.user = null;

  await selectMiniShop();

  expect(screen.queryByText(
    "Automatic Predictive Monitoring"
  )).toBeNull();
});

it("hides monitoring when switching back to host", async () => {
  authState.user = {
    id: "test-admin",
    role: "admin",
    is_active: true,
  };

  await selectMiniShop();

  expect(screen.getByText(
    "Automatic Predictive Monitoring"
  )).toBeTruthy();

  await userEvent.selectOptions(
    screen.getByRole("combobox", { name: "Resource" }),
    "host",
  );

  await screen.findByText("25.00%");

  expect(screen.queryByText(
    "Automatic Predictive Monitoring"
  )).toBeNull();
});
