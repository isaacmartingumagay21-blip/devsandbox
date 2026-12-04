import React, { useEffect, useState } from "react";
import {
  Briefcase,
  Cpu,
  GraduationCap,
  History,
  LogOut,
  Terminal,
  Zap,
} from "lucide-react";
import { api, clearStoredToken, getStoredToken } from "./api";
import AuthPage from "./components/AuthPage";
import InternWorkbench from "./components/InternWorkbench";
import EnterprisePortal from "./components/EnterprisePortal";
import RoiTelemetryView from "./components/RoiTelemetryView";

export default function App() {
  const [user, setUser] = useState(null);
  const [authChecking, setAuthChecking] = useState(true);

  const [activeTab, setActiveTab] = useState("intern"); // intern | enterprise | roi
  const [status, setStatus] = useState(null);
  const [tasks, setTasks] = useState([]);
  const [labs, setLabs] = useState([]);
  const [selectedTaskId, setSelectedTaskId] = useState("");
  const [launchRequest, setLaunchRequest] = useState({ taskId: "", seq: 0 });
  const [snapshots, setSnapshots] = useState([]);
  const [snapshotMode, setSnapshotMode] = useState(false);
  const [snapshotIdx, setSnapshotIdx] = useState(0);
  const [toast, setToast] = useState(null);

  const showToast = (msg, type = "info") => {
    setToast({ msg, type });
    setTimeout(() => setToast(null), 4500);
  };

  const loadWorkspaceData = async () => {
    try {
      const [tk, lb, sn] = await Promise.all([
        api.getTasks(),
        api.getLabs(),
        api.getSnapshots(),
      ]);
      const taskList = tk.tasks || [];
      setTasks(taskList);
      setLabs(lb.labs || []);
      setSnapshots(sn.snapshots || []);
      if (taskList.length > 0 && !selectedTaskId) {
        setSelectedTaskId(taskList[0].id);
      }
    } catch (err) {
      showToast(`加载业务数据失败：${err.message}`, "error");
    }
  };

  // Boot: check engine status and restore auth session if token exists
  useEffect(() => {
    const boot = async () => {
      try {
        const st = await api.getStatus();
        setStatus(st);
      } catch {
        // Ignore initial status failure
      }
      if (getStoredToken()) {
        try {
          const meRes = await api.me();
          setUser(meRes.user);
          setActiveTab(meRes.user.role === "enterprise" ? "enterprise" : "intern");
          await loadWorkspaceData();
        } catch {
          clearStoredToken();
        }
      }
      setAuthChecking(false);
    };
    boot();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleAuthenticated = async (loggedInUser) => {
    setUser(loggedInUser);
    setSnapshotMode(false);
    setActiveTab(loggedInUser.role === "enterprise" ? "enterprise" : "intern");
    await loadWorkspaceData();
    showToast(
      `欢迎回来，${loggedInUser.display_name}（${
        loggedInUser.role === "enterprise" ? "企业主管视角" : "学生/实习生视角"
      }）`,
      "success"
    );
  };

  const handleLogout = async () => {
    try {
      await api.logout();
    } catch {
      // Ignore network errors during logout
    }
    clearStoredToken();
    sessionStorage.removeItem("devsandbox_active_session_id");
    setUser(null);
    setTasks([]);
    setLabs([]);
    setSelectedTaskId("");
    setSnapshotMode(false);
  };

  const handleTaskCreated = async (newTaskId, inviteCode) => {
    const tk = await api.getTasks();
    setTasks(tk.tasks || []);
    setSelectedTaskId(newTaskId);
    setLaunchRequest((prev) => ({ taskId: newTaskId, seq: prev.seq + 1 }));
    showToast(
      `任务已发布成功（口令 ${inviteCode}）！请点击右上角「退出 / 切换身份」登录学生账号（student / 123456）进行实训答题。`,
      "success"
    );
  };

  if (authChecking) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-50 text-sm font-semibold text-slate-600">
        正在校验登录身份...
      </div>
    );
  }

  if (!user) {
    return <AuthPage status={status} onAuthenticated={handleAuthenticated} />;
  }

  const isEnterprise = user.role === "enterprise";
  const isIntern = user.role === "intern";

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      {/* Top Bar */}
      <header className="z-30 border-b border-slate-200 bg-white/95 backdrop-blur md:sticky md:top-0">
        <div className="mx-auto flex max-w-[1600px] flex-wrap items-center justify-between gap-3 px-4 py-3">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-600 text-white shadow-sm">
              <Terminal className="h-5 w-5" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h1 className="text-lg font-extrabold tracking-tight text-slate-900">
                  职境工坊 DevSandbox
                </h1>
                <span className="hidden rounded-full bg-indigo-50 px-2.5 py-0.5 text-xs font-bold text-indigo-700 sm:inline-block">
                  OPC 企业实训与交付验收
                </span>
              </div>
              <p className="text-xs text-slate-500">
                {status?.engine_mode_label || "正在连接多智能体引擎..."}
              </p>
            </div>
          </div>

          {/* Role-Restricted Main Navigation */}
          <nav className="flex items-center gap-1 rounded-xl bg-slate-100 p-1">
            {isIntern && (
              <button
                onClick={() => setActiveTab("intern")}
                className={`inline-flex items-center gap-1.5 rounded-lg px-4 py-2 text-sm font-bold transition ${
                  activeTab === "intern"
                    ? "bg-white text-slate-900 shadow-sm"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                <Zap className="h-4 w-4 text-indigo-600" />
                实习生实战端
              </button>
            )}
            {isEnterprise && (
              <>
                <button
                  onClick={() => setActiveTab("enterprise")}
                  className={`inline-flex items-center gap-1.5 rounded-lg px-4 py-2 text-sm font-bold transition ${
                    activeTab === "enterprise"
                      ? "bg-white text-slate-900 shadow-sm"
                      : "text-slate-600 hover:text-slate-900"
                  }`}
                >
                  <Briefcase className="h-4 w-4 text-emerald-600" />
                  企业管理与验收端
                </button>
                <button
                  onClick={() => setActiveTab("roi")}
                  className={`inline-flex items-center gap-1.5 rounded-lg px-4 py-2 text-sm font-bold transition ${
                    activeTab === "roi"
                      ? "bg-white text-slate-900 shadow-sm"
                      : "text-slate-600 hover:text-slate-900"
                  }`}
                >
                  <Cpu className="h-4 w-4 text-amber-600" />
                  词元与 ROI 观测台
                </button>
              </>
            )}
          </nav>

          {/* Identity Badge + Snapshot Fallback (intern) + Logout */}
          <div className="flex flex-wrap items-center gap-2">
            {isIntern && (
              <>
                {snapshotMode && snapshots.length > 0 && (
                  <select
                    value={snapshotIdx}
                    onChange={(e) => setSnapshotIdx(Number(e.target.value))}
                    className="rounded-lg border border-amber-300 bg-amber-50 px-2.5 py-1.5 text-xs font-semibold text-amber-900"
                  >
                    {snapshots.map((s, idx) => (
                      <option key={s.snapshot_id} value={idx}>
                        {s.label}
                      </option>
                    ))}
                  </select>
                )}
                <button
                  onClick={() => {
                    setSnapshotMode((v) => !v);
                    setActiveTab("intern");
                  }}
                  className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-2 text-xs font-semibold transition ${
                    snapshotMode
                      ? "border-amber-400 bg-amber-100 text-amber-950"
                      : "border-slate-200 bg-white text-slate-600 hover:bg-slate-50"
                  }`}
                >
                  <History className="h-4 w-4" />
                  {snapshotMode ? "退回实时真跑模式" : "演示兜底（历史录制快照）"}
                </button>
              </>
            )}

            <div
              className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-bold ${
                isEnterprise
                  ? "border-emerald-200 bg-emerald-50 text-emerald-900"
                  : "border-indigo-200 bg-indigo-50 text-indigo-900"
              }`}
            >
              {isEnterprise ? (
                <Briefcase className="h-3.5 w-3.5" />
              ) : (
                <GraduationCap className="h-3.5 w-3.5" />
              )}
              <span>
                {user.display_name} · {isEnterprise ? "企业主管" : "学生/实习生"}
              </span>
            </div>

            <button
              onClick={handleLogout}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-100"
            >
              <LogOut className="h-3.5 w-3.5" />
              退出 / 切换身份
            </button>
          </div>
        </div>
      </header>

      {/* Toast Notification */}
      {toast && (
        <div className="fixed bottom-5 right-5 z-50 max-w-md rounded-xl border border-slate-700 bg-slate-900 px-4 py-3 text-sm font-semibold text-white shadow-lg">
          {toast.msg}
        </div>
      )}

      {/* Role-Aware Main Content */}
      <main className="mx-auto max-w-[1600px] p-4">
        {isIntern && (
          <InternWorkbench
            tasks={tasks}
            currentUser={user}
            selectedTaskId={selectedTaskId}
            onSelectTaskId={setSelectedTaskId}
            launchRequest={launchRequest}
            snapshotMode={snapshotMode}
            activeSnapshot={snapshots[snapshotIdx]}
            onShowToast={showToast}
          />
        )}
        {isEnterprise && (
          <>
            <div className={activeTab === "enterprise" ? "block" : "hidden"}>
              <EnterprisePortal
                labs={labs}
                isActive={activeTab === "enterprise"}
                onTaskCreatedAndLaunch={handleTaskCreated}
                onShowToast={showToast}
              />
            </div>
            <div className={activeTab === "roi" ? "block" : "hidden"}>
              <RoiTelemetryView
                isActive={activeTab === "roi"}
                onShowToast={showToast}
              />
            </div>
          </>
        )}
      </main>
    </div>
  );
}
