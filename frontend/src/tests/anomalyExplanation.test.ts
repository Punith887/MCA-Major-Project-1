import { expect, it } from "vitest";
import { explainAnomaly } from "../utils/anomalyExplanation";

it("formats actual CPU and bytes without inventing a baseline or cause", () => {
  const explanation = explainAnomaly({ resource: "minishop:runtime", incident_id: "incident",
    detected_features: { cpu_cores: 0.0324, memory_bytes: 64906854 } });
  expect(explanation.cpu).toBe("0.0324 cores");
  expect(explanation.memory).toBe("61.9 MiB");
  expect(explanation.title).toContain("MiniShop");
  expect(explanation.whyUnusual).toContain("No baseline comparison or specific cause");
  expect(explanation.action).toContain("linked incident");
});

it.each([undefined, NaN, Infinity, -1])("does not invent a measurement for %s", (value) => {
  const explanation = explainAnomaly({ resource: "backend:runtime", incident_id: null,
    detected_features: { cpu_cores: value, memory_bytes: value } as Record<string, number> });
  expect(explanation.cpu).toBe("Not recorded");
  expect(explanation.memory).toBe("Not recorded");
  expect(explanation.action).toContain("No incident is linked");
});

it("distinguishes zero from small nonzero observations", () => {
  const explanation = explainAnomaly({ resource: "backend:runtime", incident_id: null,
    detected_features: { cpu_cores: 0, memory_bytes: 1024 } });
  expect(explanation.cpu).toBe("0.0000 cores");
  expect(explanation.memory).toBe("<0.1 MiB");
});
