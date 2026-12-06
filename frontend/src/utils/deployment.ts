export function deploymentLabel(value: string | undefined): string {
  return value?.trim() || "Local environment";
}

export const DEPLOYMENT_LABEL = deploymentLabel(import.meta.env.VITE_DEPLOYMENT_LABEL);

export function formatResourceName(name: string): string {
  const match = /^([a-zA-Z0-9_.-]+):([a-f0-9]{64})$/.exec(name);
  return match ? `${match[1]}:${match[2].slice(0, 12)}…` : name;
}
