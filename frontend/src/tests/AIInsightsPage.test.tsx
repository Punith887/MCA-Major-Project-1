// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import AIInsightsPage from "../pages/AIInsightsPage";
import { api } from "../services/api";
import { boundedRetrySeconds, fallbackMessages, INSIGHT_REQUEST_TIMEOUT_MS, isIncidentInsight } from "../services/insights";
import type { IncidentRecord } from "../types/api";
import type { IncidentInsight, InsightFallbackReason } from "../types/insights";

// Synthetic records are test fixtures only. Production always loads authorized incidents.
const incident: IncidentRecord = {
  id: "incident-1", project_id: "project-1", resource_id: null,
  title: "CPU anomaly", description: "Review the measurements.", severity: "high", status: "open",
  detected_at: "2026-11-28T10:00:00Z", updated_at: "2026-11-28T10:00:00Z",
  resolved_at: null, acknowledged_at: null, acknowledged_by_id: null, resolved_by_id: null,
};
const analysis: IncidentInsight = {
  knowledge: { articles: [{ article_id: "article-1", title: "CPU saturation", score: 0.75,
    symptoms: "High CPU", causes: "Unknown", recommended_actions: "Review workload.", verified_outcome: "Recovered",
    outcome_incident_id: "incident-2", verification: "operator_attested" }], similar_incidents: [],
    method: "lexical_overlap_recent_200", untrusted: true, notice: "Verify operator-authored references." },
  summary: "CPU measurement is elevated.", evidence_refs: ["E1"],
  observations: [{ text: "CPU is 2 cores.", evidence_refs: ["E1"] }],
  uncertainties: ["Workload context is missing."], suggested_checks: ["Review workload context."],
  provider: "gemini", requested_provider: "gemini", model: "test-gemini-model", advisory_only: true,
  fallback_reason: null, retry_after_seconds: null,
  evidence: [{ reference: "E1", observed_at: "2026-11-28T10:00:00Z", metrics: { cpu_cores: 2 } }],
};

function mount() { return render(<MemoryRouter><AIInsightsPage /></MemoryRouter>); }
function generateButton() { return screen.getByRole("button", { name: "Generate AI Analysis" }); }
function httpError(status: number, headers = {}) {
  return { isAxiosError: true, response: { status, headers, data: { detail: "private-provider-error" } } };
}

beforeEach(() => {
  // Every HTTP call is mocked. No backend or Gemini connection is used.
  vi.spyOn(api, "get").mockResolvedValue({ data: [incident] });
  vi.spyOn(api, "post").mockResolvedValue({ data: analysis });
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.useRealTimers(); });

it("loads authorized incidents and only posts after an explicit click with a sufficient timeout", async () => {
  mount();
  await screen.findByLabelText("Incident");
  expect(api.get).toHaveBeenCalledWith("/incidents");
  expect(screen.getByText("Severity: high")).toBeTruthy();
  expect(api.post).not.toHaveBeenCalled();
  await userEvent.click(generateButton());
  await screen.findByText("Gemini-generated analysis");
  expect(api.post).toHaveBeenCalledTimes(1);
  expect(api.post).toHaveBeenCalledWith("/incidents/incident-1/insights", undefined, {
    timeout: INSIGHT_REQUEST_TIMEOUT_MS, signal: expect.any(AbortSignal),
  });
  expect(INSIGHT_REQUEST_TIMEOUT_MS).toBeGreaterThan(30_000);
  for (const text of [analysis.summary, "CPU is 2 cores.", "Workload context is missing.",
    "Review workload context.", "test-gemini-model", "Suggested checks — advisory only"]) {
    expect(screen.getByText(text)).toBeTruthy();
  }
  expect(screen.getAllByRole("link", { name: "E1" })[0].getAttribute("href")).toBe("#insight-evidence-E1");
  expect(document.getElementById("insight-evidence-E1")).toBeTruthy();
});

