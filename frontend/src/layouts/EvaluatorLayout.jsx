import { initialRequest } from "../utils/initialRequest";
import { useCallback, useEffect, useState } from "react";
import { Outlet } from "react-router-dom";
import EvaluatorSidebar from "../components/evaluator/EvaluatorSidebar";
import EvaluatorNavbar from "../components/evaluator/EvaluatorNavbar";
import { getEventStageStatus, getNotifications } from "../services/evaluatorRepository";

/**
 * Reusable evaluator shell. Kept isolated so the main SA-ZVERSE-AI app can
 * mount these routes under its own layout later without restructuring.
 */
export default function EvaluatorLayout() {
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [stageStatus, setStageStatus] = useState(null);
  const [notifications, setNotifications] = useState([]);
  const [refreshKey, setRefreshKey] = useState(0);

  const loadShellData = useCallback(async () => {
    const [stageResult, notificationsResult] = await Promise.allSettled([
      getEventStageStatus(),
      getNotifications(),
    ]);
    if (stageResult.status === "fulfilled") setStageStatus(stageResult.value);
    if (notificationsResult.status === "fulfilled") setNotifications(notificationsResult.value || []);
  }, []);

  useEffect(() => initialRequest(loadShellData), [loadShellData, refreshKey]);

  return (
    <div className="app-backdrop app-grid min-h-screen text-slate-200">
      <EvaluatorSidebar
        open={sidebarOpen}
        onClose={() => setSidebarOpen(false)}
        stageStatus={stageStatus}
      />
      <div className="flex min-h-screen flex-col lg:pl-64">
        <EvaluatorNavbar
          onOpenSidebar={() => setSidebarOpen(true)}
          notifications={notifications}
          stageStatus={stageStatus}
          onDevControlChange={() => setRefreshKey((k) => k + 1)}
        />
        <main className="mx-auto w-full max-w-[1500px] flex-1 px-4 py-6 sm:px-6 lg:px-8">
          <Outlet context={{ stageStatus, refreshShell: () => setRefreshKey((k) => k + 1) }} />
        </main>
        <footer className="border-t border-blue-400/10 px-4 py-3 text-center text-[11px] text-slate-600 sm:px-6">
          SA-ZVERSE-AI · Official Evaluator Module · Institutional AI Event Platform
        </footer>
      </div>
    </div>
  );
}
