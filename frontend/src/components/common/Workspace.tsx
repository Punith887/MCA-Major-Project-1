import { Moon, Sun, Network } from "lucide-react";
import { Component, type ReactNode, useState } from "react";

export function ThemeSwitch() {
  const [dark, setDark] = useState(document.documentElement.dataset.theme === "dark");
  const label = dark ? "Use light theme" : "Use dark theme";
  return <button type="button" className="icon-control" title={label} aria-label={label}
    onClick={() => {
      const next = dark ? "light" : "dark";
      document.documentElement.dataset.theme = next;
      localStorage.setItem("operations-theme", next);
      setDark(!dark);
    }}>{dark ? <Sun size={17}/> : <Moon size={17}/>}</button>;
}

export function AccessIntro() {
  return <>
    <div className="absolute right-5 top-4"><ThemeSwitch/></div>
    <aside className="access-intro">
      <Network size={36} className="text-cyan-300"/>
      <p className="mt-6 text-xs font-semibold uppercase tracking-[.2em] text-cyan-300">AIOps Intelligence</p>
      <p className="mt-4 text-4xl font-semibold tracking-tight">Cloud operations</p>
      <p className="mt-4 max-w-sm leading-7 text-slate-300">Monitor infrastructure, investigate incidents and review recovery evidence in one workspace.</p>
    </aside>
  </>;
}

export function Skeleton({label}: {label: string}) {
  return <div role="status" className="panel grid gap-3 p-5">
    <span className="text-sm text-slate-600">{label}</span>
    {[72, 95, 56].map(width => <div key={width} aria-hidden className="h-3 animate-pulse rounded bg-slate-100" style={{width: width+"%"}}/>)}
  </div>;
}

export class WorkspaceBoundary extends Component<{children: ReactNode}> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }

  render() {
    if (!this.state.failed) return this.props.children;
    return <section role="alert" className="panel mx-auto max-w-lg space-y-4 p-6">
      <h2 className="font-semibold">This view could not load</h2>
      <p>Reload to retrieve the latest records. Check activity before repeating any action.</p>
      <button className="primary-button px-4" onClick={() => window.location.reload()}>Reload workspace</button>
    </section>;
  }
}
