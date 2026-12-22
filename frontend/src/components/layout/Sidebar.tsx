import { DEPLOYMENT_LABEL } from "../../utils/deployment";
import {
  Activity,
  AlertTriangle,
  BarChart3,
  BookOpen,
  Boxes,
  BrainCircuit,
  ChevronLeft,
  CircleGauge,
  FolderKanban,
  Cloud,
  LayoutDashboard,
  ScrollText,
  Settings,
  ShieldCheck,
  Workflow,
} from "lucide-react";
import { useAuth } from "../../context/AuthContext";
import { NavLink, useLocation } from "react-router-dom";

const sections = [
  {
    label: "WORKSPACE",
    items: [
      { label: "Dashboard", to: "/", icon: LayoutDashboard },
      { label: "Infrastructure", to: "/monitoring", icon: Boxes },
      { label: "Logs", to: "/logs", icon: ScrollText },
      { label: "Anomaly Detection", to: "/anomalies", icon: Activity },
      { label: "Predictive Analytics", to: "/predictions", icon: BarChart3 },
      { label: "Incidents", to: "/incidents", icon: AlertTriangle },
    ],
  },
  {
    label: "INTELLIGENCE",
    items: [
      { label: "AI Insights", to: "/ai-insights", icon: BrainCircuit },
      { label: "Knowledge Base", to: "/knowledge", icon: BookOpen },
      { label: "Autonomous Operations", to: "/operations", icon: Workflow },
    ],
  },
  {
    label: "MANAGEMENT",
    items: [
      { label: "Projects & resources", to: "/monitoring#projects", icon: FolderKanban },
      { label: "Deployments", to: "/deployments", icon: Cloud },
      { label: "Audit Logs", to: "/audit", icon: ShieldCheck },
      { label: "Settings", to: "/settings", icon: Settings },
    ],
  },
];

export function Sidebar({ onNavigate, compact }: { compact?: boolean; onNavigate?: () => void }) {
  const { user } = useAuth();
  const { hash } = useLocation();
  const matches = (to: string) => !to.startsWith("/monitoring") || to.endsWith("#projects") === (hash === "#projects");
  return (
    <aside data-compact={compact} className="rail flex h-screen w-[242px] shrink-0 flex-col bg-sidebar text-slate-300">
      <div className="flex h-16 items-center gap-3 border-b border-white/[0.08] px-5">
        <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-brand text-white">
          <CircleGauge size={20} />
        </div>
        <div>
          <p className="text-sm font-semibold tracking-wide text-white">AIOps Intelligence</p>
          <p className="mt-0.5 text-[10px] uppercase tracking-[0.16em] text-slate-400">
            Operations platform
          </p>
        </div>
      </div>
      <nav className="custom-scrollbar flex-1 space-y-4 overflow-y-auto px-3 py-6">
        {sections.map((section) => (
          <div key={section.label}>
            <p className="mb-2 px-3 text-[10px] font-semibold tracking-[0.16em] text-slate-400">
              {section.label}
            </p>
            <div className="space-y-1">
              {section.items.filter(item => item.to !== "/logs" || user?.role === "admin").map(({ label, to, icon: Icon }) => (
                <NavLink
                  key={to}
                  title={label}
                  aria-label={label}
                  aria-current={matches(to) ? "page" : false}
                  to={to}
                  end={to === "/"}
                  onClick={onNavigate}
                  className={({ isActive }) =>
                    `group flex items-center gap-3 rounded-lg px-3 py-2 text-[13px] transition-colors ${
                      isActive && matches(to)
                        ? "rail-active font-medium text-white"
                        : "text-slate-400 hover:bg-white/[0.05] hover:text-slate-100"
                    }`
                  }
                >
                  {({ isActive }) => (
                    <>
                      <Icon size={17} className={isActive && matches(to) ? "text-blue-300" : "text-slate-400"} />
                      <span className="flex-1">{label}</span>
                      {isActive && matches(to) && <ChevronLeft size={14} className="rotate-180 text-blue-300" />}
                    </>
                  )}
                </NavLink>
              ))}
            </div>
          </div>
        ))}
      </nav>
      <div className="border-t border-white/[0.08] p-4">
        <div className="rounded-xl border border-white/[0.07] bg-white/[0.035] p-3">
          <div className="flex items-center gap-2 text-xs font-medium text-slate-300">

            {DEPLOYMENT_LABEL}
          </div>
          <p className="mt-1.5 pl-4 text-[11px] leading-4 text-slate-400">
            Container telemetry in Infrastructure
          </p>
        </div>
      </div>
    </aside>
  );
}
