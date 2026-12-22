import { useEffect, useState } from "react";

type Operation = { parameters?: { name: string; in: string }[] };
type Paths = Record<string, Record<string, Operation>>;
const normalize = (path: string) => path.replace(/\{[^}]+\}/g, "{}");

export function capabilities(paths: Paths) {
  const routes = new Map(Object.entries(paths).map(([path, methods]) => [normalize(path), methods]));
  const route = (name: string) => routes.get("/api/management/" + name);
  return {
    comparison: !!route("comparison/{}")?.get,
    archive: !!route("comparison/isolated")?.get,
    preferences: !!route("preferences/{}")?.get,
    savePreferences: !!route("preferences/{}")?.put,
    profile: !!route("profile")?.put,
    project: !!route("projects/{}")?.put,
    catalog: !!route("catalog/{}/{}")?.post,
    auditProject: !!route("audit")?.get?.parameters?.some(p => p.in === "query" && p.name === "project"),
  };
}

export function discoveryError(status: number) {
  if (status === 401) return "Sign in again to check optional features.";
  if (status === 403) return "Permission denied while checking optional features.";
  if (status >= 500) return "Server error while checking optional features.";
  if (!status) return "Network error while checking optional features.";
  return "Unable to verify optional features from the API contract.";
}

type Result = { available?: ReturnType<typeof capabilities>; error?: string };
export async function discover(): Promise<Result> {
  const base = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000/api";
  try {
    const url = new URL(base.replace(/\/api\/?$/, "/openapi.json"), window.location.origin);
    const response = await fetch(url, {signal: AbortSignal.timeout(10000), cache:"no-store"});
    if (!response.ok) return {error: discoveryError(response.status)};
    const schema = await response.json();
    if (!schema?.paths?.["/api/management/audit"]?.get) return {error: discoveryError(422)};
    return {available: capabilities(schema.paths)};
  } catch (error) {
    return {error: discoveryError(error instanceof SyntaxError ? 422 : 0)};
  }
}

// Only the public schema is shared. User permissions and policy still come from the API.
let lookup: Promise<Result> | undefined;
export function useCapabilities() {
  const [result, setResult] = useState<Result>({});
  useEffect(() => {
    let active = true;
    lookup ??= discover();
    lookup.then(value => { if (active) setResult(value); });
    return () => { active = false; };
  }, []);
  return result;
}
