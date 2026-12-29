import { Navigate, Outlet, Route, Routes } from "react-router-dom";
import { Loader2 } from "lucide-react";
import { useEvaluatorAuth } from "../context/useEvaluatorAuth";
import { EvaluatorAuthProvider } from "../context/EvaluatorAuthContext";
import EvaluatorLayout from "../layouts/EvaluatorLayout";
import EvaluatorLogin from "../pages/evaluator/EvaluatorLogin";
import EvaluatorDashboard from "../pages/evaluator/EvaluatorDashboard";
import Level1Evaluation from "../pages/evaluator/Level1Evaluation";
import Level2Ranking from "../pages/evaluator/Level2Ranking";
import EvaluationHistory from "../pages/evaluator/EvaluationHistory";
import "../styles/evaluator.css";

const EVALUATOR_PATHS = {
  login: "/evaluator/login",
  dashboard: "/evaluator/dashboard",
  level1: "/evaluator/level1",
  level1Review: (teamId) => `/evaluator/level1/${teamId}`,
  level2: "/evaluator/level2",
  history: "/evaluator/history",
};

function RequireEvaluatorAuth() {
  const { isAuthenticated, loading } = useEvaluatorAuth();
  if (loading) {
    return (
      <div className="app-backdrop flex min-h-screen items-center justify-center">
        <div className="flex items-center gap-2 text-sm text-violet-300">
          <Loader2 className="h-5 w-5 animate-spin" />
          Verifying evaluator session...
        </div>
      </div>
    );
  }
  if (!isAuthenticated) {
    return <Navigate to={EVALUATOR_PATHS.login} replace />;
  }
  return <Outlet />;
}

/**
 * Isolated evaluator route tree.
 * To integrate into the main SA-ZVERSE-AI application, mount
 * <EvaluatorRoutes /> inside the parent BrowserRouter.
 */
export default function EvaluatorRoutes() {
  return (
    <EvaluatorAuthProvider>
      <div className="evaluator-app">
        <Routes>
          <Route path="login" element={<EvaluatorLogin />} />

          <Route element={<RequireEvaluatorAuth />}>
            <Route element={<EvaluatorLayout />}>
              <Route index element={<Navigate to={EVALUATOR_PATHS.dashboard} replace />} />
              <Route path="dashboard" element={<EvaluatorDashboard />} />
              <Route path="level1" element={<Level1Evaluation />} />
              <Route path="level1/:teamId" element={<Level1Evaluation />} />
              <Route path="level2" element={<Level2Ranking />} />
              <Route path="history" element={<EvaluationHistory />} />
            </Route>
          </Route>

          <Route index element={<Navigate to={EVALUATOR_PATHS.dashboard} replace />} />
          <Route path="*" element={<Navigate to={EVALUATOR_PATHS.dashboard} replace />} />
        </Routes>
      </div>
    </EvaluatorAuthProvider>
  );
}