it("prevents duplicate generation and selection changes while pending", async () => {
  let finish!: (value: { data: IncidentInsight }) => void;
  vi.mocked(api.post).mockReturnValue(new Promise((resolve) => { finish = resolve; }));
  mount();
  await screen.findByLabelText("Incident");
  const button = generateButton();
  fireEvent.click(button);
  fireEvent.click(button);
  expect(api.post).toHaveBeenCalledTimes(1);
  expect((button as HTMLButtonElement).disabled).toBe(true);
  expect((screen.getByLabelText("Incident") as HTMLSelectElement).disabled).toBe(true);
  expect((screen.getByRole("button", { name: "Refresh incidents" }) as HTMLButtonElement).disabled).toBe(true);
  expect(screen.getByText(/Preparing analysis/)).toBeTruthy();
  await act(async () => { finish({ data: analysis }); });
  expect((generateButton() as HTMLButtonElement).disabled).toBe(false);
});

it("clears old results on selection and refresh without automatically generating", async () => {
  vi.mocked(api.get).mockResolvedValue({ data: [incident, { ...incident, id: "incident-2", title: "Memory anomaly" }] });
  mount();
  await screen.findByLabelText("Incident");
  await userEvent.click(generateButton());
  await screen.findByText(analysis.summary);
  await userEvent.selectOptions(screen.getByLabelText("Incident"), "incident-2");
  expect(screen.queryByText(analysis.summary)).toBeNull();
  expect(api.post).toHaveBeenCalledTimes(1);
  await userEvent.click(generateButton());
  await screen.findByText(analysis.summary);
  expect(vi.mocked(api.post).mock.calls[1][0]).toBe("/incidents/incident-2/insights");
  await userEvent.click(screen.getByRole("button", { name: "Refresh incidents" }));
  await screen.findByLabelText("Incident");
  expect(screen.queryByText(analysis.summary)).toBeNull();
  expect(api.post).toHaveBeenCalledTimes(2);
});

it("renders model text and incident text as plain text", async () => {
  const text = '<img src=x onerror="alert(1)"><script>alert(1)</script>';
  vi.mocked(api.get).mockResolvedValue({ data: [{ ...incident, title: text }] });
  vi.mocked(api.post).mockResolvedValue({ data: { ...analysis, summary: text,
    observations: [{ text, evidence_refs: ["E1"] }], uncertainties: [text], suggested_checks: [text] } });
  const { container } = mount();
  await screen.findByLabelText("Incident");
  await userEvent.click(generateButton());
  await screen.findByText("Gemini-generated analysis");
  expect(screen.getAllByText(text).length).toBeGreaterThan(3);
  expect(container.querySelector("script, img")).toBeNull();
});

it.each(Object.keys(fallbackMessages) as InsightFallbackReason[])("explains the %s fallback", async (reason) => {
  vi.mocked(api.post).mockResolvedValue({ data: { ...analysis, provider: "deterministic",
    model: null, fallback_reason: reason, observations: [] } });
  mount();
  await screen.findByLabelText("Incident");
  await userEvent.click(generateButton());
  await screen.findByText("Deterministic fallback");
  expect(screen.getByText(fallbackMessages[reason])).toBeTruthy();
  expect(screen.getByText("Not used")).toBeTruthy();
  expect(screen.queryByText("Gemini-generated analysis")).toBeNull();
});

it.each(["deterministic", "local"] as const)("labels the %s provider correctly", async (provider) => {
  vi.mocked(api.post).mockResolvedValue({ data: { ...analysis, provider, requested_provider: provider,
    model: provider === "local" ? "local-test" : null } });
  mount();
  await screen.findByLabelText("Incident");
  await userEvent.click(generateButton());
  await screen.findByText(provider === "local" ? "Local model analysis" : "Deterministic evidence summary");
});

