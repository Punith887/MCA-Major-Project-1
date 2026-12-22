// @vitest-environment jsdom
import {cleanup, render, screen, waitFor} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import {MemoryRouter} from "react-router-dom";
import {afterEach, expect, it, vi} from "vitest";
import {FeaturePage} from "../pages/FeaturePages";
import {api} from "../services/api";

const features = vi.hoisted(() => ({catalog:true, preferences:false, project:false, profile:false, auditProject:false}));
vi.mock("../services/capabilities", () => ({useCapabilities: () => ({available:features})}));
vi.mock("../context/AuthContext", () => ({useAuth: () => ({user:{role:"devops_engineer"}})}));
vi.mock("../services/api", () => ({api:{get:vi.fn(),post:vi.fn()},getApiErrorMessage:()=>"Failed"}));
afterEach(() => {cleanup(); vi.resetAllMocks(); vi.restoreAllMocks();});

it("filters persisted audit entries", async () => {
  vi.mocked(api.get).mockResolvedValue({data:[]});
  render(<FeaturePage title="Audit Logs"/>);
  await screen.findByText("No matching events.");
  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Actor"),"Dev");
  await user.click(screen.getByText("Search"));
  await waitFor(() => expect(api.get).toHaveBeenCalledWith(expect.stringContaining("actor=Dev"),expect.anything()));
});

it("requests one rollback against the displayed head only after confirmation",async () => {
  vi.mocked(api.get).mockImplementation(async path => ({data:path==="/deployments" ?
    ["head","previous"].map(id => ({id,version:id,project_id:"p",environment:"staging",status:"verified"}))
    : {project:"p",rollback:true}}));
  vi.spyOn(window,"confirm").mockReturnValueOnce(false).mockReturnValueOnce(true);
  render(<FeaturePage title="Deployments"/>);
  const user = userEvent.setup();
  const button = await screen.findByText("Request rollback");
  await user.click(button);
  expect(api.post).not.toHaveBeenCalled();
  await user.click(button);
  expect(api.post).toHaveBeenCalledExactlyOnceWith("/management/releases/previous/rollback",null,{params:{expected:"head"}});
});

it("uses only the catalog binding for registration",async () => {
  vi.mocked(api.get).mockImplementation(async path => ({data:path==="/projects" ? [{id:"p",name:"Test"}] :
    path==="/management/applications" ? [{project:"p",service:"docs",runtime:"abc",path:"/health"}] : []}));
  render(<MemoryRouter><FeaturePage title="Settings"/></MemoryRouter>);
  await userEvent.setup().click(await screen.findByText("Verify and register"));
  expect(api.post).toHaveBeenCalledWith("/management/applications/p/docs/abc");
});

it("shows a registered Salon separately from actual release history", async () => {
  vi.mocked(api.get).mockImplementation(async path => ({data:path==="/deployments" ?
    [{id:"r",version:"digest",project_id:"p",environment:"staging",status:"failed"}] :
    {project:"p",deploy:false,catalog:[{name:"Aapka Salon",key:"digest",commit:"sha",registered:true}]}}));
  render(<FeaturePage title="Deployments"/>);
  await screen.findByText("Aapka Salon · Registered");
  await screen.findByText("Aapka Salon · sha");
  await screen.findByText("digest · staging · failed");
  expect((screen.getByText("Approve deployment") as HTMLButtonElement).disabled).toBe(true);
});

it("requests the exact approved build for a second compatible service", async () => {
  const candidate = {name:"Demo Reports",key:"approved",commit:"abc",registered:true,
    repository:"https://github.com/example/reports", image:"ghcr.io/example/reports@sha256:test"};
  vi.mocked(api.get).mockImplementation(async path => ({data:path==="/deployments" ? [] :
    {project:"other",deploy:true,catalog:[candidate]}}));
  vi.spyOn(window,"confirm").mockReturnValueOnce(true);
  render(<FeaturePage title="Deployments"/>);
  expect((await screen.findByText(candidate.repository)).getAttribute("href")).toBe(candidate.repository+"/commit/abc");
  await userEvent.click(screen.getByText("Approve deployment"));
  expect(api.post).toHaveBeenCalledWith("/management/catalog/approved/deploy",null,{params:{expected:undefined}});
});

it("skips absent preferences and retains production controls", async () => {
  vi.mocked(api.get).mockImplementation(async path => ({data:path==="/projects" ? [{id:"p",name:"Test"}] : []}));
  render(<MemoryRouter><FeaturePage title="Settings"/></MemoryRouter>);
  await screen.findByText(/Project preferences are unavailable/);
  expect(screen.queryByText("Save profile")).toBeNull();
  expect(screen.queryByText("Save project")).toBeNull();
  expect(api.get).not.toHaveBeenCalledWith(expect.stringContaining("preferences"),expect.anything());
  expect(api.get).toHaveBeenCalledWith("/remediation/projects/p/control",expect.anything());
});

it("hides the project filter when the server would ignore it", async () => {
  vi.mocked(api.get).mockResolvedValue({data:[]});
  render(<FeaturePage title="Audit Logs"/>);
  await screen.findByText("No matching events.");
  expect(screen.queryByLabelText("Project UUID")).toBeNull();
});
