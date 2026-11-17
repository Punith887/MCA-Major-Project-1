// @vitest-environment jsdom

import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axios, { type AxiosResponse } from "axios";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import IncidentsPage from "../pages/IncidentsPage";
import { useAuth } from "../context/AuthContext";
import {
  acknowledgeIncident,
  getRecentIncidents,
  resolveIncident,
} from "../services/dashboard";
import type { IncidentRecord, UserRole } from "../types/api";

vi.mock("../context/AuthContext", () => ({
  useAuth: vi.fn(),
}));

vi.mock("../services/dashboard", () => ({
  acknowledgeIncident: vi.fn(),
  getRecentIncidents: vi.fn(),
  resolveIncident: vi.fn(),
}));

const mockedUseAuth = vi.mocked(useAuth);
const mockedGetRecentIncidents = vi.mocked(getRecentIncidents);
const mockedAcknowledgeIncident = vi.mocked(acknowledgeIncident);
const mockedResolveIncident = vi.mocked(resolveIncident);

const incident: IncidentRecord = {
  id: "incident-1",
  project_id: "project-1",
  resource_id: "resource-1",
  title: "CPU saturation detected",
  description: "The monitored host exceeded the CPU threshold.",
  severity: "critical",
  status: "open",
  detected_at: "2026-11-17T08:00:00Z",
  resolved_at: null,
  acknowledged_at: null,
  acknowledged_by_id: null,
  resolved_by_id: null,
  updated_at: "2026-11-17T08:00:00Z",
};

const acknowledgedIncident: IncidentRecord = {
  ...incident,
  status: "acknowledged",
  acknowledged_at: "2026-11-17T08:05:00Z",
  acknowledged_by_id: "user-1",
  updated_at: "2026-11-17T08:05:00Z",
};

const resolvedIncident: IncidentRecord = {
  ...acknowledgedIncident,
  status: "resolved",
  resolved_at: "2026-11-17T08:10:00Z",
  resolved_by_id: "user-1",
  updated_at: "2026-11-17T08:10:00Z",
};

function setRole(role: UserRole) {
  mockedUseAuth.mockReturnValue({
    user: {
      id: "user-1",
      full_name: "Test User",
      email: "test@example.com",
      role,
      is_active: true,
      created_at: "2026-11-17T07:00:00Z",
    },
    isLoading: false,
    signIn: vi.fn(),
    signOut: vi.fn(),
  });
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((promiseResolve, promiseReject) => {
    resolve = promiseResolve;
    reject = promiseReject;
  });
  return { promise, resolve, reject };
}

function apiError(status: number) {
  const error = new axios.AxiosError(`Request failed with status ${status}`);
  error.response = {
    data: { detail: `Incident request failed with status ${status}.` },
    status,
    statusText: "Error",
    headers: {},
    config: { headers: {} },
  } as AxiosResponse;
  return error;
}

beforeEach(() => {
  setRole("viewer");
  mockedGetRecentIncidents.mockResolvedValue([incident]);
  mockedAcknowledgeIncident.mockResolvedValue(acknowledgedIncident);
  mockedResolveIncident.mockResolvedValue(resolvedIncident);
  vi.spyOn(window, "confirm").mockReturnValue(true);
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.clearAllMocks();
});

