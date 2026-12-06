import { describe, expect, it } from "vitest";
import { deploymentLabel, formatResourceName } from "../utils/deployment";

describe("deployment labels and display-only resource identities", () => {
  it("uses the configured environment and a neutral local default", () => {
    expect(deploymentLabel(" GCP private environment ")).toBe("GCP private environment");
    expect(deploymentLabel(" ")).toBe("Local environment");
    expect(deploymentLabel(undefined)).toBe("Local environment");
  });
  it("shortens only full container identifiers without mutating API identity", () => {
    const full = "minishop:" + "a".repeat(64);
    expect(formatResourceName(full)).toBe("minishop:" + "a".repeat(12) + "…");
    expect(full).toHaveLength(73);
    expect(formatResourceName("node-exporter")).toBe("node-exporter");
    expect(formatResourceName("minishop:invalid")).toBe("minishop:invalid");
  });
});
