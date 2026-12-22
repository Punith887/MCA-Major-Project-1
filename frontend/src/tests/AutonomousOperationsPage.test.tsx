// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import AutonomousOperationsPage from "../pages/AutonomousOperationsPage";
import { api } from "../services/api";
import * as operations from "../services/remediation";

vi.mock("../services/capabilities", () => ({useCapabilities: () => ({available:{comparison:false, archive:false}})}));
const auth = vi.hoisted(() => ({ role: "admin" }));
vi.mock("../context/AuthContext", () => ({ useAuth: () => ({ user: { role: auth.role } }) }));
vi.mock("../services/remediation", () => ({ loadOperations: vi.fn(), propose: vi.fn(), decide: vi.fn(), execute: vi.fn(), changeControl: vi.fn(), reconcile: vi.fn() }));

const proposal: operations.Proposal = {
  id: "proposal-1", project_id: "project-1", resource_id: "resource-1", incident_id: "incident-1", predictive_alert_id: "alert-1",
  knowledge_article_id: "article-1", action: "health_check", state: "PENDING", version: 1, runtime_id: "a".repeat(64),
  evidence: { incident: { title: "CPU saturation", status: "open" }, predictive_alert: { metric: "cpu", current_value: 70, predicted_value: 90 }, knowledge: { title: "CPU guide", version: 1 } },
  policy: { allowed: true, checks: ["pinned_minishop_identity"], cooldown_seconds: 300 }, decision_reason: null,
  created_at: "2026-12-06T10:00:00Z", expires_at: "2026-12-06T10:15:00Z",
};
function result(state: operations.OperationState = "PENDING") {
  return { proposals: [{ ...proposal, state }], executions: [] as operations.Execution[],
    control: { disabled: false, effective_disabled: false, version: 1, readonly_enabled: false, actual_restart_enabled: false },
    context: { resources: [{ id: "resource-1", name: "minishop:runtime" }], incidents: [{ id: "incident-1", resource_id: "resource-1", title: "CPU saturation", status: "open" }], alerts: [], articles: [{ id: "article-1", title: "CPU guide" }] } };
}
function mount() { return render(<MemoryRouter><AutonomousOperationsPage /></MemoryRouter>); }
async function review() { fireEvent.click(await screen.findByRole("checkbox")); }
beforeEach(() => {
  auth.role = "admin";
  vi.spyOn(api, "get").mockResolvedValue({ data: [{ id: "project-1", name: "Demo" }] });
  vi.mocked(operations.loadOperations).mockResolvedValue(result());
  vi.mocked(operations.decide).mockResolvedValue({});
  vi.mocked(operations.execute).mockResolvedValue({} as operations.Execution);
  vi.mocked(operations.changeControl).mockResolvedValue({});
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.resetAllMocks(); });

it("blocks actual restart even with server permission and typed confirmation", async () => {
  const data = result("APPROVED");
  data.proposals[0].action = "minishop_restart";
  data.control.actual_restart_enabled = data.control.readonly_enabled = true;
  vi.mocked(operations.loadOperations).mockResolvedValue(data);
  mount(); await review();
  const button = screen.getByRole("button", { name: "Restart MiniShop now" }) as HTMLButtonElement;
  expect(button.disabled).toBe(true);
  fireEvent.change(screen.getByLabelText("Decision reason"), { target: { value: "RESTART" } });
  fireEvent.click(button);
  expect(operations.execute).not.toHaveBeenCalled();
});

it("shows evidence and requires explicit review and reason before approval without executing", async () => {
  mount();
  expect(await screen.findByText(/Incident: CPU saturation/)).toBeTruthy();
  expect(screen.getByText(/Predictive risk: cpu/)).toBeTruthy();
  expect(screen.getByRole("link", { name: /Knowledge: CPU guide/ }).getAttribute("href")).toBe("/knowledge?article=article-1");
  expect(operations.execute).not.toHaveBeenCalled();
  expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
  await review();
  expect((screen.getByRole("button", { name: "Approve" }) as HTMLButtonElement).disabled).toBe(true);
  fireEvent.change(screen.getByLabelText("Decision reason"), { target: { value: "Reviewed current measurements" } });
  fireEvent.click(screen.getByRole("button", { name: "Approve" }));
  await waitFor(() => expect(operations.decide).toHaveBeenCalledWith(proposal, "approve", "Reviewed current measurements"));
  expect(operations.execute).not.toHaveBeenCalled();
});

it("prevents duplicate execution clicks and labels dry-run distinctly", async () => {
  vi.mocked(operations.loadOperations).mockResolvedValue(result("APPROVED"));
  let finish!: (value: operations.Execution) => void;
  vi.mocked(operations.execute).mockReturnValue(new Promise(resolve => { finish = resolve; }));
  mount(); await review();
  expect((screen.getByRole("button", { name: "Run read-only checks" }) as HTMLButtonElement).disabled).toBe(true);
  const button = screen.getByRole("button", { name: "Execute dry-run" });
  fireEvent.click(button); fireEvent.click(button);
  expect(operations.execute).toHaveBeenCalledTimes(1);
  expect(operations.execute).toHaveBeenCalledWith(expect.objectContaining({ state: "APPROVED" }), true, expect.any(String));
  const updated = result("SUCCEEDED");
  updated.executions = [{ id: "execution-1", proposal_id: proposal.id, state: "SUCCEEDED", mode: "dry_run",
    started_at: proposal.created_at, deadline_at: proposal.expires_at, finished_at: proposal.created_at,
    result: { code: "dry_run_validated", infrastructure_changed: false }, health: { status: "not_verified" } }];
  vi.mocked(operations.loadOperations).mockResolvedValue(updated);
  await act(async () => finish(updated.executions[0]));
  expect(await screen.findByText(/Simulated \/ dry-run/)).toBeTruthy();
  expect(screen.getByText("Health verification: not_verified")).toBeTruthy();
});