it("shows loading, empty and list failure states with manual refresh", async () => {
  let finish!: (value: { data: IncidentRecord[] }) => void;
  vi.mocked(api.get).mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
  mount();
  expect(screen.getByText("Loading incidents...")).toBeTruthy();
  await act(async () => { finish({ data: [] }); });
  expect(screen.getByText("No incidents available")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Generate AI Analysis" })).toBeNull();
  vi.mocked(api.get).mockRejectedValueOnce(httpError(503));
  await userEvent.click(screen.getByRole("button", { name: "Refresh incidents" }));
  expect((await screen.findByRole("alert")).textContent).toContain("Incident data could not be loaded");
  expect(api.post).not.toHaveBeenCalled();
});

it.each([401, 403, 404, 500, 503])("handles HTTP %s without displaying raw errors", async (status) => {
  vi.mocked(api.post).mockRejectedValueOnce(httpError(status));
  mount();
  await screen.findByLabelText("Incident");
  await userEvent.click(generateButton());
  const alert = await screen.findByRole("alert");
  expect(alert.textContent).not.toContain("private-provider-error");
  expect((generateButton() as HTMLButtonElement).disabled).toBe(false);
  expect(api.post).toHaveBeenCalledTimes(1);
});

it("handles request timeouts without automatic retries", async () => {
  vi.mocked(api.post).mockRejectedValueOnce({ isAxiosError: true, code: "ECONNABORTED" });
  mount();
  await screen.findByLabelText("Incident");
  await userEvent.click(generateButton());
  expect((await screen.findByRole("alert")).textContent).toContain("timed out");
  expect(api.post).toHaveBeenCalledTimes(1);
});

it.each(["fallback", "http"])("respects %s rate limits and never retries automatically", async (kind) => {
  if (kind === "http") vi.mocked(api.post).mockRejectedValueOnce(httpError(429, { "retry-after": "2" }));
  else vi.mocked(api.post).mockResolvedValueOnce({ data: { ...analysis, provider: "deterministic",
    model: null, fallback_reason: "rate_limited", retry_after_seconds: 2 } });
  mount();
  await screen.findByLabelText("Incident");
  vi.useFakeTimers();
  await act(async () => { fireEvent.click(generateButton()); });
  expect(screen.getByText(/Try again in 2 seconds/)).toBeTruthy();
  expect((generateButton() as HTMLButtonElement).disabled).toBe(true);
  act(() => { vi.advanceTimersByTime(2000); });
  expect((generateButton() as HTMLButtonElement).disabled).toBe(false);
  expect(api.post).toHaveBeenCalledTimes(1);
});

it("aborts an outstanding request on unmount and ignores late responses", async () => {
  let finish!: (value: { data: IncidentInsight }) => void;
  vi.mocked(api.post).mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
  const view = mount();
  await screen.findByLabelText("Incident");
  await userEvent.click(generateButton());
  const signal = vi.mocked(api.post).mock.calls[0][2]?.signal;
  view.unmount();
  expect(signal?.aborted).toBe(true);
  await act(async () => { finish({ data: analysis }); });
  expect(screen.queryByText(analysis.summary)).toBeNull();
});

it("rejects incompatible responses without crashing", async () => {
  vi.mocked(api.post).mockResolvedValueOnce({ data: { summary: "incomplete" } });
  mount();
  await screen.findByLabelText("Incident");
  await userEvent.click(generateButton());
  await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("Analysis could not be loaded"));
  expect(isIncidentInsight({ ...analysis, advisory_only: false })).toBe(false);
  expect(isIncidentInsight({ ...analysis, evidence_refs: ["E5"] })).toBe(false);
  expect(isIncidentInsight({ ...analysis, fallback_reason: "unknown" })).toBe(false);
  expect(isIncidentInsight({ ...analysis, knowledge: { ...analysis.knowledge!, untrusted: false } })).toBe(false);
  expect(isIncidentInsight({ ...analysis, knowledge: { ...analysis.knowledge!, articles: [{ ...analysis.knowledge!.articles[0], score: 2 }] } })).toBe(false);
});

it("bounds retry headers and accepts HTTP dates", () => {
  expect(boundedRetrySeconds("99999")).toBe(300);
  expect(boundedRetrySeconds("not a date")).toBe(60);
  expect(boundedRetrySeconds(new Date(Date.now() + 60_000).toUTCString())).toBeGreaterThan(58);
});
