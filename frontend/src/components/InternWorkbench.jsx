import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  AlertTriangle,
  Award,
  Bot,
  CheckCircle2,
  Clock,
  Code2,
  Cpu,
  Flame,
  HelpCircle,
  Lock,
  Play,
  RotateCcw,
  Send,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Terminal,
  User,
} from "lucide-react";
import { api } from "../api";
import CertificateModal from "./CertificateModal";
import { renderInlineCode } from "../utils/inlineCode";

const SESSION_STORAGE_KEY = "devsandbox_active_session_id";

const QUICK_QUESTIONS_BY_LAB = {
  lab_concurrency_hotfix: [
    "并发上限和失败返回值要求是什么？",
    "为什么现有代码会出现负库存超卖？",
    "这个任务有哪些一票否决红线？",
  ],
  lab_sqli_redaction: [
    "status_filter 为空时怎么返回？",
    "手机号脱敏具体要求是什么格式？",
    "这个任务有哪些一票否决红线？",
  ],
  lab_ratelimit_api: [
    "限流阈值和超限返回码是多少？",
    "退款支持多少天、拆封能退吗？",
    "遇到负数或非法输入怎么处理？",
  ],
};

export default function InternWorkbench({
  tasks,
  currentUser,
  selectedTaskId,
  onSelectTaskId,
  launchRequest,
  snapshotMode,
  activeSnapshot,
  onShowToast,
}) {
  const [internName, setInternName] = useState(currentUser?.display_name || "李同学");
  const [session, setSession] = useState(null);
  const [mySessions, setMySessions] = useState([]);
  const [inviteCodeInput, setInviteCodeInput] = useState("");
  const [loadingInvite, setLoadingInvite] = useState(false);
  const [code, setCode] = useState("");
  const [chatInput, setChatInput] = useState("");
  const [loadingSubmit, setLoadingSubmit] = useState(false);
  const [loadingChat, setLoadingChat] = useState(false);
  const [loadingHint, setLoadingHint] = useState(false);
  const [loadingQA, setLoadingQA] = useState(false);
  const [elapsedSubmitSec, setElapsedSubmitSec] = useState(0);
  const [elapsedQASec, setElapsedQASec] = useState(0);
  const [pasteCount, setPasteCount] = useState(0);

  // Anti-copypaste Q&A state
  const [qaQuestions, setQaQuestions] = useState([]);
  const [qaAnswers, setQaAnswers] = useState({});
  const [qaActiveIdx, setQaActiveIdx] = useState(0);
  const [qaSecondsLeft, setQaSecondsLeft] = useState(90);
  const [qaStarted, setQaStarted] = useState(false);
  const [qaElapsedMap, setQaElapsedMap] = useState({});
  const [qaTimedOutMap, setQaTimedOutMap] = useState({});

  const [certOpen, setCertOpen] = useState(false);
  const chatEndRef = useRef(null);
  const gutterRef = useRef(null);
  const initializedRef = useRef(false);

  // Save active session_id to sessionStorage so refresh restores current work
  useEffect(() => {
    if (session?.session_id) {
      sessionStorage.setItem(SESSION_STORAGE_KEY, session.session_id);
    }
  }, [session?.session_id]);

  const loadMySessions = async () => {
    try {
      const res = await api.getMySessions();
      const list = res.sessions || [];
      setMySessions(list);
      return list;
    } catch {
      return [];
    }
  };

  // Restore saved session or most recent historical session on first mount; otherwise start first task
  useEffect(() => {
    if (initializedRef.current || tasks.length === 0 || snapshotMode) return;
    initializedRef.current = true;

    const bootSession = async () => {
      const historyList = await loadMySessions();
      const savedId = sessionStorage.getItem(SESSION_STORAGE_KEY);
      if (savedId) {
        try {
          const restored = await api.getSession(savedId);
          setSession(restored);
          setCode(restored.current_code || "");
          setInternName(restored.intern_name || currentUser?.display_name || "李同学");
          onSelectTaskId?.(restored.task_id);
          if (restored.qa_questions?.length > 0 && !restored.qa_evaluation?.understanding_score) {
            setQaQuestions(restored.qa_questions);
          }
          return;
        } catch {
          sessionStorage.removeItem(SESSION_STORAGE_KEY);
        }
      }
      if (historyList.length > 0) {
        try {
          const latestRestored = await api.getSession(historyList[0].session_id);
          setSession(latestRestored);
          setCode(latestRestored.current_code || "");
          setInternName(latestRestored.intern_name || currentUser?.display_name || "李同学");
          onSelectTaskId?.(latestRestored.task_id);
          if (latestRestored.qa_questions?.length > 0 && !latestRestored.qa_evaluation?.understanding_score) {
            setQaQuestions(latestRestored.qa_questions);
          }
          return;
        } catch {
          // Fall through to starting a new session
        }
      }
      const targetId = selectedTaskId || tasks[0].id;
      await handleStartSession(targetId, currentUser?.display_name || internName);
    };
    bootSession();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tasks.length, snapshotMode]);

  // Start a new session explicitly when Enterprise dispatches a task
  useEffect(() => {
    if (launchRequest?.seq > 0 && launchRequest.taskId) {
      handleStartSession(launchRequest.taskId, internName);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [launchRequest?.seq]);

  useEffect(() => {
    if (chatEndRef.current) {
      chatEndRef.current.scrollIntoView({ behavior: "smooth" });
    }
  }, [session?.messages?.length]);

  // 90s per-question countdown timer for targeted Q&A
  useEffect(() => {
    if (!qaStarted || qaQuestions.length === 0) return;
    if (qaSecondsLeft <= 0) {
      const q = qaQuestions[qaActiveIdx];
      if (q) {
        setQaTimedOutMap((prev) => ({ ...prev, [q.id]: true }));
      }
      return;
    }
    const timer = setInterval(() => {
      setQaSecondsLeft((s) => Math.max(0, s - 1));
    }, 1000);
    return () => clearInterval(timer);
  }, [qaStarted, qaSecondsLeft, qaActiveIdx, qaQuestions]);

  // Honest elapsed-time timers for long multi-agent calls
  useEffect(() => {
    if (!loadingSubmit) {
      setElapsedSubmitSec(0);
      return;
    }
    setElapsedSubmitSec(0);
    const t = setInterval(() => setElapsedSubmitSec((s) => s + 1), 1000);
    return () => clearInterval(t);
  }, [loadingSubmit]);

  useEffect(() => {
    if (!loadingQA) {
      setElapsedQASec(0);
      return;
    }
    setElapsedQASec(0);
    const t = setInterval(() => setElapsedQASec((s) => s + 1), 1000);
    return () => clearInterval(t);
  }, [loadingQA]);

  const handleStartSession = async (taskId = selectedTaskId, name = internName) => {
    if (!taskId) return;
    try {
      const data = await api.startSession(taskId, name);
      setSession(data);
      setCode(data.current_code || "");
      setPasteCount(0);
      setQaQuestions([]);
      setQaAnswers({});
      setQaStarted(false);
      setQaActiveIdx(0);
      setQaSecondsLeft(90);
      loadMySessions();
    } catch (err) {
      onShowToast?.(err.message, "error");
    }
  };

  const handleSwitchHistorySession = async (histSessionId) => {
    if (!histSessionId) return;
    try {
      const restored = await api.getSession(histSessionId);
      setSession(restored);
      setCode(restored.current_code || "");
      onSelectTaskId?.(restored.task_id);
      setPasteCount(0);
      setQaQuestions(restored.qa_questions || []);
      setQaStarted(false);
      onShowToast?.(`已切换至历史实训记录：${restored.task_title}`, "info");
    } catch (err) {
      onShowToast?.(err.message, "error");
    }
  };

  const handleEnterByInviteCode = async (e) => {
    e?.preventDefault();
    const trimmed = inviteCodeInput.trim();
    if (!trimmed || loadingInvite) return;
    setLoadingInvite(true);
    try {
      const res = await api.getTaskByCode(trimmed);
      const task = res.task;
      onSelectTaskId?.(task.id);
      await handleStartSession(task.id, currentUser?.display_name || internName);
      setInviteCodeInput("");
      onShowToast?.(`口令 [${task.invite_code}] 验证成功，已进入：${task.title}`, "success");
    } catch (err) {
      onShowToast?.(err.message, "error");
    } finally {
      setLoadingInvite(false);
    }
  };

  const sendChatMessage = async (msg) => {
    if (!msg.trim() || !session || loadingChat) return;
    setLoadingChat(true);
    try {
      const res = await api.sendChat(session.session_id, msg.trim());
      setSession((prev) => ({
        ...prev,
        messages: res.messages,
        telemetry: res.telemetry,
        current_step_idx: Math.max(prev.current_step_idx || 0, 1),
      }));
    } catch (err) {
      onShowToast?.(err.message, "error");
    } finally {
      setLoadingChat(false);
    }
  };

  const handleSendChat = async (e) => {
    e?.preventDefault();
    if (!chatInput.trim() || !session || loadingChat) return;
    const msg = chatInput.trim();
    setChatInput("");
    await sendChatMessage(msg);
  };

  const handleHint = async (level) => {
    if (!session || loadingHint) return;
    setLoadingHint(true);
    try {
      const res = await api.requestHint(session.session_id, level, code);
      setSession((prev) => ({
        ...prev,
        messages: res.messages,
        telemetry: res.telemetry,
        hint_level_used: Math.max(prev.hint_level_used || 0, level),
      }));
    } catch (err) {
      onShowToast?.(err.message, "error");
    } finally {
      setLoadingHint(false);
    }
  };

  const handleSubmitCode = async () => {
    if (!session || loadingSubmit) return;
    setLoadingSubmit(true);
    try {
      const updated = await api.submitCode(session.session_id, code, pasteCount);
      setSession(updated);
      setPasteCount(0);
      loadMySessions();
      onShowToast?.(
        updated.latest_submission?.sandbox_passed
          ? "隔离测试全绿通过！请完成防代写靶向追问以生成交付凭证。"
          : `本轮综合评分 ${updated.latest_score} 分，已定位缺陷请按右侧提示修复。`,
        updated.latest_submission?.sandbox_passed ? "success" : "info"
      );
    } catch (err) {
      onShowToast?.(err.message, "error");
    } finally {
      setLoadingSubmit(false);
    }
  };

  const handleGenerateQA = async () => {
    if (!session || loadingQA) return;
    setLoadingQA(true);
    try {
      const res = await api.generateTargetedQA(session.session_id);
      setQaQuestions(res.questions || []);
      setQaAnswers({});
      setQaActiveIdx(0);
      setQaSecondsLeft(90);
      setQaElapsedMap({});
      setQaTimedOutMap({});
      setQaStarted(true);
      setSession((prev) => ({ ...prev, qa_questions: res.questions, telemetry: res.telemetry }));
    } catch (err) {
      onShowToast?.(err.message, "error");
    } finally {
      setLoadingQA(false);
    }
  };

  const handleNextOrSubmitQA = async () => {
    const q = qaQuestions[qaActiveIdx];
    const used = 90 - qaSecondsLeft;
    const nextElapsed = { ...qaElapsedMap, [q.id]: used };
    setQaElapsedMap(nextElapsed);

    if (qaActiveIdx < qaQuestions.length - 1) {
      setQaActiveIdx((i) => i + 1);
      setQaSecondsLeft(90);
      return;
    }

    setLoadingQA(true);
    try {
      const payload = qaQuestions.map((item) => ({
        id: item.id,
        answer: qaAnswers[item.id] || "",
        elapsed_sec: nextElapsed[item.id] ?? 0,
        timed_out: Boolean(qaTimedOutMap[item.id]),
      }));
      const updated = await api.submitTargetedQA(session.session_id, payload, pasteCount);
      setSession(updated);
      setQaStarted(false);
      setPasteCount(0);
      loadMySessions();
      onShowToast?.("靶向追问评估完成，已生成可信交付评估报告！", "success");
    } catch (err) {
      onShowToast?.(err.message, "error");
    } finally {
      setLoadingQA(false);
    }
  };

  const lineNumbers = useMemo(() => {
    const count = Math.max(1, code.split("\n").length);
    return Array.from({ length: count }, (_, idx) => `L${String(idx + 1).padStart(3, "0")}`);
  }, [code]);

  // Snapshot fallback mode rendering
  if (snapshotMode && activeSnapshot) {
    const snap = activeSnapshot;
    const stages = Object.keys(snap.stage_scores || {});
    return (
      <div className="space-y-4">
        <div className="rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-900">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-bold">
              ⚠️ 当前显示：{snap.snapshot_notice} — {snap.label}
            </span>
            <button
              onClick={() => setCertOpen(true)}
              className="rounded-lg bg-amber-600 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-amber-700"
            >
              查看快照能力凭证
            </button>
          </div>
        </div>

        <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
          <div className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <h3 className="flex items-center gap-2 text-base font-bold text-slate-900">
              <Terminal className="h-4 w-4 text-indigo-600" />
              快照隔离压测结果
            </h3>
            <div
              className={`rounded-lg border p-3 font-mono text-xs leading-relaxed ${
                snap.sandbox_summary?.passed
                  ? "border-emerald-200 bg-emerald-50 text-emerald-900"
                  : "border-rose-200 bg-rose-50 text-rose-900"
              }`}
            >
              {snap.sandbox_summary?.stdout}
            </div>
            <div className="space-y-2">
              <div className="text-xs font-semibold text-slate-600">阶段加权得分：</div>
              {stages.map((s) => (
                <div key={s} className="flex items-center justify-between text-sm">
                  <span className="text-slate-700">
                    {s}（权重 {snap.stage_weights?.[s]}%）
                  </span>
                  <span className="font-bold text-slate-900">{snap.stage_scores?.[s]} 分</span>
                </div>
              ))}
            </div>
          </div>

          <div className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <h3 className="flex items-center gap-2 text-base font-bold text-slate-900">
              <ShieldAlert className="h-4 w-4 text-rose-600" />
              双维透明体检单（快照）
            </h3>
            <div className="flex items-baseline justify-between rounded-lg bg-slate-50 p-3">
              <div>
                <div className="text-xs text-slate-500">综合加权得分</div>
                <div className="text-2xl font-extrabold text-slate-900">
                  {snap.weighted_score} 分
                </div>
              </div>
              {snap.score_delta ? (
                <span className="rounded-full bg-emerald-100 px-3 py-1 text-xs font-bold text-emerald-800">
                  {snap.prev_score} → {snap.weighted_score} (+{snap.score_delta})
                </span>
              ) : (
                <span className="rounded-full bg-rose-100 px-3 py-1 text-xs font-bold text-rose-800">
                  红线阻断不可交付
                </span>
              )}
            </div>
            <div className="space-y-2">
              {(snap.project_defects || []).map((d, i) => (
                <div key={i} className="rounded-lg border border-slate-200 p-2.5 text-xs">
                  <div className="flex items-center gap-1.5 font-semibold text-slate-900">
                    <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono">
                      L{String(d.line).padStart(3, "0")}
                    </span>
                    <span className="text-rose-700">[{d.rule_code}]</span>
                    <span>{d.title}</span>
                  </div>
                  <p className="mt-1 leading-relaxed text-slate-600">{d.plain_explanation}</p>
                </div>
              ))}
            </div>
          </div>

          <div className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <h3 className="flex items-center gap-2 text-base font-bold text-slate-900">
              <Cpu className="h-4 w-4 text-indigo-600" />
              玻璃盒词元观测（快照）
            </h3>
            <div className="grid grid-cols-2 gap-2.5 text-xs">
              <div className="rounded-lg bg-slate-50 p-3">
                <div className="text-slate-500">累计缓存命中率</div>
                <div className="text-xl font-bold text-indigo-700">
                  {Math.round((snap.telemetry?.cumulative_cache_hit_rate || 0) * 100)}%
                </div>
              </div>
              <div className="rounded-lg bg-slate-50 p-3">
                <div className="text-slate-500">0 词元门禁省下</div>
                <div className="text-xl font-bold text-emerald-700">
                  {snap.telemetry?.saved_gate_tokens || 0} Tok
                </div>
              </div>
              <div className="col-span-2 rounded-lg bg-slate-50 p-3">
                <div className="text-slate-500">单轮推理花费 / 路由模型</div>
                <div className="mt-0.5 text-sm font-semibold text-slate-900">
                  ¥{snap.telemetry?.cost_cny} · {snap.telemetry?.model}
                </div>
              </div>
            </div>
          </div>
        </div>

        <CertificateModal open={certOpen} onClose={() => setCertOpen(false)} data={snap} />
      </div>
    );
  }

  const latestSub = session?.latest_submission;
  const review = latestSub?.agent_review || {};
  const gate = session?.latest_report?.delivery_gate || {};
  const scoreDelta = session?.latest_report?.score_delta || {};
  const telemetry = session?.telemetry || {};
  const budgetRatio = session
    ? Math.min(100, Math.round(((telemetry.total_cost_cny || 0) / (session.budget_cny || 1)) * 100))
    : 0;
  const currentDefects = review.project_defects || [];
  const personalGaps = review.personal_gaps || [];
  const hasInternChatted = (session?.messages || []).some((m) => m.role === "intern");
  const quickQuestions = QUICK_QUESTIONS_BY_LAB[session?.lab_id] || QUICK_QUESTIONS_BY_LAB.lab_concurrency_hotfix;

  const certData = session
    ? {
        session_id: session.session_id,
        intern_name: session.intern_name,
        task_title: session.task_title,
        lab_id: session.lab_id,
        latest_score: session.latest_score,
        delivery_gate: gate,
        stage_scores: review.stage_scores || {},
        project_defects: currentDefects,
        personal_gaps: personalGaps,
        redline_violations: latestSub?.redline_violations || [],
        sandbox_output: latestSub?.sandbox_output || {},
        certificate: session.latest_report?.certificate || {},
      }
    : null;

  return (
    <div className="space-y-4">
      {/* Top Session Control + Adaptive Pipeline */}
      <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 pb-3">
          <div className="flex flex-wrap items-center gap-2.5">
            <select
              value={selectedTaskId}
              onChange={(e) => {
                onSelectTaskId(e.target.value);
                handleStartSession(e.target.value, currentUser?.display_name || internName);
              }}
              className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-800 focus:border-indigo-500 focus:outline-none"
            >
              {tasks.map((t) => (
                <option key={t.id} value={t.id}>
                  [{t.state_label}] {t.title}
                </option>
              ))}
            </select>

            <span className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-bold text-slate-700">
              实名考生：{currentUser?.display_name || internName}
              {currentUser?.org_name ? ` · ${currentUser.org_name}` : ""}
            </span>

            <button
              onClick={() => handleStartSession(selectedTaskId, currentUser?.display_name || internName)}
              className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-3.5 py-2 text-xs font-semibold text-white hover:bg-slate-800"
            >
              <Play className="h-3.5 w-3.5" />
              开启新实训会话
            </button>

            {/* Invite Code Entry */}
            <form onSubmit={handleEnterByInviteCode} className="flex items-center gap-1.5">
              <input
                type="text"
                value={inviteCodeInput}
                onChange={(e) => setInviteCodeInput(e.target.value)}
                placeholder="输入考核口令如 HOTFIX-101"
                className="w-44 rounded-lg border border-slate-300 px-2.5 py-2 font-mono text-xs text-slate-800 uppercase focus:border-indigo-500 focus:outline-none"
              />
              <button
                type="submit"
                disabled={loadingInvite}
                className="rounded-lg border border-indigo-200 bg-indigo-50 px-3 py-2 text-xs font-bold text-indigo-700 hover:bg-indigo-100 disabled:opacity-50"
              >
                {loadingInvite ? "核验中..." : "凭口令入场"}
              </button>
            </form>

            {/* My Historical Sessions Selector */}
            {mySessions.length > 0 && (
              <select
                value={session?.session_id || ""}
                onChange={(e) => handleSwitchHistorySession(e.target.value)}
                className="max-w-xs rounded-lg border border-slate-300 bg-white px-2.5 py-2 text-xs font-medium text-slate-700"
              >
                {mySessions.map((ms) => {
                  const tag =
                    ms.supervisor_decision === "approved"
                      ? "已准予交付"
                      : ms.supervisor_decision === "rejected"
                      ? "已退回补强"
                      : "待终审";
                  return (
                    <option key={ms.session_id} value={ms.session_id}>
                      记录：{ms.task_title} | {ms.latest_score ?? "--"}分 | {tag}
                    </option>
                  );
                })}
              </select>
            )}
          </div>

          {session && (
            <div className="flex flex-wrap items-center gap-3 text-xs">
              <span
                className={`inline-flex items-center gap-1 rounded-full px-3 py-1.5 font-semibold ${
                  session.mode === "exam"
                    ? "bg-rose-100 text-rose-800"
                    : "bg-indigo-100 text-indigo-800"
                }`}
              >
                {session.mode === "exam" ? (
                  <>
                    <Lock className="h-3.5 w-3.5" /> 考核态 · 闭卷锁提示
                  </>
                ) : (
                  <>
                    <Sparkles className="h-3.5 w-3.5" /> 训练态 · 3级提示开启
                  </>
                )}
              </span>

              <div className="flex items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5">
                <span className="text-slate-600">词元预算:</span>
                <div className="h-2 w-24 overflow-hidden rounded-full bg-slate-200">
                  <div
                    className={`h-full ${budgetRatio >= 85 ? "bg-rose-500" : "bg-emerald-500"}`}
                    style={{ width: `${Math.max(4, budgetRatio)}%` }}
                  />
                </div>
                <span className="font-mono font-semibold text-slate-800">
                  ¥{(telemetry.total_cost_cny || 0).toFixed(4)} / ¥{(session.budget_cny || 1).toFixed(2)}
                </span>
              </div>
            </div>
          )}
        </div>

        {/* Adaptive Dynamic Pipeline Steps */}
        {session && (
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <span className="mr-1 text-xs font-semibold text-slate-600">
              自适应开发流程（{session.state_label}）：
            </span>
            {(session.pipeline_stages || []).map((stage, idx) => {
              const active = idx === session.current_step_idx;
              const done = idx < session.current_step_idx || session.status === "completed";
              return (
                <div
                  key={stage}
                  className={`flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-semibold ${
                    done
                      ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                      : active
                      ? "border-indigo-300 bg-indigo-50 text-indigo-800 ring-2 ring-indigo-100"
                      : "border-slate-200 bg-slate-50 text-slate-500"
                  }`}
                >
                  <span className="font-mono font-bold">{idx + 1}.</span>
                  <span>{stage}</span>
                  <span className="opacity-75">
                    ({session.weights?.[stage] ?? 0}%)
                  </span>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Enterprise Supervisor Final Verdict Banner */}
      {session && (session.supervisor_decision === "approved" || session.supervisor_decision === "rejected") && (
        <div
          className={`flex flex-wrap items-center justify-between gap-3 rounded-2xl border px-4 py-3 text-sm shadow-sm ${
            session.supervisor_decision === "approved"
              ? "border-emerald-300 bg-emerald-50 text-emerald-950"
              : "border-rose-300 bg-rose-50 text-rose-950"
          }`}
        >
          <div className="flex items-center gap-2 font-bold">
            {session.supervisor_decision === "approved" ? (
              <CheckCircle2 className="h-5 w-5 text-emerald-600" />
            ) : (
              <ShieldAlert className="h-5 w-5 text-rose-600" />
            )}
            <span>
              {session.supervisor_decision === "approved"
                ? "🎉 企业主管终审通过 · 本项目已达到企业标准，准予交付客户 / 纳入转正评估"
                : "⚠️ 企业主管终审退回 · 请按主管评语与右侧缺陷清单定向补强后重交"}
            </span>
          </div>
          {session.supervisor_note && (
            <span className="rounded-lg bg-white/80 px-3 py-1 text-xs font-semibold">
              主管评语：{session.supervisor_note}
            </span>
          )}
        </div>
      )}

      {/* 3-Column Workbench */}
      {session && (
        <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
          {/* LEFT PANE: Task Brief + Code Editor + Real Isolated Runner */}
          <div className="flex flex-col gap-3 xl:col-span-5">
            <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
              <div className="flex items-center justify-between gap-2">
                <h3 className="flex items-center gap-1.5 text-sm font-bold text-slate-900">
                  <Flame className="h-4 w-4 text-amber-500" />
                  工单需求与线上告警日志
                </h3>
                <span className="text-xs font-medium text-slate-500">
                  及格线 {session.pass_score} 分 · 红线 {session.redlines?.join("/") || "无"}
                </span>
              </div>
              <p className="mt-2 text-xs leading-relaxed text-slate-700">
                {renderInlineCode(session.brief)}
              </p>
              <pre className="mt-2 max-h-28 overflow-y-auto rounded-lg bg-slate-900 p-3 font-mono text-xs leading-relaxed text-amber-300">
                {session.incident_logs}
              </pre>
            </div>

            <div className="flex flex-1 flex-col rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
              <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Code2 className="h-4 w-4 text-indigo-600" />
                  <span className="text-sm font-bold text-slate-900">
                    候选代码工作区 (
                    <code className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-xs text-indigo-700">
                      candidate.py
                    </code>
                    )
                  </span>
                  <span className="text-[11px] font-normal text-slate-400">
                    长行可横向滚动
                  </span>
                  {pasteCount > 0 && (
                    <span className="rounded bg-amber-100 px-2 py-0.5 text-xs font-semibold text-amber-800">
                      粘贴监测：{pasteCount} 次
                    </span>
                  )}
                </div>
                <div className="flex items-center gap-1.5">
                  <button
                    onClick={() => setCode(session.starter_code || "")}
                    className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                  >
                    <RotateCcw className="h-3.5 w-3.5" />
                    恢复初版
                  </button>
                  {session.mode === "training" && session.reference_code && (
                    <button
                      onClick={() => setCode(session.reference_code)}
                      title="仅训练模式用于快速体验或比对标准修复范式"
                      className="rounded-lg border border-indigo-200 bg-indigo-50 px-2.5 py-1 text-xs font-semibold text-indigo-700 hover:bg-indigo-100"
                    >
                      填入参考修复(训练态)
                    </button>
                  )}
                </div>
              </div>

              {/* Scroll-synced Line-Numbered Code Editor (wrap="off" + exact matching line-height/padding) */}
              <div className="flex h-80 overflow-hidden rounded-xl border border-slate-300 bg-slate-950 font-mono text-[13px]">
                <div
                  ref={gutterRef}
                  className="select-none overflow-hidden border-r border-slate-800 bg-slate-900 px-2.5 py-3 text-right leading-6 text-slate-500"
                >
                  {lineNumbers.map((ln) => (
                    <div key={ln} className="h-6 leading-6">
                      {ln}
                    </div>
                  ))}
                </div>
                <textarea
                  value={code}
                  wrap="off"
                  onChange={(e) => setCode(e.target.value)}
                  onScroll={(e) => {
                    if (gutterRef.current) {
                      gutterRef.current.scrollTop = e.target.scrollTop;
                    }
                  }}
                  onPaste={() => setPasteCount((c) => c + 1)}
                  spellCheck={false}
                  className="w-full resize-none overflow-auto whitespace-pre bg-transparent p-3 leading-6 text-slate-100 focus:outline-none"
                />
              </div>

              <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
                <span className="text-xs text-slate-500">
                  {session.isolation_label}
                </span>
                <button
                  onClick={handleSubmitCode}
                  disabled={loadingSubmit}
                  className="inline-flex shrink-0 items-center gap-1.5 rounded-xl bg-indigo-600 px-4 py-2.5 text-sm font-bold text-white shadow-sm hover:bg-indigo-700 disabled:opacity-60"
                >
                  <Play className="h-4 w-4" />
                  {loadingSubmit
                    ? `多智能体评审中（已耗时 ${elapsedSubmitSec}s）...`
                    : "一键提交验证与评审"}
                </button>
              </div>

              {loadingSubmit && (
                <div className="mt-2.5 rounded-xl border border-indigo-200 bg-indigo-50/80 px-3 py-2 text-xs leading-relaxed text-indigo-900">
                  正在依次执行：<strong>0 词元前置门禁</strong> →{" "}
                  <strong>隔离沙盒压测</strong> → <strong>3 位专员 Agent 并行取证</strong> →{" "}
                  <strong>总审仲裁汇总</strong>（真实推理约需 15–30 秒，已耗时 {elapsedSubmitSec}s）
                </div>
              )}

              {/* Real Test Output Panel */}
              {latestSub && (
                <div
                  className={`mt-3 rounded-xl border p-3 text-xs ${
                    latestSub.sandbox_passed
                      ? "border-emerald-200 bg-emerald-50"
                      : "border-rose-200 bg-rose-50"
                  }`}
                >
                  <div className="flex items-center justify-between font-bold">
                    <span
                      className={
                        latestSub.sandbox_passed ? "text-emerald-800" : "text-rose-800"
                      }
                    >
                      第 {latestSub.round_no} 轮隔离测试实测结果
                    </span>
                    <span className="font-mono text-xs text-slate-600">
                      耗时 {latestSub.sandbox_output?.elapsed_ms ?? 0}ms
                    </span>
                  </div>
                  <p className="mt-1 font-mono text-xs leading-relaxed text-slate-800">
                    {latestSub.sandbox_output?.stdout}
                  </p>
                </div>
              )}
            </div>
          </div>

          {/* CENTER PANE: Multi-Agent Dialogue + Hints + Anti-Copypaste Targeted Q&A */}
          <div className="flex flex-col gap-3 xl:col-span-4">
            <div className="flex flex-1 flex-col rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
              <div className="mb-3 flex items-center justify-between">
                <h3 className="flex items-center gap-1.5 text-sm font-bold text-slate-900">
                  <Bot className="h-4 w-4 text-indigo-600" />
                  多智能体协同对话区
                </h3>
                {session.mode === "training" ? (
                  <div className="flex items-center gap-1.5">
                    {[1, 2, 3].map((lv) => (
                      <button
                        key={lv}
                        onClick={() => handleHint(lv)}
                        disabled={loadingHint}
                        className="inline-flex items-center gap-1 rounded-md border border-indigo-200 bg-indigo-50 px-2.5 py-1 text-xs font-semibold text-indigo-700 hover:bg-indigo-100"
                      >
                        <HelpCircle className="h-3.5 w-3.5" />
                        Lv{lv}
                      </button>
                    ))}
                  </div>
                ) : (
                  <span className="inline-flex items-center gap-1 text-xs font-medium text-rose-600">
                    <Lock className="h-3.5 w-3.5" /> 考核闭卷禁止提示
                  </span>
                )}
              </div>

              <div className="max-h-72 flex-1 space-y-2.5 overflow-y-auto pr-1">
                {(session.messages || []).map((m, idx) => {
                  const isIntern = m.role === "intern";
                  const isIncident = m.role === "incident";
                  return (
                    <div
                      key={idx}
                      className={`rounded-xl border p-3 text-xs leading-relaxed ${
                        isIntern
                          ? "ml-6 border-indigo-200 bg-indigo-50/70 text-slate-800"
                          : isIncident
                          ? "border-amber-300 bg-amber-50 text-amber-950"
                          : "mr-4 border-slate-200 bg-slate-50 text-slate-800"
                      }`}
                    >
                      <div className="mb-1 flex items-center gap-1.5 text-xs font-bold">
                        {isIntern ? (
                          <User className="h-3.5 w-3.5 text-indigo-600" />
                        ) : isIncident ? (
                          <AlertTriangle className="h-3.5 w-3.5 text-amber-600" />
                        ) : (
                          <Bot className="h-3.5 w-3.5 text-slate-600" />
                        )}
                        <span>{m.speaker}</span>
                      </div>
                      <div className="whitespace-pre-wrap">{renderInlineCode(m.content)}</div>
                    </div>
                  );
                })}
                <div ref={chatEndRef} />
              </div>

              {/* Quick-question chips before intern sends first message */}
              {!hasInternChatted && (
                <div className="mt-3 rounded-xl border border-slate-200 bg-slate-50/80 p-2.5">
                  <div className="mb-1.5 text-xs font-semibold text-slate-600">
                    推荐首轮追问（点击直接发送澄清边界）：
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {quickQuestions.map((q) => (
                      <button
                        key={q}
                        type="button"
                        disabled={loadingChat}
                        onClick={() => sendChatMessage(q)}
                        className="rounded-lg border border-indigo-200 bg-white px-2.5 py-1 text-xs font-medium text-indigo-700 hover:bg-indigo-50 disabled:opacity-50"
                      >
                        {q}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              <form onSubmit={handleSendChat} className="mt-3 flex gap-2">
                <input
                  type="text"
                  value={chatInput}
                  onChange={(e) => setChatInput(e.target.value)}
                  placeholder="向产品经理澄清需求边界或同步排障思路..."
                  className="flex-1 rounded-xl border border-slate-300 px-3 py-2 text-xs focus:border-indigo-500 focus:outline-none"
                />
                <button
                  type="submit"
                  disabled={loadingChat}
                  className="inline-flex items-center gap-1 rounded-xl bg-slate-900 px-3.5 py-2 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-50"
                >
                  <Send className="h-3.5 w-3.5" />
                  发送
                </button>
              </form>
            </div>

            {/* Anti-Copypaste Targeted Q&A Card */}
            <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
              <div className="flex items-center justify-between">
                <h3 className="flex items-center gap-1.5 text-sm font-bold text-slate-900">
                  <ShieldCheck className="h-4 w-4 text-emerald-600" />
                  防 AI 代写靶向追问核验
                </h3>
                {qaStarted && (
                  <span
                    className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 font-mono text-xs font-bold ${
                      qaSecondsLeft <= 20
                        ? "bg-rose-100 text-rose-700"
                        : "bg-indigo-100 text-indigo-700"
                    }`}
                  >
                    <Clock className="h-3.5 w-3.5" />
                    {qaSecondsLeft}s
                  </span>
                )}
              </div>

              {!qaStarted && !session.qa_evaluation?.understanding_score && (
                <div className="mt-2 space-y-2.5 text-xs text-slate-600">
                  <p className="leading-relaxed">
                    代码通过隔离压测后，系统将提取你修改的真实代码行号生成 2 道限时追问，核验真实工程掌控力。
                  </p>
                  <button
                    onClick={handleGenerateQA}
                    disabled={loadingQA || !latestSub?.sandbox_passed}
                    className="w-full rounded-xl bg-emerald-600 px-3 py-2.5 text-xs font-bold text-white hover:bg-emerald-700 disabled:cursor-not-allowed disabled:bg-slate-200 disabled:text-slate-500"
                  >
                    {loadingQA
                      ? `Reasoner 正在生成行号绑定追问（约 10–20 秒，已耗时 ${elapsedQASec}s）...`
                      : latestSub?.sandbox_passed
                      ? "进入靶向追问（生成 2 题 · 限时 90 秒/题）"
                      : "需先通过上方隔离压测，方可解锁靶向追问"}
                  </button>
                </div>
              )}

              {qaStarted && qaQuestions[qaActiveIdx] && (
                <div className="mt-3 space-y-2.5 text-xs">
                  <div className="rounded-lg border border-indigo-200 bg-indigo-50/70 p-3">
                    <div className="mb-1 flex items-center justify-between text-xs font-bold text-indigo-800">
                      <span>
                        追问 {qaActiveIdx + 1} / {qaQuestions.length} · 绑定行号{" "}
                        {qaQuestions[qaActiveIdx].line_ref}
                      </span>
                      {qaTimedOutMap[qaQuestions[qaActiveIdx].id] && (
                        <span className="text-rose-600">已超时（仍可补交记录）</span>
                      )}
                    </div>
                    <p className="font-medium leading-relaxed text-slate-900">
                      {renderInlineCode(qaQuestions[qaActiveIdx].question)}
                    </p>
                  </div>

                  <textarea
                    rows={3}
                    value={qaAnswers[qaQuestions[qaActiveIdx].id] || ""}
                    onChange={(e) =>
                      setQaAnswers((prev) => ({
                        ...prev,
                        [qaQuestions[qaActiveIdx].id]: e.target.value,
                      }))
                    }
                    onPaste={() => setPasteCount((c) => c + 1)}
                    placeholder="请用你自己的工程语言解释原理与边界取舍（考核态会记录粘贴动作）..."
                    className="w-full rounded-xl border border-slate-300 p-2.5 text-xs focus:border-indigo-500 focus:outline-none"
                  />

                  <button
                    onClick={handleNextOrSubmitQA}
                    disabled={loadingQA}
                    className="w-full rounded-xl bg-slate-900 px-3 py-2.5 text-xs font-bold text-white hover:bg-slate-800"
                  >
                    {loadingQA
                      ? `正在评估理解度与生成凭证（已耗时 ${elapsedQASec}s）...`
                      : qaActiveIdx < qaQuestions.length - 1
                      ? "下一题 →"
                      : "提交终审答辩并生成能力凭证"}
                  </button>
                </div>
              )}

              {session.qa_evaluation?.understanding_score !== undefined && !qaStarted && (
                <div className="mt-2.5 rounded-xl border border-emerald-200 bg-emerald-50/70 p-3 text-xs">
                  <div className="flex items-center justify-between font-bold text-emerald-900">
                    <span>原理核验评级：{session.qa_evaluation.verdict}</span>
                    <span>{session.qa_evaluation.understanding_score} 分</span>
                  </div>
                  <p className="mt-1 leading-relaxed text-slate-700">
                    {renderInlineCode(session.qa_evaluation.feedback)}
                  </p>
                </div>
              )}
            </div>
          </div>

          {/* RIGHT PANE: Dual-Dimension Diagnosis + Glass-Box Telemetry */}
          <div className="flex flex-col gap-3 xl:col-span-3">
            {/* Dual-Dimension Diagnosis */}
            <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
              <div className="flex items-center justify-between">
                <h3 className="flex items-center gap-1.5 text-sm font-bold text-slate-900">
                  <Activity className="h-4 w-4 text-indigo-600" />
                  双维透明体检单
                </h3>
                {latestSub && (
                  <button
                    onClick={() => setCertOpen(true)}
                    className="inline-flex items-center gap-1 rounded-lg bg-indigo-50 px-2.5 py-1 text-xs font-bold text-indigo-700 hover:bg-indigo-100"
                  >
                    <Award className="h-3.5 w-3.5" />
                    雷达凭证
                  </button>
                )}
              </div>

              {/* Score & Delivery Gate */}
              <div className="mt-3 rounded-xl border border-slate-200 bg-slate-50 p-3">
                <div className="flex items-baseline justify-between">
                  <div>
                    <div className="text-xs text-slate-500">加权综合得分</div>
                    <div className="text-2xl font-extrabold text-slate-900">
                      {session.latest_score ?? "--"}
                      <span className="ml-0.5 text-xs font-normal text-slate-500">分</span>
                    </div>
                  </div>
                  {scoreDelta.has_previous && (
                    <span
                      className={`rounded-full px-2.5 py-0.5 text-xs font-bold ${
                        scoreDelta.score_delta >= 0
                          ? "bg-emerald-100 text-emerald-800"
                          : "bg-rose-100 text-rose-800"
                      }`}
                    >
                      {scoreDelta.prev_score} → {scoreDelta.curr_score} (
                      {scoreDelta.score_delta >= 0 ? "+" : ""}
                      {scoreDelta.score_delta})
                    </span>
                  )}
                </div>

                {gate.status_label && (
                  <div
                    className={`mt-2 flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-bold ${
                      gate.delivery_ready
                        ? "bg-emerald-100 text-emerald-900"
                        : "bg-rose-100 text-rose-900"
                    }`}
                  >
                    {gate.delivery_ready ? (
                      <CheckCircle2 className="h-4 w-4 shrink-0" />
                    ) : (
                      <ShieldAlert className="h-4 w-4 shrink-0" />
                    )}
                    <span>{gate.status_label}</span>
                  </div>
                )}
              </div>

              {/* Before first submission: clear 3-step onboarding checklist */}
              {!latestSub ? (
                <div className="mt-3 space-y-2 rounded-xl border border-indigo-100 bg-indigo-50/50 p-3 text-xs text-slate-700">
                  <div className="font-bold text-indigo-900">实训操作三步走：</div>
                  <div className="leading-relaxed">① 左侧查看报警日志，或在中间向产品经理点击推荐问题澄清边界</div>
                  <div className="leading-relaxed">② 修改代码后点击「一键提交验证与评审」跑真实隔离压测</div>
                  <div className="leading-relaxed">③ 压测全绿后完成 2 题限时靶向追问，生成可信能力凭证</div>
                </div>
              ) : (
                <>
                  {/* Project Code Defects */}
                  <div className="mt-3">
                    <div className="mb-1.5 text-xs font-bold text-slate-700">
                      1. 项目代码缺点（精确到行号）
                    </div>
                    {currentDefects.length === 0 ? (
                      <p className="rounded-lg bg-slate-50 p-2.5 text-xs text-slate-500">
                        本轮未检出显著代码缺陷。
                      </p>
                    ) : (
                      <div className="max-h-48 space-y-2 overflow-y-auto pr-1">
                        {currentDefects.map((d, idx) => (
                          <div
                            key={idx}
                            className={`rounded-lg border p-2.5 text-xs ${
                              d.severity === "redline"
                                ? "border-rose-200 bg-rose-50/70"
                                : d.severity === "warning"
                                ? "border-amber-200 bg-amber-50/70"
                                : "border-slate-200 bg-slate-50"
                            }`}
                          >
                            <div className="flex items-center gap-1.5 font-bold text-slate-900">
                              <span className="rounded bg-white px-1.5 py-0.5 font-mono text-xs shadow-sm">
                                L{String(d.line || 1).padStart(3, "0")}
                              </span>
                              <span
                                className={
                                  d.severity === "redline"
                                    ? "text-rose-700"
                                    : d.severity === "warning"
                                    ? "text-amber-800"
                                    : "text-indigo-700"
                                }
                              >
                                [{d.rule_code}]
                              </span>
                              <span className="truncate">{d.title}</span>
                            </div>
                            <p className="mt-1 text-xs leading-relaxed text-slate-700">
                              {renderInlineCode(d.plain_explanation)}
                            </p>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>

                  {/* Personal Capability Gaps */}
                  <div className="mt-3">
                    <div className="mb-1.5 text-xs font-bold text-slate-700">
                      2. 个人能力不足（思维/流程）
                    </div>
                    {personalGaps.length === 0 ? (
                      <p className="rounded-lg bg-slate-50 p-2.5 text-xs text-slate-500">
                        整体工程思路清晰。
                      </p>
                    ) : (
                      <ul className="space-y-1.5">
                        {personalGaps.map((g, idx) => (
                          <li
                            key={idx}
                            className="rounded-lg border border-amber-200 bg-amber-50/50 px-2.5 py-2 text-xs leading-relaxed text-amber-950"
                          >
                            • {renderInlineCode(g)}
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                </>
              )}
            </div>

            {/* Glass-Box Telemetry Card */}
            <div className="rounded-2xl border border-slate-200 bg-slate-900 p-4 text-slate-100 shadow-sm">
              <div className="flex items-center justify-between">
                <h3 className="flex items-center gap-1.5 text-xs font-bold text-indigo-300">
                  <Cpu className="h-4 w-4" />
                  玻璃盒多智能体与词元观测台
                </h3>
                <span className="rounded bg-slate-800 px-2 py-0.5 font-mono text-xs text-emerald-400">
                  Prefix Cache
                </span>
              </div>

              <div className="mt-3 grid grid-cols-2 gap-2 text-xs">
                <div className="rounded-lg bg-slate-800/80 p-2.5">
                  <div className="text-xs text-slate-400">本轮缓存命中</div>
                  <div className="font-mono text-sm font-bold text-emerald-400">
                    {telemetry.latest_call?.cache_hit_tokens ?? 0} Tok
                  </div>
                </div>
                <div className="rounded-lg bg-slate-800/80 p-2.5">
                  <div className="text-xs text-slate-400">累计缓存命中率</div>
                  <div className="font-mono text-sm font-bold text-indigo-300">
                    {Math.round((telemetry.cumulative_cache_hit_rate || 0) * 100)}%
                  </div>
                </div>
                <div className="rounded-lg bg-slate-800/80 p-2.5">
                  <div className="text-xs text-slate-400">0 词元门禁拦截省下</div>
                  <div className="font-mono text-sm font-bold text-amber-300">
                    {telemetry.saved_gate_tokens || 0} Tok
                  </div>
                </div>
                <div className="rounded-lg bg-slate-800/80 p-2.5">
                  <div className="text-xs text-slate-400">本次会话实付成本</div>
                  <div className="font-mono text-sm font-bold text-white">
                    ¥{(telemetry.total_cost_cny || 0).toFixed(4)}
                  </div>
                </div>
              </div>

              <div className="mt-2.5 rounded-lg bg-slate-800/60 px-3 py-2 text-xs text-slate-300">
                <div>
                  最近调用：
                  <span className="font-semibold text-white">
                    {telemetry.latest_call?.agent_name || "待唤醒"}
                  </span>
                </div>
                <div className="mt-0.5 font-mono text-xs text-slate-400">
                  路由模型：{telemetry.latest_call?.model || "local-ready"} · 总计{" "}
                  {telemetry.total_tokens || 0} Tokens
                </div>
              </div>

              {/* Multi-Agent Parallel Collaboration & Tool-Call Trace */}
              {(review.agent_trace || []).length > 0 && (
                <div className="mt-3 space-y-2 border-t border-slate-800 pt-3">
                  <div className="flex items-center justify-between text-xs font-bold text-indigo-300">
                    <span>多智能体并行协同与工具调用轨迹</span>
                    <span className="font-mono text-slate-400">
                      {review.agent_trace.length} Agents
                    </span>
                  </div>
                  {review.arbitration_summary && (
                    <div className="rounded-lg border border-indigo-500/30 bg-indigo-950/50 px-2.5 py-2 text-xs leading-relaxed text-indigo-200">
                      ⚖️ {review.arbitration_summary}
                    </div>
                  )}
                  <div className="max-h-56 space-y-1.5 overflow-y-auto pr-1">
                    {review.agent_trace.map((ag, idx) => (
                      <div
                        key={idx}
                        className="rounded-lg border border-slate-800 bg-slate-800/70 p-2 text-xs"
                      >
                        <div className="flex items-center justify-between gap-1">
                          <span className="font-bold text-white">
                            {ag.role_badge} · {ag.agent_name}
                          </span>
                          <span className="font-mono text-slate-400">{ag.latency_ms}ms</span>
                        </div>
                        <div className="mt-1 flex flex-wrap gap-1">
                          {(ag.tools_called || []).map((tc, tIdx) => (
                            <span
                              key={tIdx}
                              className="rounded bg-slate-900 px-1.5 py-0.5 font-mono text-[11px] text-emerald-300"
                            >
                              🔧 {tc.tool}()
                            </span>
                          ))}
                        </div>
                        <div className="mt-1 text-xs leading-snug text-slate-300">
                          {ag.conclusion}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      <CertificateModal open={certOpen} onClose={() => setCertOpen(false)} data={certData} />
    </div>
  );
}
