// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import AutomaticDetection from "../components/AutomaticDetection";
import { api } from "../services/api";
import type { MonitoringResource } from "../services/monitoring";

vi.mock("../services/api", () => ({ api: { get: vi.fn(), post: vi.fn() }, getApiErrorMessage: () => "Status unavailable" }));
const resources: MonitoringResource[] = [{id:"resource",project_id:"p",resource_name:"minishop:runtime",resource_type:"docker_container",prometheus_job:"docker-containers",environment:"local",status:"unknown",created_at:"2026-11-22"}];
const status = {enabled:false, interval_seconds:15,state:"pause_unverified",worker_enabled:true,worker_health:"unavailable",prometheus:"unknown",detected_incidents:1,last_success_time:null,last_attempt:null};
afterEach(() => { cleanup(); vi.resetAllMocks(); });

it("shows unavailable on API failure without inventing active monitoring", async () => {
  vi.mocked(api.get).mockRejectedValue(new Error());
  render(<AutomaticDetection resources={resources} />);
  await screen.findByRole("alert");
  expect(screen.getByRole("status").textContent).toBe("Monitoring unavailable");
  expect(api.post).not.toHaveBeenCalled();
});

it("uses owner API controls and keeps pause available with invalid interval input", async () => {
  vi.mocked(api.get).mockResolvedValue({data:status});
  vi.mocked(api.post).mockResolvedValue({data:status});
  render(<AutomaticDetection resources={resources} canManage />);
  await screen.findByText("Monitoring pause_unverified");
  const user=userEvent.setup();
  await user.click(screen.getByRole("button",{name:"Enable / apply interval"}));
  expect(api.post).toHaveBeenLastCalledWith('/monitoring/resources/resource/automatic-detection',{enabled:true,interval_seconds:15});
  await user.clear(screen.getByLabelText('Detection interval'));
  await user.type(screen.getByLabelText('Detection interval'),'1');
  await user.click(screen.getByRole("button",{name:"Disable saved preference"}));
  expect(api.post).toHaveBeenLastCalledWith('/monitoring/resources/resource/automatic-detection',{enabled:false,interval_seconds:15});
});

it("shows measured degraded status and last error", async () => {
  vi.mocked(api.get).mockResolvedValue({data:{...status,enabled:true,state:'degraded',last_attempt:{error:'telemetry_unavailable',result:null}}});
  render(<AutomaticDetection resources={resources} />);
  await screen.findByText('Monitoring degraded');
  expect(screen.getByText('Last result: telemetry_unavailable')).toBeTruthy();
});

it("keeps disabling available for persisted preferences with an unavailable worker", async () => {
  vi.mocked(api.get).mockResolvedValue({data:{...status,enabled:true,worker_enabled:false,state:"runtime_mismatch"}});
  vi.mocked(api.post).mockResolvedValue({data:{...status,worker_enabled:false}});
  render(<AutomaticDetection resources={resources} canManage />);
  await screen.findByText(/Retired or mismatched runtime/);
  expect((screen.getByRole("button", {name:"Enable / apply interval"}) as HTMLButtonElement).disabled).toBe(true);
  await userEvent.click(screen.getByRole("button", {name:"Disable saved preference"}));
  expect(api.post).toHaveBeenCalledWith("/monitoring/resources/resource/automatic-detection", {enabled:false,interval_seconds:15});
  expect(await screen.findByText("Monitoring pause_unverified")).toBeTruthy();
});

it("does not claim a pause after a failed preference write", async () => {
  vi.mocked(api.get).mockResolvedValue({data:{...status,enabled:true}});
  vi.mocked(api.post).mockRejectedValue(new Error("offline"));
  render(<AutomaticDetection resources={resources} canManage />);
  await userEvent.click(await screen.findByRole("button", {name:"Disable saved preference"}));
  await screen.findByRole("alert");
  expect(screen.getByRole("status").textContent).toBe("Monitoring unavailable");
});
