// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import DemonstrationFault from "../components/DemonstrationFault";
import { api } from "../services/api";

vi.mock("../services/api", () => ({ api: { post: vi.fn() }, getApiErrorMessage: () => "Outcome unconfirmed" }));
afterEach(() => { cleanup(); vi.resetAllMocks(); });

it("does not contact controls automatically and denies viewers", () => {
  render(<DemonstrationFault resourceId="r" canManage={false} />);
  expect(api.post).not.toHaveBeenCalled();
  for (const button of screen.getAllByRole("button")) expect((button as HTMLButtonElement).disabled).toBe(true);
});

it("shows actual HTTP status without claiming detection or recovery", async () => {
  vi.mocked(api.post).mockResolvedValue({ data: { action: "probe", http_status: 500, detector_checkpoint: null } });
  render(<DemonstrationFault resourceId="r" canManage />);
  await userEvent.setup().click(screen.getByRole("button", { name: "Send one probe" }));
  await screen.findByText("Actual probe HTTP status: 500");
  expect(api.post).toHaveBeenCalledWith("/monitoring/resources/r/demonstration-fault", { action: "probe" });
  expect(screen.queryByText(/Probe recovery: verified/)).toBeNull();
});

it("keeps stop usable during an unconfirmed request", async () => {
  vi.mocked(api.post).mockImplementationOnce(() => new Promise(() => {}));
  vi.mocked(api.post).mockResolvedValue({ data: { action: "stop", armed: false, detector_checkpoint: null } });
  render(<DemonstrationFault resourceId="r" canManage />);
  const user = userEvent.setup();
  await user.click(screen.getByRole("button", { name: "Arm for 60 seconds" }));
  await user.click(screen.getByRole("button", { name: "Start sustained checkout fault" }));
  expect(api.post).not.toHaveBeenCalled();
  await user.click(screen.getByRole("button", { name: "Read fault status" }));
  expect((screen.getByRole("button", { name: "Stop fault" }) as HTMLButtonElement).disabled).toBe(false);
  await user.click(screen.getByRole("button", { name: "Stop fault" }));
  await screen.findByText(/Last confirmed armed state: disarmed/);
});
