import { Skeleton } from "./Workspace";

export function LoadingScreen({ label = "Loading your workspace..." }: { label?: string }) {
  return <div className="mx-auto max-w-xl px-4 pt-24"><Skeleton label={label}/></div>;
}
