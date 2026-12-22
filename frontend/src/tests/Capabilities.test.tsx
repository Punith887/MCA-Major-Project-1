// @vitest-environment jsdom
import { renderHook, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { capabilities, discoveryError, useCapabilities } from "../services/capabilities";

it("shares one public lookup and disables only missing extensions", async () => {
  const request = vi.fn().mockResolvedValue({ok:true,json:async()=>({paths:{
    "/api/management/audit":{get:{}}, "/api/management/preferences/{id}":{get:{}}
  }})});
  vi.stubGlobal("fetch", request);
  const a = renderHook(useCapabilities);
  const b = renderHook(useCapabilities);
  await waitFor(() => expect(a.result.current.available?.preferences).toBe(true));
  expect(b.result.current.available?.savePreferences).toBe(false);
  expect(b.result.current.available?.comparison).toBe(false);
  expect(request).toHaveBeenCalledTimes(1);
  vi.unstubAllGlobals();
});

it("keeps newer capabilities including project-scoped audit", () => {
  const result = capabilities({
    "/api/management/comparison/{pid}":{get:{}},
    "/api/management/comparison/isolated":{get:{}},
    "/api/management/preferences/{pid}":{get:{},put:{}},
    "/api/management/projects/{pid}":{put:{}},
    "/api/management/profile":{put:{}},
    "/api/management/catalog/{key}/{action}":{post:{}},
    "/api/management/audit":{get:{parameters:[{name:"project",in:"query"}]}}
  });
  expect(Object.values(result).every(Boolean)).toBe(true);
});

it("distinguishes authentication, access, transport, server and invalid schema failures", () => {
  expect(new Set([401,403,0,503,422].map(discoveryError)).size).toBe(5);
});
