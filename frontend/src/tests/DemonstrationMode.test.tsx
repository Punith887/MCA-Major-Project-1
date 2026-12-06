// @vitest-environment jsdom
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import DemonstrationMode from "../components/DemonstrationMode";
import { api } from "../services/api";
import type { MonitoringResource } from "../services/monitoring";

vi.mock("../services/api", () => ({api: {get: vi.fn(), post: vi.fn()}, getApiErrorMessage: () => "Backend unavailable"}));
const resources: MonitoringResource[] = [{id:"r",project_id:"p",resource_name:"minishop:runtime",resource_type:"docker_container",prometheus_job:"docker-containers",environment:"local",status:"unknown",created_at:"2026-11-23"}];
const state = {resource_id:"r",revision:7,requested_mode:"manual",effective_state:"pausing",configuration_conflict:false,
  original_configuration:{enabled:true,interval_seconds:73},restore_available:true,restored:false,
  monitor:{enabled:false,interval_seconds:73,worker_health:"responsive",prometheus:"healthy",detected_incidents:2,last_success_time:null}};
afterEach(() => {cleanup(); vi.resetAllMocks();});

it("separates requested mode from verified pause and preserves interval in API contract", async () => {
  vi.mocked(api.get).mockResolvedValue({data:state});
  vi.mocked(api.post).mockResolvedValue({data:{...state,requested_mode:"aiops",effective_state:"awaiting_cycle"}});
  render(<DemonstrationMode resources={resources} canManage />);
  await screen.findByText("Requested mode: Manual DevOps");
  expect(screen.getByRole('status').textContent).toBe('Verified backend state: pausing');
  await userEvent.setup().click(screen.getByRole('button',{name:'Intelligent AIOps'}));
  expect(api.post).toHaveBeenCalledWith('/monitoring/resources/r/demonstration-mode',{mode:'aiops',expected_revision:7});
  await screen.findByText('Verified backend state: awaiting_cycle');
});

it("disables mutation controls for viewers", async () => {
  vi.mocked(api.get).mockResolvedValue({data:state});
  render(<DemonstrationMode resources={resources} canManage={false} />);
  await screen.findByText('Requested mode: Manual DevOps');
  for (const button of screen.getAllByRole('button')) expect((button as HTMLButtonElement).disabled).toBe(true);
  expect(api.post).not.toHaveBeenCalled();
});

it("restores only through the backend with the observed revision", async () => {
  vi.mocked(api.get).mockResolvedValue({data:state});
  vi.mocked(api.post).mockResolvedValue({data:{...state,requested_mode:null,restored:true,restore_available:false}});
  render(<DemonstrationMode resources={resources} canManage />);
  await screen.findByText('Original configuration: enabled, 73s');
  await userEvent.setup().click(screen.getByRole('button',{name:'Restore original configuration'}));
  expect(api.post).toHaveBeenCalledWith('/monitoring/resources/r/demonstration-mode',{mode:'restore',expected_revision:7});
  await screen.findByText('Original configuration restored.');
});

it("blocks conflicting changes and never reports stale status after a failed write", async () => {
  vi.mocked(api.get).mockResolvedValue({data:state});
  vi.mocked(api.post).mockRejectedValue(new Error());
  render(<DemonstrationMode resources={resources} canManage />);
  await screen.findByText('Requested mode: Manual DevOps');
  await userEvent.setup().click(screen.getByRole('button',{name:'Intelligent AIOps'}));
  await screen.findByRole('alert');
  expect(screen.getByRole('status').textContent).toBe('Verified backend state: unavailable');
  expect((screen.getByRole('button',{name:'Manual DevOps'}) as HTMLButtonElement).disabled).toBe(true);
});

it("allows manual disable but blocks enable and restoration after a configuration conflict", async () => {
  vi.mocked(api.get).mockResolvedValue({data:{...state,configuration_conflict:true,restore_available:false}});
  render(<DemonstrationMode resources={resources} canManage />);
  await screen.findByRole('alert');
  expect((screen.getByRole('button',{name:'Manual DevOps'}) as HTMLButtonElement).disabled).toBe(false);
  expect((screen.getByRole('button',{name:'Intelligent AIOps'}) as HTMLButtonElement).disabled).toBe(true);
  expect((screen.getByRole('button',{name:'Restore original configuration'}) as HTMLButtonElement).disabled).toBe(true);
});

it("does not let a slow previous resource read replace the selected resource state", async () => {
  let finish!: (value: unknown) => void;
  vi.mocked(api.get).mockImplementationOnce(() => new Promise(resolve => {finish = resolve;}));
  vi.mocked(api.get).mockResolvedValue({data:{...state,resource_id:'other',requested_mode:'aiops',effective_state:'active'}});
  render(<DemonstrationMode resources={[...resources,{...resources[0],id:'other',resource_name:'minishop:other'}]} canManage />);
  await userEvent.setup().selectOptions(screen.getByLabelText('Demonstration resource'),'other');
  await screen.findByText('Requested mode: Intelligent AIOps');
  finish({data:state});
  await waitFor(() => expect(screen.getByRole('status').textContent).toBe('Verified backend state: active'));
});

it("fails closed on initial status failure and performs no calls without resources", async () => {
  const view = render(<DemonstrationMode resources={[]} canManage />);
  expect(api.get).not.toHaveBeenCalled();
  view.unmount();
  vi.mocked(api.get).mockRejectedValue(new Error());
  render(<DemonstrationMode resources={resources} canManage />);
  await screen.findByRole('alert');
  expect(api.post).not.toHaveBeenCalled();
});

it("keeps Manual DevOps available when the worker is disabled", async () => {
  vi.mocked(api.get).mockResolvedValue({data:{...state,monitor:{...state.monitor,enabled:true,worker_enabled:false,state:"runtime_mismatch"}}});
  vi.mocked(api.post).mockResolvedValue({data:{...state,effective_state:"pause_unverified"}});
  render(<DemonstrationMode resources={resources} canManage />);
  await screen.findByText(/global worker is unavailable/);
  await userEvent.click(screen.getByRole("button",{name:"Manual DevOps"}));
  expect(api.post).toHaveBeenCalledWith("/monitoring/resources/r/demonstration-mode",{mode:"manual",expected_revision:7});
  expect(await screen.findByText("Verified backend state: pause_unverified")).toBeTruthy();
});