describe("IncidentsPage", () => {
  it("renders incidents, details, lifecycle values, and null timestamp placeholders", async () => {
    render(<IncidentsPage />);

    expect((await screen.findAllByText("CPU saturation detected")).length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText("The monitored host exceeded the CPU threshold.")).toBeTruthy();
    expect(screen.getByText("Critical")).toBeTruthy();
    expect(screen.getAllByText("open").length).toBeGreaterThanOrEqual(2);
    expect(screen.getAllByText("—").length).toBeGreaterThanOrEqual(4);
    expect(screen.getByText("resource-1")).toBeTruthy();
  });

  it("filters incidents by status and severity", async () => {
    const secondIncident: IncidentRecord = {
      ...incident,
      id: "incident-2",
      title: "Memory warning",
      severity: "medium",
      status: "acknowledged",
    };
    mockedGetRecentIncidents.mockResolvedValue([incident, secondIncident]);
    const user = userEvent.setup();
    render(<IncidentsPage />);
    await screen.findByText("Memory warning");

    await user.selectOptions(screen.getByLabelText("Status"), "acknowledged");
    expect(screen.queryByText("CPU saturation detected")).toBeNull();
    expect(screen.getAllByText("Memory warning").length).toBeGreaterThanOrEqual(2);

    await user.selectOptions(screen.getByLabelText("Severity"), "medium");
    expect(screen.getAllByText("Memory warning").length).toBeGreaterThanOrEqual(2);
  });

  it.each(["admin", "devops_engineer"] as const)(
    "shows mutation actions for %s users",
    async (role) => {
      setRole(role);
      render(<IncidentsPage />);
      await screen.findAllByText("CPU saturation detected");

      expect(screen.getByRole("button", { name: "Acknowledge" })).toBeTruthy();
      expect(screen.getByRole("button", { name: "Resolve incident" })).toBeTruthy();
    },
  );

  it("keeps viewer users read-only", async () => {
    render(<IncidentsPage />);
    await screen.findAllByText("CPU saturation detected");

    expect(screen.queryByRole("button", { name: "Acknowledge" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Resolve incident" })).toBeNull();
    expect(screen.getByText(/Viewer access is read-only/)).toBeTruthy();
  });

  it("acknowledges an incident after confirmation and refreshes the list", async () => {
    setRole("admin");
    mockedGetRecentIncidents
      .mockResolvedValueOnce([incident])
      .mockResolvedValueOnce([acknowledgedIncident]);
    const user = userEvent.setup();
    render(<IncidentsPage />);

    await user.click(await screen.findByRole("button", { name: "Acknowledge" }));

    expect(window.confirm).toHaveBeenCalledWith("Are you sure you want to acknowledge this incident?");
    expect(mockedAcknowledgeIncident).toHaveBeenCalledWith("incident-1");
    await waitFor(() => expect(mockedGetRecentIncidents).toHaveBeenCalledTimes(2));
    expect(await screen.findByText("Incident acknowledged successfully.")).toBeTruthy();
    expect(screen.getAllByText("acknowledged").length).toBeGreaterThanOrEqual(2);
  });

  it("resolves an incident after confirmation and refreshes the list", async () => {
    setRole("devops_engineer");
    mockedGetRecentIncidents
      .mockResolvedValueOnce([acknowledgedIncident])
      .mockResolvedValueOnce([resolvedIncident]);
    const user = userEvent.setup();
    render(<IncidentsPage />);

    await user.click(await screen.findByRole("button", { name: "Resolve incident" }));

    expect(window.confirm).toHaveBeenCalledWith("Are you sure you want to resolve this incident?");
    expect(mockedResolveIncident).toHaveBeenCalledWith("incident-1");
    await waitFor(() => expect(mockedGetRecentIncidents).toHaveBeenCalledTimes(2));
    expect(await screen.findByText("Incident resolved successfully.")).toBeTruthy();
    expect(screen.getAllByText("resolved").length).toBeGreaterThanOrEqual(2);
  });

  it("does not mutate when confirmation is cancelled", async () => {
    setRole("admin");
    vi.mocked(window.confirm).mockReturnValue(false);
    const user = userEvent.setup();
    render(<IncidentsPage />);

    await user.click(await screen.findByRole("button", { name: "Acknowledge" }));

    expect(mockedAcknowledgeIncident).not.toHaveBeenCalled();
    expect(mockedGetRecentIncidents).toHaveBeenCalledTimes(1);
  });

  it("prevents duplicate submissions while a mutation is pending", async () => {
    setRole("admin");
    const request = deferred<IncidentRecord>();
    mockedAcknowledgeIncident.mockReturnValue(request.promise);
    const user = userEvent.setup();
    render(<IncidentsPage />);
    const button = await screen.findByRole("button", { name: "Acknowledge" });

    await user.click(button);
    expect((button as HTMLButtonElement).disabled).toBe(true);
    await user.click(button);
    expect(mockedAcknowledgeIncident).toHaveBeenCalledTimes(1);

    request.resolve(acknowledgedIncident);
    await waitFor(() => expect(mockedGetRecentIncidents).toHaveBeenCalledTimes(2));
  });

  it.each([401, 403, 404, 409, 500, 503])(
    "renders the API error detail for HTTP %s",
    async (status) => {
      setRole("admin");
      mockedAcknowledgeIncident.mockRejectedValue(apiError(status));
      const user = userEvent.setup();
      render(<IncidentsPage />);

      await user.click(await screen.findByRole("button", { name: "Acknowledge" }));

      expect((await screen.findByRole("alert")).textContent).toContain(
        `Incident request failed with status ${status}.`,
      );
      expect(mockedGetRecentIncidents).toHaveBeenCalledTimes(1);
    },
  );

  it("shows loading, empty, and initial API failure states", async () => {
    const request = deferred<IncidentRecord[]>();
    mockedGetRecentIncidents.mockReturnValueOnce(request.promise);
    render(<IncidentsPage />);
    expect(screen.getByText("Loading incidents...")).toBeTruthy();
    request.resolve([]);
    expect(await screen.findByText("No incident records are available.")).toBeTruthy();

    cleanup();
    mockedGetRecentIncidents.mockRejectedValueOnce(apiError(503));
    render(<IncidentsPage />);
    expect((await screen.findByRole("alert")).textContent).toContain(
      "Incident request failed with status 503.",
    );
  });
});
