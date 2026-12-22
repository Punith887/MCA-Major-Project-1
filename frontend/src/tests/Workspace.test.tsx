// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import { ThemeSwitch } from "../components/common/Workspace";
import { Sidebar } from "../components/layout/Sidebar";

const user = vi.hoisted(() => ({role: "viewer"}));
vi.mock("../context/AuthContext", () => ({useAuth: () => ({user})}));
afterEach(() => { cleanup(); localStorage.clear(); delete document.documentElement.dataset.theme; });

it("persists the selected theme", () => {
  render(<ThemeSwitch/>);
  fireEvent.click(screen.getByRole("button", {name: "Use dark theme"}));
  expect(document.documentElement.dataset.theme).toBe("dark");
  expect(localStorage.getItem("operations-theme")).toBe("dark");
  fireEvent.click(screen.getByRole("button", {name: "Use light theme"}));
  expect(document.documentElement.dataset.theme).toBe("light");
});

it.each(["viewer", "devops_engineer", "admin"])("scopes compact navigation to %s", role => {
  user.role = role;
  render(<MemoryRouter initialEntries={["/monitoring#projects"]}><Sidebar compact/></MemoryRouter>);
  expect(!!screen.queryByRole("link", {name: "Logs"})).toBe(role === "admin");
  expect(screen.getByRole("link", {name: "Projects & resources"}).getAttribute("aria-current")).toBe("page");
  expect(screen.getByRole("link", {name: "Infrastructure"}).getAttribute("aria-current")).not.toBe("page");
});
