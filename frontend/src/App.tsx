import { lazy, Suspense } from "react";
import { Skeleton, WorkspaceBoundary } from "./components/common/Workspace";
﻿import { Navigate, Route, Routes } from "react-router-dom";
import { ProtectedRoute } from "./components/layout/ProtectedRoute";
import { AppLayout } from "./components/layout/AppLayout";
const AnomaliesPage = lazy(() => import("./pages/AnomaliesPage"));
const AIInsightsPage = lazy(() => import("./pages/AIInsightsPage"));
const Dashboard = lazy(() => import("./pages/Dashboard"));
import { FeaturePage } from "./pages/FeaturePages";
const IncidentsPage = lazy(() => import("./pages/IncidentsPage"));
const Login = lazy(() => import("./pages/Login"));
const MonitoringPage = lazy(() => import("./pages/MonitoringPage"));
const PredictiveAnalyticsPage = lazy(() => import("./pages/PredictiveAnalyticsPage"));
const LogsPage = lazy(() => import("./pages/LogsPage"));
const Register = lazy(() => import("./pages/Register"));
const KnowledgeBasePage = lazy(() => import("./pages/KnowledgeBasePage"));
const AutonomousOperationsPage = lazy(() => import("./pages/AutonomousOperationsPage"));

export default function App() {
  return (
    <WorkspaceBoundary><Suspense fallback={<Skeleton label="Loading workspace..."/>}><Routes>
      <Route path="/login" element={<Login />} />
      <Route path="/register" element={<Register />} />
      <Route element={<ProtectedRoute />}>
        <Route element={<AppLayout />}>
          <Route index element={<Dashboard />} />
          <Route path="monitoring" element={<MonitoringPage />} />
          <Route path="logs" element={<LogsPage />} />
          <Route path="anomalies" element={<AnomaliesPage />} />
          <Route path="predictions" element={<PredictiveAnalyticsPage />} />
          <Route path="incidents" element={<IncidentsPage />} />
          <Route path="ai-insights" element={<AIInsightsPage />} />
          <Route path="knowledge" element={<KnowledgeBasePage />} />
          <Route path="operations" element={<AutonomousOperationsPage />} />
          <Route path="deployments" element={<FeaturePage title="Deployments" />} />
          <Route path="audit" element={<FeaturePage title="Audit Logs" />} />
          <Route path="settings" element={<FeaturePage title="Settings" />} />
        </Route>
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes></Suspense></WorkspaceBoundary>
  );
}