it("keeps viewer controls read-only", async () => {
  auth.role = "viewer";
  mount();
  await screen.findByText("Viewer access: read-only.");
  expect(screen.queryByRole("checkbox")).toBeNull();
  expect(screen.queryByRole("button", { name: "Create proposal" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Emergency disable" })).toBeNull();
});

it("rejects proposals without executing and exposes generic errors", async () => {
  vi.mocked(operations.decide).mockRejectedValue(new Error("private broker secret"));
  mount(); await review();
  fireEvent.change(screen.getByLabelText("Decision reason"), { target: { value: "Insufficient evidence" } });
  fireEvent.click(screen.getByRole("button", { name: "Reject" }));
  expect((await screen.findByRole("alert")).textContent).not.toContain("private broker secret");
  expect(operations.decide).toHaveBeenCalledWith(proposal, "reject", "Insufficient evidence");
  expect(operations.execute).not.toHaveBeenCalled();
});

it("shows empty and failed verification states without claiming recovery", async () => {
  const data = result(); data.proposals = [];
  vi.mocked(operations.loadOperations).mockResolvedValue(data);
  mount();
  await screen.findByText("No remediation proposals found.");
  expect(screen.getByText("No execution history yet.")).toBeTruthy();
  data.executions = [{ id: "e1", proposal_id: "p1", state: "FAILED", mode: "read_only", started_at: "now", deadline_at: "later", finished_at: "later",
    result: { code: "health_verification_failed" }, health: { status: "unhealthy", after: { observed_at: "now", healthy: false, running: true } } }];
  fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
  await screen.findByText("Health verification: unhealthy");
  expect(screen.getByText(/This is not evidence of recovery/)).toBeTruthy();
});

it("disables execution under the emergency interlock", async () => {
  const data = result("APPROVED"); data.control.effective_disabled = true;
  vi.mocked(operations.loadOperations).mockResolvedValue(data);
  mount(); await review();
  expect((screen.getByRole("button", { name: "Execute dry-run" }) as HTMLButtonElement).disabled).toBe(true);
});

it("keeps emergency disable available while execution is pending", async () => {
  vi.mocked(operations.loadOperations).mockResolvedValue(result("APPROVED"));
  let finish!: (value: operations.Execution) => void;
  vi.mocked(operations.execute).mockReturnValue(new Promise(resolve => { finish = resolve; }));
  mount(); await review();
  fireEvent.click(screen.getByRole("button", { name: "Execute dry-run" }));
  const stop = screen.getByRole("button", { name: "Emergency disable" });
  expect((stop as HTMLButtonElement).disabled).toBe(false);
  fireEvent.click(stop);
  await waitFor(() => expect(operations.changeControl).toHaveBeenCalledWith("project-1", expect.any(Object), true));
  await act(async () => finish({} as operations.Execution));
});

it("shows loading and fetch errors without sending any mutations", async () => {
  let fail!: (reason: Error) => void;
  vi.mocked(operations.loadOperations).mockReturnValue(new Promise((_, reject) => { fail = reject; }));
  mount();
  await waitFor(() => expect(operations.loadOperations).toHaveBeenCalled());
  expect(screen.getByText("Loading operations...")).toBeTruthy();
  await act(async () => fail(new Error("private")));
  expect((await screen.findByRole("alert")).textContent).toContain("Operations could not be loaded");
  expect(operations.execute).not.toHaveBeenCalled();
  expect(operations.decide).not.toHaveBeenCalled();
});

it("blocks automatic restart authorization even if provisioned", async () => {
  const data = result();
  vi.mocked(operations.loadOperations).mockResolvedValue({ ...data, control: { ...data.control,
    autonomy: { enabled: false, available: true, resource_id: "resource-1", revision: 7, reason: "Owner opt-in required" } } });
  const post = vi.spyOn(api, "post").mockResolvedValue({ data: {} });
  vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValueOnce(true);
  mount();
  const arm = await screen.findByRole("button", { name: "Authorize one automatic restart" });
  fireEvent.click(arm);
  expect(post).not.toHaveBeenCalled();
  fireEvent.click(arm);
  expect((arm as HTMLButtonElement).disabled).toBe(true);
  expect(post).not.toHaveBeenCalled();
  expect(operations.execute).not.toHaveBeenCalled();
});

it("does not request comparison evidence on legacy production", async () => {
  mount();
  await screen.findByText(/comparison evidence is unavailable/);
  await screen.findByText("Execution controls");
  expect(api.get).not.toHaveBeenCalledWith(expect.stringContaining("comparison"),expect.anything());
});
