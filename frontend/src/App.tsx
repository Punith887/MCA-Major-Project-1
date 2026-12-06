import { Navigate, Route, Routes } from "react-router-dom";
import { ProtectedRoute } from "./components/layout/ProtectedRoute";
import { AppLayout } from "./components/layout/AppLayout";
import AnomaliesPage from "./pages/AnomaliesPage";
import AIInsightsPage from "./pages/AIInsightsPage";
import Dashboard from "./pages/Dashboard";
import { FeaturePage } from "./pages/FeaturePages";
import IncidentsPage from "./pages/IncidentsPage";
import Login from "./pages/Login";
import MonitoringPage from "./pages/MonitoringPage";
import PredictiveAnalyticsPage from "./pages/PredictiveAnalyticsPage";
import LogsPage from "./pages/LogsPage";
import Register from "./pages/Register";
import KnowledgeBasePage from "./pages/KnowledgeBasePage";
import AutonomousOperationsPage from "./pages/AutonomousOperationsPage";

export default function App() {
  return (
    <Routes>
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
    </Routes>
  );
}

