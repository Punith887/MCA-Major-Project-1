// Compare the frontend request inventory with a supplied OpenAPI document, offline.
import { readFileSync } from "node:fs";
import assert from "node:assert/strict";
const {paths} = JSON.parse(readFileSync(process.argv[2], "utf8"));
const routes = new Map(Object.entries(paths).map(([p,m]) => [p.replace(/\{[^}]+\}/g, ":"),m]));
const required = {
  get: `auth/me dashboard/overview incidents deployments projects anomalies logs
    monitoring/resources monitoring/host-metrics monitoring/container-metrics
    monitoring/resources/:/automatic-detection monitoring/resources/:/demonstration-mode
    predictions/host predictions/minishop predictions/automatic/status predictions/automatic/alerts
    incidents/:/explanation knowledge/articles knowledge/articles/: knowledge/incidents/:/related
    remediation/context remediation/proposals remediation/executions remediation/projects/:/control
    management/audit management/evidence management/integration management/applications admin/users`,
  post: `auth/login auth/register projects anomalies/detect monitoring/resources monitoring/container-resources
    monitoring/resources/:/automatic-detection monitoring/resources/:/demonstration-mode
    monitoring/resources/:/demonstration-fault monitoring/resources/:/http-detect predictions/automatic/config
    incidents/:/insights incidents/:/acknowledge incidents/:/resolve incidents/:/simulation-plans
    incidents/:/simulation-plans/:/approve knowledge/articles knowledge/articles/:/archive
    remediation/projects/:/control remediation/projects/:/autonomy remediation/projects/:/reconcile
    remediation/proposals remediation/proposals/:/decision remediation/proposals/:/execute
    management/applications/:/:/: management/releases/:/verify management/releases/:/rollback`,
  patch: "knowledge/articles/:",
  put: "management/users/:",
};
let count = 0;
for (const [method,list] of Object.entries(required)) {
  for (const path of list.split(/\s+/)) {
    assert(routes.get("/api/"+path)?.[method], method+" "+path);
    count++;
  }
}
console.log(count, "required method/path pairs verified");
for (const item of ["get comparison/isolated","get comparison/:","get preferences/:","put preferences/:","put projects/:","put profile","post catalog/:/:"]) {
  const [method,path] = item.split(" ");
  console.log(item, routes.get("/api/management/"+path)?.[method] ? "available" : "gated");
}
const audit = paths["/api/management/audit"].get.parameters.map(p=>p.name);
assert(["before","actor","action","q"].every(k=>audit.includes(k)));
console.log("audit project filter",audit.includes("project")?"available":"gated");
