import { DEPLOYMENT_LABEL } from "../../utils/deployment";
import { LogOut, Menu, PanelLeft, ChevronRight } from "lucide-react";
import { ThemeSwitch } from "../common/Workspace";
import { useEffect, useRef, useState } from "react";
import { Outlet, Link, useLocation } from "react-router-dom";
import { useAuth, useSignOutAndNavigate } from "../../context/AuthContext";
import { Sidebar } from "./Sidebar";

const pageTitles: Record<string, string> = {
  "/": "Dashboard",
  "/monitoring": "Infrastructure Monitoring",
  "/logs": "Logs",
  "/anomalies": "Anomaly Detection",
  "/predictions": "Predictive Analytics",
  "/incidents": "Incidents",
  "/ai-insights": "AI Insights",
  "/knowledge": "Knowledge Base",
  "/operations": "Autonomous Operations",
  "/deployments": "Deployments",
  "/audit": "Audit Logs",
  "/settings": "Settings",
};

export function AppLayout() {
  const drawer = useRef<HTMLDialogElement>(null);
  const [compact, setCompact] = useState(localStorage.getItem("compact-nav") === "true");
  const { user } = useAuth();
  const signOutAndNavigate = useSignOutAndNavigate();
  const location = useLocation();

  const title = location.hash === "#projects" && location.pathname === "/monitoring"
    ? "Projects & resources" : pageTitles[location.pathname] ?? "Workspace";
  useEffect(() => {
    document.title = title + " · AIOps Intelligence";
    if (!location.hash) window.scrollTo(0, 0);
  }, [title, location.key, location.hash]);

  return (
    <div className="min-h-screen bg-canvas lg:flex">
      <div className="sticky top-0 hidden h-screen lg:block"><Sidebar compact={compact}/></div>
      <dialog ref={drawer} aria-label="Navigation" className="drawer"
        onClick={event => { if (event.target === drawer.current) drawer.current.close(); }}>
        <div className="relative w-fit">
          <Sidebar onNavigate={() => drawer.current?.close()}/>
          <button className="absolute right-2 top-5 text-white" aria-label="Close navigation"
            onClick={() => drawer.current?.close()}>&times;</button>
        </div>
      </dialog>
      <main className="workspace min-w-0 flex-1" data-page={location.pathname}>
        <header className="bar sticky top-0 z-20 flex h-16 items-center justify-between gap-2 px-3 lg:px-7">
          <div className="flex min-w-0 items-center gap-2">
            <button className="icon-control lg:hidden" aria-label="Open navigation" onClick={() => drawer.current?.showModal()}><Menu size={18}/></button>
            <button className="icon-control hidden lg:block" aria-label={compact ? "Expand navigation" : "Collapse navigation"}
              onClick={() => { localStorage.setItem("compact-nav", String(!compact)); setCompact(!compact); }}><PanelLeft size={17}/></button>
            <Link to="/" className="hidden text-sm text-slate-500 sm:block">Workspace</Link>
            <ChevronRight size={14} className="hidden text-slate-400 sm:block"/>
            <h1 className="truncate text-sm font-semibold">{title}</h1>
          </div>
          <div className="flex shrink-0 items-center gap-2">
            <span className="mr-2 hidden rounded border px-2 py-1 text-xs text-slate-500 xl:block">{DEPLOYMENT_LABEL}</span>
            <ThemeSwitch/>
            <Link to="/settings" aria-label="Profile and settings" className="flex items-center gap-2 rounded-lg px-1">
              <span className="grid h-8 w-8 place-items-center rounded-full bg-blue-50 text-sm font-bold uppercase text-blue-700">{user?.full_name?.slice(0,1)}</span>
              <span className="hidden text-xs sm:block"><strong className="block max-w-32 truncate">{user?.full_name}</strong>
              <span className="capitalize text-slate-500">{user?.role.replaceAll("_"," ")}</span></span>
            </Link>
            <button className="icon-control" title="Sign out" aria-label="Sign out" onClick={signOutAndNavigate}><LogOut size={16}/></button>
          </div>
        </header>
        <div className="surface mx-auto max-w-[1540px] p-3 sm:p-6 lg:p-7"><Outlet/></div>
      </main>
    </div>
  );
}
