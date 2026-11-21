// @vitest-environment jsdom
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import IncidentExplanation from "../components/IncidentExplanation";
import IncidentSimulation from "../components/IncidentSimulation";
import { api } from "../services/api";

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

it("requests explanations on demand and renders model output as plain text", async () => {
  const get = vi.spyOn(api, "get").mockResolvedValue({ data: {
    mode: "local_model", summary: "<script>untrusted()</script>", fallback_reason: null, evidence: [],
  } });
  const { container } = render(<IncidentExplanation incidentId="incident-1" />);
  expect(get).not.toHaveBeenCalled();
  await userEvent.click(screen.getByRole("button", { name: "Explain incident" }));
  await screen.findByText("<script>untrusted()</script>");
  expect(container.querySelector("script")).toBeNull();
  expect(screen.getByText(/verify against evidence/)).toBeTruthy();
});

it("requires an explicit approval checkbox after showing the plan", async () => {
  const plan = { id: 5, state: "pending", steps: ["Review evidence"], expires_at: "2026-11-19T12:00:00Z" };
  const post = vi.spyOn(api, "post").mockResolvedValueOnce({ data: plan }).mockResolvedValueOnce({
    data: { ...plan, state: "simulated", outcome: "No infrastructure action executed." },
  });
  render(<IncidentSimulation incidentId="incident-1" />);
  expect(post).not.toHaveBeenCalled();
  await userEvent.click(screen.getByRole("button", { name: "Prepare simulation plan" }));
  const approve = await screen.findByRole("button", { name: "Approve and simulate" });
  expect((approve as HTMLButtonElement).disabled).toBe(true);
  await userEvent.click(screen.getByRole("checkbox"));
  await userEvent.click(approve);
  await waitFor(() => expect(post).toHaveBeenLastCalledWith("/incidents/incident-1/simulation-plans/5/approve", { approve: true }));
  await screen.findByText("No infrastructure action executed.");
  expect(screen.queryByRole("checkbox")).toBeNull();
});
