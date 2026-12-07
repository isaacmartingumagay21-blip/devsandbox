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
import useAutoRefresh from "./utils/useAutoRefresh";

export default function App() {
  const [user, setUser] = useState(null);
  const [authChecking, setAuthChecking] = useState(true);

  const [activeTab, setActiveTab] = useState("intern"); // intern | enterprise | roi
  const [status, setStatus] = useState(null);
  const [tasks, setTasks] = useState([]);
  const [labs, setLabs] = useState([]);
  const [selectedTaskId, setSelectedTaskId] = useState("");
  const [snapshots, setSnapshots] = useState([]);
  const [snapshotMode, setSnapshotMode] = useState(false);
  const [snapshotIdx, setSnapshotIdx] = useState(0);
  const [toast, setToast] = useState(null);

  useAutoRefresh(async (isCurrent) => {
    const [tk, lb] = await Promise.all([api.getTasks(), api.getLabs()]);
    if (!isCurrent()) return;
    const list = tk.tasks || [];
    setTasks(previous => JSON.stringify(previous) === JSON.stringify(list) ? previous : list);
    setLabs(previous => JSON.stringify(previous) === JSON.stringify(lb.labs || []) ? previous : lb.labs || []);
    setSelectedTaskId(previous => list.some(task => task.id === previous) ? previous : list[0]?.id || "");
  }, Boolean(user));

  useEffect(() => {
    const expired = () => { setUser(null); setTasks([]); setLabs([]); setSelectedTaskId(""); setSnapshotMode(false); };
    const draftFailed = () => showToast("浏览器未能保存草稿，请先保留文本并检查浏览器存储权限或剩余空间。", "error");
    window.addEventListener("devsandbox-auth-expired", expired);
    window.addEventListener("devsandbox-draft-save-failed", draftFailed);
    return () => {
      window.removeEventListener("devsandbox-auth-expired", expired);
      window.removeEventListener("devsandbox-draft-save-failed", draftFailed);
    };
  }, []);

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
    showToast(
      `任务已发布（口令 ${inviteCode}）。可在另一个标签页登录学生账号领取；两个标签页可同时使用。`,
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
    <div className="product-ui min-h-screen bg-[#f5f7fb] text-neutral-900">
      {/* Quiet Developer Top Bar */}
      <header className="app-header relative z-30 border-b border-neutral-200 bg-white">
        <div className="mx-auto flex max-w-[1640px] flex-wrap items-center justify-between gap-3 px-6 py-3 lg:px-10">
          <div className="flex items-center gap-3">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-neutral-900 text-white">
              <Terminal className="h-4 w-4" strokeWidth={1.6} />
            </div>
            <div>
              <h1 className="text-sm font-semibold text-neutral-900">
                职境工坊 DevSandbox
              </h1>
              <p className="hidden text-xs text-neutral-600 sm:block">
                真实企业工单 · 个性化辅导 · 交付能力验证
              </p>
            </div>
          </div>

          {/* Role-Restricted Main Navigation */}
          <nav className="flex items-center gap-1 rounded-lg bg-neutral-100 p-1">
            {isIntern && (
              <button
                onClick={() => setActiveTab("intern")}
                className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
                  activeTab === "intern"
                    ? "bg-white text-neutral-900 shadow-[0_1px_2px_rgba(0,0,0,0.06)]"
                    : "text-neutral-600 hover:text-neutral-900"
                }`}
              >
                <Zap className="h-3.5 w-3.5 text-neutral-600" strokeWidth={1.6} />
                实训工作台
              </button>
            )}
            {isEnterprise && (
              <>
                <button
                  onClick={() => setActiveTab("enterprise")}
                  className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
                    activeTab === "enterprise"
                      ? "bg-white text-neutral-900 shadow-[0_1px_2px_rgba(0,0,0,0.06)]"
                      : "text-neutral-600 hover:text-neutral-900"
                  }`}
                >
                  <Briefcase className="h-3.5 w-3.5 text-neutral-600" strokeWidth={1.6} />
                  任务与审核
                </button>
                <button
                  onClick={() => setActiveTab("roi")}
                  className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
                    activeTab === "roi"
                      ? "bg-white text-neutral-900 shadow-[0_1px_2px_rgba(0,0,0,0.06)]"
                      : "text-neutral-600 hover:text-neutral-900"
                  }`}
                >
                  <Cpu className="h-3.5 w-3.5 text-neutral-600" strokeWidth={1.6} />
                  成本统计
                </button>
              </>
            )}
          </nav>

          {/* Identity + Snapshot Fallback (intern) + Logout */}
          <div className="flex flex-wrap items-center gap-2">
            {isIntern && (
              <>
                {snapshotMode && snapshots.length > 0 && (
                  <select
                    value={snapshotIdx}
                    onChange={(e) => setSnapshotIdx(Number(e.target.value))}
                    className="rounded-lg border border-amber-300 bg-amber-50 px-2.5 py-1.5 text-xs font-medium text-amber-900"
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
                  className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium transition-colors ${
                    snapshotMode
                      ? "border-amber-300 bg-amber-50 text-amber-900"
                      : "border-neutral-200 bg-white text-neutral-600 hover:bg-neutral-50"
                  }`}
                >
                  <History className="h-3.5 w-3.5" strokeWidth={1.6} />
                  {snapshotMode ? "返回实时模式" : "离线快照"}
                </button>
              </>
            )}

            <div className="inline-flex items-center gap-1.5 rounded-lg border border-neutral-200 bg-neutral-50 px-2.5 py-1.5 text-xs font-medium text-neutral-700">
              {isEnterprise ? (
                <Briefcase className="h-3.5 w-3.5 text-neutral-500" strokeWidth={1.6} />
              ) : (
                <GraduationCap className="h-3.5 w-3.5 text-neutral-500" strokeWidth={1.6} />
              )}
              <span>
                {user.display_name} · {isEnterprise ? "企业主管" : "实习生"}
              </span>
            </div>

            <button
              onClick={handleLogout}
              className="inline-flex items-center gap-1.5 rounded-lg border border-neutral-200 bg-white px-2.5 py-1.5 text-xs font-medium text-neutral-600 transition-colors hover:bg-neutral-50 hover:text-neutral-900"
            >
              <LogOut className="h-3.5 w-3.5" strokeWidth={1.6} />
              退出
            </button>
          </div>
        </div>
      </header>

      {/* Quiet Toast Notification */}
      {toast && (
        <div className="fixed bottom-5 right-5 z-50 max-w-md rounded-lg border border-neutral-800 bg-neutral-900 px-4 py-2.5 text-xs font-medium text-white shadow-[0_8px_24px_rgba(0,0,0,0.12)]">
          {toast.msg}
        </div>
      )}

      {/* Role-Aware Main Content */}
      <main className="mx-auto max-w-[1520px] px-4 py-7 sm:px-6 lg:px-10">
        {isIntern && (
          <div className={activeTab === "intern" ? "block" : "hidden"}>
          <InternWorkbench
            tasks={tasks}
            currentUser={user}
            selectedTaskId={selectedTaskId}
            onSelectTaskId={setSelectedTaskId}
            snapshotMode={snapshotMode}
            activeSnapshot={snapshots[snapshotIdx]}
            onShowToast={showToast}
          />
          </div>
        )}
        {isEnterprise && (
          <>
            <div className={activeTab === "enterprise" ? "block" : "hidden"}>
              <EnterprisePortal
                key={user.id}
                currentUser={user}
                labs={labs}
                isActive={activeTab === "enterprise"}
                onTaskCreatedAndLaunch={handleTaskCreated}
                onLabCreated={loadWorkspaceData}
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
