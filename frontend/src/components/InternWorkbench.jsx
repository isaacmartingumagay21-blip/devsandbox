import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  Award,
  BookOpen,
  Bot,
  CheckCircle2,
  Clock,
  Code2,
  Cpu,
  FileCode,
  FileText,
  Flame,
  FolderTree,
  HelpCircle,
  KeyRound,
  Lock,
  Play,
  RotateCcw,
  Send,
  ShieldAlert,
  ShieldCheck,
  Terminal,
  User,
} from "lucide-react";
import { api } from "../api";
import CertificateModal from "./CertificateModal";
import TelemetryDrawer from "./TelemetryDrawer";
import { renderInlineCode } from "../utils/inlineCode";
import WorkstationFlow from "./WorkstationFlow";
import TrainingSupport from "./LearningCareerPanel";
import { getStageWritingGuide, resolveStageDraft, stageDraftKey } from "../utils/stageWritingGuide";
import useAutoRefresh from "../utils/useAutoRefresh";
import { readDraft, writeDraft, userDraftKey } from "../utils/draftStorage";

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


const PRACTICE_INFO = {
  completed: { title: "修复优惠券超卖", description: "从线上告警定位并发问题，修复库存扣减逻辑。", skills: "日志排查 · 并发控制 · 回归验证" },
  half_completed: { title: "改造订单查询接口", description: "接手已有代码，补齐查询功能与数据安全保护。", skills: "代码阅读 · SQL 安全 · 数据脱敏" },
  unstarted: { title: "构建退款规则服务", description: "从需求澄清开始，实现退款判定与接口限流。", skills: "需求分析 · 接口设计 · 业务实现" },
};

function getStageKind(stageName = "") {
  if (
    stageName.includes("编码") ||
    stageName.includes("修复") ||
    stageName.includes("重构")
  ) {
    return "coding";
  }
  if (stageName.includes("压测")) {
    return "testing";
  }
  if (stageName.includes("追问")) {
    return "qa";
  }
  return "deliverable";
}

export default function InternWorkbench({
  tasks,
  currentUser,
  onSelectTaskId,
  snapshotMode,
  activeSnapshot,
  onShowToast,
}) {
  const [internName, setInternName] = useState(currentUser?.display_name || "李同学");
  const [viewMode, setViewMode] = useState("hub"); // "hub" | "stage"
  const [activeStageIdx, setActiveStageIdx] = useState(0);

  const [session, setSession] = useState(null);
  const [mySessions, setMySessions] = useState([]);
  const [inviteCodeInput, setInviteCodeInput] = useState("");
  const [loadingInvite, setLoadingInvite] = useState(false);

  // Per-stage deliverable editor state
  const [deliverableText, setDeliverableText] = useState("");
  const reportDraftKey = userDraftKey(currentUser, "stage-reports");
  const deliverableDraftsRef = useRef(new Map(readDraft(reportDraftKey, [])));
  const updateDeliverableDraft = (value) => {
    const stage = session?.pipeline_stages?.[activeStageIdx];
    if (session?.session_id && stage) {
      deliverableDraftsRef.current.set(stageDraftKey(session.session_id, stage), value);
      writeDraft(reportDraftKey, [...deliverableDraftsRef.current]);
    }
    setDeliverableText(value);
  };
  const [loadingDeliverable, setLoadingDeliverable] = useState(false);
  const [elapsedDeliverableSec, setElapsedDeliverableSec] = useState(0);

  // Coding & Verification state
  const [code, setCode] = useState("");
  const [workingFiles, setWorkingFiles] = useState([]);
  const [activeFilePath, setActiveFilePath] = useState("");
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
  const qaClockRef = useRef(null);
  const qaPanelRef = useRef(null);

  const [certOpen, setCertOpen] = useState(false);
  const [drawerTabReq, setDrawerTabReq] = useState(null);
  const chatEndRef = useRef(null);
  const gutterRef = useRef(null);
  const initializedRef = useRef(false);
  const persistedEditorRef = useRef(null);

  useEffect(() => {
    if (!session?.session_id) return;
    const elapsed = { ...qaElapsedMap };
    const activeQuestion = qaQuestions[qaActiveIdx];
    if (qaStarted && activeQuestion) elapsed[activeQuestion.id] = Math.max(elapsed[activeQuestion.id] || 0, 90 - qaSecondsLeft);
    const saved = {
      baseCode: session.current_code, round: session.latest_submission?.round_no || 0,
      evaluation: JSON.stringify(session.qa_evaluation), code, workingFiles, activeFilePath,
      activeStageIdx, viewMode, qaQuestions, qaAnswers, qaActiveIdx, qaStarted,
      qaElapsedMap: elapsed, qaTimedOutMap, pasteCount,
    };
    const key = userDraftKey(currentUser, `editor:${session.session_id}`);
    persistedEditorRef.current = { key, saved };
    writeDraft(key, saved);
    writeDraft(userDraftKey(currentUser, "last-session"), { id: session.session_id, viewMode });
  }, [session, code, workingFiles, activeFilePath, activeStageIdx, viewMode, qaQuestions, qaAnswers, qaActiveIdx, qaStarted, qaSecondsLeft, qaElapsedMap, qaTimedOutMap, pasteCount]);

  useEffect(() => {
    const flush = () => {
      const current = persistedEditorRef.current;
      if (current) writeDraft(current.key, current.saved);
    };
    window.addEventListener("pagehide", flush);
    return () => window.removeEventListener("pagehide", flush);
  }, []);

  useAutoRefresh(async (isCurrent) => {
    const response = await api.getMySessions();
    if (!isCurrent()) return;
    setMySessions(response.sessions || []);
    if (!session?.session_id || loadingSubmit || loadingQA || loadingDeliverable) return;
    const id = session.session_id;
    const updated = await api.getSession(id);
    if (!isCurrent()) return;
    // Refresh the supervisor verdict without replacing code, reports or answer drafts.
    setSession(previous => previous === session && previous?.session_id === id ? {
      ...previous,
      supervisor_decision: updated.supervisor_decision,
      supervisor_note: updated.supervisor_note,
      workstations: updated.workstations,
    } : previous);
  }, !snapshotMode && Boolean(currentUser));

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

  // Sync deliverable editor text whenever active stage or session changes
  useEffect(() => {
    if (!session?.pipeline_stages) return;
    const stName = session.pipeline_stages[activeStageIdx];
    if (!stName) return;
    const saved = resolveStageDraft(deliverableDraftsRef.current, session.session_id, stName, session.stage_deliverables?.[stName]?.content);
    setDeliverableText(saved);
  }, [session?.session_id, session?.stage_deliverables, activeStageIdx, session?.pipeline_stages]);

  // On initial mount: load history cleanly; start on Task Hub unless returning to an active session
  useEffect(() => {
    if (initializedRef.current || tasks.length === 0 || snapshotMode) return;
    initializedRef.current = true;
    loadMySessions().then(list => {
      const saved = readDraft(userDraftKey(currentUser, "last-session"), {});
      if (saved.viewMode === "stage" && list.some(item => item.session_id === saved.id)) handleLoadHistorySession(saved.id);
    });
  }, [tasks.length, snapshotMode]);



  useEffect(() => {
    if (chatEndRef.current) {
      const container = chatEndRef.current.parentElement;
      if (container) container.scrollTop = container.scrollHeight;
    }
  }, [session?.messages?.length]);

  // Each question keeps its own elapsed time across back/forward navigation.
  // Use a monotonic clock so switching within a timer tick cannot reset time.
  useEffect(() => {
    const q = qaQuestions[qaActiveIdx];
    if (!qaStarted || !q || loadingQA) return;
    const clock = { id: q.id, elapsed: qaElapsedMap[q.id] || 0, startedAt: performance.now() };
    qaClockRef.current = clock;
    const tick = () => {
      const used = clock.elapsed + (performance.now() - clock.startedAt) / 1000;
      setQaSecondsLeft(Math.max(0, Math.ceil(90 - used)));
      if (used >= 90) setQaTimedOutMap((prev) => prev[q.id] ? prev : { ...prev, [q.id]: true });
    };
    tick();
    const timer = setInterval(tick, 250);
    return () => {
      clearInterval(timer);
      if (qaClockRef.current === clock) qaClockRef.current = null;
    };
  }, [qaStarted, qaActiveIdx, qaQuestions, loadingQA]);

  // Honest elapsed-time timers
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

  useEffect(() => {
    if (!loadingDeliverable) {
      setElapsedDeliverableSec(0);
      return;
    }
    setElapsedDeliverableSec(0);
    const t = setInterval(() => setElapsedDeliverableSec((s) => s + 1), 1000);
    return () => clearInterval(t);
  }, [loadingDeliverable]);

  const hydrateSession = (data, enterStage = true) => {
    const draft = readDraft(userDraftKey(currentUser, `editor:${data.session_id}`), {});
    const sameCode = draft.baseCode === data.current_code && draft.round === (data.latest_submission?.round_no || 0);
    const sameQuestions = sameCode && draft.evaluation === JSON.stringify(data.qa_evaluation)
      && JSON.stringify((draft.qaQuestions || []).map(q => q.id)) === JSON.stringify((data.qa_questions || []).map(q => q.id));
    setSession(data);
    const files = sameCode && Array.isArray(draft.workingFiles) ? draft.workingFiles : data.project_files || [];
    const firstFile = files[0];
    setCode(sameCode && typeof draft.code === "string" ? draft.code : firstFile?.content ?? data.current_code ?? "");
    setActiveFilePath(sameCode && draft.activeFilePath ? draft.activeFilePath : firstFile?.path || "candidate.py");
    setWorkingFiles(files);
    setInternName(data.intern_name || currentUser?.display_name || "李同学");
    onSelectTaskId?.(data.task_id);
    const restoredIndex = sameQuestions ? Math.min(draft.qaActiveIdx || 0, Math.max(0, (data.qa_questions || []).length - 1)) : 0;
    const restoredElapsed = sameQuestions ? draft.qaElapsedMap || {} : {};
    setQaStarted(Boolean(sameQuestions && draft.qaStarted));
    setQaActiveIdx(restoredIndex);
    setQaSecondsLeft(Math.max(0, Math.ceil(90 - (restoredElapsed[data.qa_questions?.[restoredIndex]?.id] || 0))));
    setQaAnswers(sameQuestions ? draft.qaAnswers || {} : {});
    setQaElapsedMap(restoredElapsed);
    setQaTimedOutMap(sameQuestions ? draft.qaTimedOutMap || {} : {});
    setQaQuestions(data.qa_questions || []);
    setPasteCount(sameCode ? draft.pasteCount || 0 : 0);
    if (enterStage) {
      const maxIdx = Math.max(0, (data.pipeline_stages || []).length - 1);
      setActiveStageIdx(Math.min(maxIdx, Number(sameCode ? draft.activeStageIdx || 0 : data.current_step_idx || 0)));
      setViewMode("stage");
    }
  };

  const handleStartSession = async (taskId, overrideName, enterStage = true) => {
    try {
      const nameToUse = (overrideName ?? internName).trim() || "李同学";
      const data = await api.startSession(taskId, nameToUse);
      hydrateSession(data, enterStage);
      loadMySessions();
    } catch (err) {
      onShowToast?.(err.message, "error");
    }
  };

  const handleLoadHistorySession = async (sessionId) => {
    if (!sessionId) return;
    try {
      const data = await api.getSession(sessionId);
      hydrateSession(data, true);
    } catch (err) {
      onShowToast?.(err.message, "error");
    }
  };

  const handleJoinByInviteCode = async (e) => {
    e.preventDefault();
    const cleaned = inviteCodeInput.trim().toUpperCase();
    if (!cleaned) {
      onShowToast?.("请输入企业考核口令（如 HOTFIX-101）", "error");
      return;
    }
    setLoadingInvite(true);
    try {
      const res = await api.getTaskByCode(cleaned);
      const task = res.task;
      onShowToast?.(`口令 [${task.invite_code}] 验证成功，已进入：${task.title}`, "success");
      await handleStartSession(task.id, currentUser?.display_name || internName, true);
    } catch (err) {
      onShowToast?.(err.message, "error");
    } finally {
      setLoadingInvite(false);
    }
  };

  const sendChatMessage = async (msgText) => {
    const trimmed = msgText.trim();
    if (!trimmed || !session || loadingChat) return;
    setChatInput("");
    setLoadingChat(true);
    try {
      const res = await api.sendChat(session.session_id, trimmed);
      setSession((prev) => ({
        ...prev,
        messages: res.messages,
        telemetry: res.telemetry,
        memory_context: res.memory_context || prev.memory_context,
        current_step_idx: Math.max(prev.current_step_idx || 0, 1),
      }));
    } catch (err) {
      onShowToast?.(err.message, "error");
    } finally {
      setLoadingChat(false);
    }
  };

  const handleSendChat = async (e) => {
    e.preventDefault();
    await sendChatMessage(chatInput);
  };

  const handleHint = async (level) => {
    if (!session || loadingHint) return;
    setLoadingHint(true);
    try {
      const projectContext = workingFiles.length
        ? workingFiles.map((f) => `# --- ${f.path} ---\n${f.path === activeFilePath ? code : f.content}`).join("\n\n")
        : code;
      const res = await api.requestHint(session.session_id, level, projectContext);
      setSession((prev) => ({
        ...prev,
        messages: res.messages,
        telemetry: res.telemetry,
        memory_context: res.memory_context || prev.memory_context,
        hint_level_used: Math.max(prev.hint_level_used || 0, level),
      }));
    } catch (err) {
      onShowToast?.(err.message, "error");
    } finally {
      setLoadingHint(false);
    }
  };

  const handleSubmitDeliverable = async (stageName) => {
    if (!session || loadingDeliverable) return;
    const trimmed = deliverableText.trim();
    if (trimmed.length < 10) {
      onShowToast?.("请至少输入 10 个字以上的规范化交付内容再提交评分。", "error");
      return;
    }
    setLoadingDeliverable(true);
    try {
      const updated = await api.submitStageDeliverable(session.session_id, stageName, trimmed);
      setSession(updated);
      const earned = updated.stage_deliverables?.[stageName]?.score;
      onShowToast?.(`【${stageName}】交付物评分完成：${earned ?? "--"} 分`, "success");
    } catch (err) {
      onShowToast?.(err.message, "error");
    } finally {
      setLoadingDeliverable(false);
    }
  };

  const handleSubmitCode = async () => {
    if (!session || loadingSubmit) return;
    setLoadingSubmit(true);
    try {
      const submittedFiles = workingFiles.map((f) => ({
        ...f,
        content: f.path === activeFilePath ? code : f.content,
      }));
      const updated = await api.submitCode(session.session_id, code, pasteCount, submittedFiles);
      setSession(updated);
      setQaStarted(false);
      setQaQuestions(updated.qa_questions || []);
      setQaAnswers({});
      setQaElapsedMap({});
      setQaTimedOutMap({});
      setQaActiveIdx(0);
      setQaSecondsLeft(90);
      setPasteCount(0);
      loadMySessions();

      // Switch to Testing & Review stage so the user sees results on a clean dedicated page
      const testIdx = (updated.pipeline_stages || []).findIndex(
        (s) => getStageKind(s) === "testing"
      );
      if (testIdx >= 0) {
        setActiveStageIdx(testIdx);
      }

      const sub = updated.latest_submission;
      onShowToast?.(
        sub?.sandbox_passed
          ? "隔离压测全绿通过！已进入压测诊断页，可继续完成答辩复盘。"
          : "已生成隔离压测与多智能体诊断报告，请查看精确行号缺陷并修改重交。",
        sub?.sandbox_passed ? "success" : "info"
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
      setQaActiveIdx(0);
      setQaSecondsLeft(90);
      const previousPairs = session.qa_evaluation?.qa_pairs;
      const previousAnswers = new Map((Array.isArray(previousPairs) ? previousPairs : []).map(pair => [pair.id, pair.answer || ""]));
      setQaAnswers(Object.fromEntries((res.questions || []).map(question => [question.id, previousAnswers.get(question.id) || ""])));
      setQaElapsedMap({});
      setQaTimedOutMap({});
      setQaStarted(true);
      setSession((prev) => ({ ...prev, telemetry: res.telemetry }));
    } catch (err) {
      onShowToast?.(err.message, "error");
    } finally {
      setLoadingQA(false);
    }
  };

  const handleRetryQA = async () => {
    const index = (session?.pipeline_stages || []).findIndex(stage => getStageKind(stage) === "qa");
    if (index < 0 || loadingQA) return;
    setActiveStageIdx(index);
    requestAnimationFrame(() => qaPanelRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }));
    if (!qaStarted) await handleGenerateQA();
  };

  const recordCurrentQATime = () => {
    const q = qaQuestions[qaActiveIdx];
    const clock = qaClockRef.current;
    const used = Math.min(90, clock?.id === q.id
      ? clock.elapsed + (performance.now() - clock.startedAt) / 1000
      : qaElapsedMap[q.id] || 0);
    const nextElapsed = { ...qaElapsedMap, [q.id]: used };
    setQaElapsedMap(nextElapsed);
    if (used >= 90) setQaTimedOutMap((prev) => ({ ...prev, [q.id]: true }));
    return nextElapsed;
  };

  const handleNavigateQA = (index) => {
    if (loadingQA || index < 0 || index >= qaQuestions.length || index === qaActiveIdx) return;
    const elapsed = recordCurrentQATime();
    setQaActiveIdx(index);
    setQaSecondsLeft(Math.max(0, Math.ceil(90 - (elapsed[qaQuestions[index].id] || 0))));
  };

  const handleNextOrSubmitQA = async () => {
    if (loadingQA || !qaQuestions[qaActiveIdx]) return;
    if (qaActiveIdx < qaQuestions.length - 1) return handleNavigateQA(qaActiveIdx + 1);
    const nextElapsed = recordCurrentQATime();
    setLoadingQA(true);
    try {
      const payload = qaQuestions.map((item) => ({
        id: item.id,
        answer: qaAnswers[item.id] || "",
        elapsed_sec: Math.min(90, Math.ceil(nextElapsed[item.id] ?? 0)),
        timed_out: Boolean(qaTimedOutMap[item.id] || nextElapsed[item.id] >= 90),
      }));
      const updated = await api.submitTargetedQA(session.session_id, payload, pasteCount);
      setSession(updated);
      setQaStarted(false);
      setPasteCount(0);
      loadMySessions();
      onShowToast?.(updated.latest_report?.delivery_ready
        ? "答辩已提交，当前材料已达到复核要求，等待主管审核。"
        : "答辩评估已保存，请按最新反馈继续补强；主管可查看本次结果。", updated.latest_report?.delivery_ready ? "success" : "info");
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
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-xs text-amber-900">
          <span className="font-medium">
            当前显示：{snap.snapshot_notice} — {snap.label}
          </span>
          <button
            onClick={() => setCertOpen(true)}
            className="rounded-lg bg-amber-700 px-3 py-1.5 text-xs font-medium text-white transition-colors hover:bg-amber-800"
          >
            查看快照能力凭证
          </button>
        </div>

        <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
          <div className="space-y-3 rounded-xl border border-neutral-200 bg-white p-4">
            <h3 className="flex items-center gap-2 text-sm font-semibold text-neutral-900">
              <Terminal className="h-4 w-4 text-neutral-600" strokeWidth={1.6} />
              快照隔离压测结果
            </h3>
            <div
              className={`rounded-lg border p-3 font-mono text-xs leading-relaxed ${
                snap.sandbox_summary?.passed
                  ? "border-emerald-200 bg-emerald-50 text-emerald-900"
                  : "border-red-200 bg-red-50 text-red-900"
              }`}
            >
              {snap.sandbox_summary?.stdout}
            </div>
            <div className="space-y-2">
              <div className="text-xs font-medium text-neutral-500">阶段加权得分</div>
              {stages.map((s) => (
                <div key={s} className="flex items-center justify-between text-xs">
                  <span className="text-neutral-700">
                    {s}（{snap.stage_weights?.[s]}%）
                  </span>
                  <span className="font-mono font-semibold tabular-nums text-neutral-900">
                    {snap.stage_scores?.[s]} 分
                  </span>
                </div>
              ))}
            </div>
          </div>

          <div className="space-y-3 rounded-xl border border-neutral-200 bg-white p-4">
            <h3 className="flex items-center gap-2 text-sm font-semibold text-neutral-900">
              <ShieldAlert className="h-4 w-4 text-neutral-600" strokeWidth={1.6} />
              双维体检单（快照）
            </h3>
            <div className="flex items-baseline justify-between rounded-lg bg-neutral-50 p-3">
              <div>
                <div className="text-xs text-neutral-500">综合加权得分</div>
                <div className="font-mono text-2xl font-semibold tabular-nums text-neutral-900">
                  {snap.weighted_score} 分
                </div>
              </div>
              {snap.score_delta ? (
                <span className="rounded-md bg-emerald-100 px-2.5 py-1 font-mono text-xs font-medium tabular-nums text-emerald-800">
                  {snap.prev_score} → {snap.weighted_score} (+{snap.score_delta})
                </span>
              ) : (
                <span className="rounded-md bg-red-100 px-2.5 py-1 text-xs font-medium text-red-800">
                  红线阻断
                </span>
              )}
            </div>
            <div className="space-y-2 text-xs">
              {(snap.project_defects || []).map((d, i) => (
                <div key={i} className="rounded-lg border border-neutral-200 p-2.5">
                  <div className="font-medium text-neutral-900">
                    L{String(d.line).padStart(3, "0")} · [{d.rule_code}] {d.title}
                  </div>
                  <p className="mt-1 text-neutral-600">{renderInlineCode(d.plain_explanation)}</p>
                </div>
              ))}
            </div>
          </div>

          <div className="space-y-3 rounded-xl border border-neutral-200 bg-white p-4">
            <h3 className="flex items-center gap-2 text-sm font-semibold text-neutral-900">
              <Cpu className="h-4 w-4 text-neutral-600" strokeWidth={1.6} />
              词元观测（快照）
            </h3>
            <div className="grid grid-cols-2 gap-2.5 text-xs">
              <div className="rounded-lg bg-neutral-50 p-3">
                <div className="text-neutral-500">累计缓存命中</div>
                <div className="font-mono text-xl font-semibold tabular-nums text-neutral-900">
                  {Math.round((snap.telemetry?.cumulative_cache_hit_rate || 0) * 100)}%
                </div>
              </div>
              <div className="rounded-lg bg-neutral-50 p-3">
                <div className="text-neutral-500">0 词元门禁省下</div>
                <div className="font-mono text-xl font-semibold tabular-nums text-neutral-900">
                  {snap.telemetry?.saved_gate_tokens || 0} Tok
                </div>
              </div>
              <div className="col-span-2 rounded-lg bg-neutral-50 p-3">
                <div className="text-neutral-500">单轮推理花费 / 路由模型</div>
                <div className="mt-0.5 font-mono text-sm font-medium tabular-nums text-neutral-900">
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

  // ==================== VIEW A: TASK HUB (SEPARATED INVITE VS BUILT-IN LABS) ====================
  if (viewMode === "hub" || !session) {
    return (
      <div className="mx-auto max-w-[1440px] space-y-5">
        {/* Welcome / Identity Header */}
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-neutral-200 bg-white px-5 py-4">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-neutral-100 text-neutral-700">
              <User className="h-4 w-4" strokeWidth={1.6} />
            </div>
            <div>
              <h2 className="text-sm font-semibold text-neutral-900">
                {currentUser?.display_name || internName}，开始今天的实训
              </h2>
              <p className="text-xs text-neutral-500">
                领取企业任务，或从一个真实业务场景开始练习。
              </p>
            </div>
          </div>
          {session && (
            <button
              type="button"
              onClick={() => setViewMode("stage")}
              className="inline-flex items-center gap-1.5 rounded-lg bg-neutral-900 px-3.5 py-2 text-xs font-medium text-white transition-colors hover:bg-neutral-800"
            >
              继续当前任务：{session.task_title}
              <ArrowRight className="h-3.5 w-3.5" strokeWidth={1.6} />
            </button>
          )}
        </div>

        <TrainingSupport onShowToast={onShowToast}
          onStartTask={(taskId) => handleStartSession(taskId, currentUser?.display_name || internName, true)} />

        {/* Dedicated 1: Invite Code Entry (Separated from Built-in Labs) */}
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
          <section className="flex flex-col self-start rounded-xl border border-blue-200 bg-white p-6 lg:col-span-4">
            <div>
              <div className="inline-flex items-center gap-1.5 rounded-md border border-neutral-200 bg-neutral-50 px-2 py-0.5 text-xs font-medium text-neutral-700">
                <KeyRound className="h-3 w-3" strokeWidth={1.6} />
                企业任务
              </div>
              <h3 className="mt-3 text-base font-semibold text-neutral-900">
                凭口令领取企业任务
              </h3>
              <p className="mt-1.5 text-xs leading-relaxed text-neutral-600">
                输入主管发给你的任务口令，即可查看任务要求并开始作答。
              </p>
              <form onSubmit={handleJoinByInviteCode} className="mt-4 flex gap-2">
                <input
                  type="text"
                  value={inviteCodeInput}
                  onChange={(e) => setInviteCodeInput(e.target.value)}
                  placeholder="HOTFIX-101 / TASK-XXXX"
                  className="flex-1 rounded-lg border border-neutral-300 px-3 py-2 font-mono text-sm uppercase text-neutral-900 focus:border-neutral-900 focus:outline-none"
                />
                <button
                  type="submit"
                  disabled={loadingInvite}
                  className="shrink-0 rounded-lg bg-neutral-900 px-4 py-2 text-xs font-medium text-white transition-colors hover:bg-neutral-800 disabled:opacity-60"
                >
                  {loadingInvite ? "核验中..." : "进入任务"}
                </button>
              </form>
            </div>

            <div className="mt-4 rounded-lg border border-neutral-200 bg-neutral-50 p-3 text-xs text-neutral-600">
              也可试用演示任务：<code className="font-mono font-semibold text-neutral-900">HOTFIX-101</code>（故障排查）、{" "}
              <code className="font-mono font-semibold text-neutral-900">SEC-202</code>（增量开发）、{" "}
              <code className="font-mono font-semibold text-neutral-900">API-303</code>（重构构建）
            </div>
          </section>

          {/* Dedicated 2: Built-in Practice Labs */}
          <section className="rounded-xl border border-neutral-200 bg-white p-6 lg:col-span-8">
            <div className="flex items-center justify-between gap-2">
              <div className="inline-flex items-center gap-1.5 rounded-md border border-neutral-200 bg-neutral-50 px-2 py-0.5 text-xs font-medium text-neutral-700">
                <BookOpen className="h-3 w-3" strokeWidth={1.6} />
                自主练习
              </div>
              <span className="text-xs text-neutral-400">选择一个场景，逐步完成项目</span>
            </div>

            <div className="mt-3 grid grid-cols-1 gap-3 md:grid-cols-3">
              {tasks.filter((t) => t.id.startsWith("task_default_")).slice(0, 3).map((t) => {
                const stages = Object.keys(t.weights || {});
                const info = PRACTICE_INFO[t.project_state] || { title: t.title, description: "完成分阶段项目练习。", skills: "工程实践" };
                return (
                  <div
                    key={t.id}
                    className="flex flex-col justify-between rounded-lg border border-neutral-200 bg-neutral-50 p-3.5 transition-colors hover:border-neutral-300 hover:bg-white"
                  >
                    <div>
                      <div className="flex items-center justify-between gap-1.5">
                        <span className="rounded border border-neutral-200 bg-white px-1.5 py-0.5 text-xs font-medium text-neutral-700">
                          {t.state_label}
                        </span>
                        <span className="font-mono text-xs text-neutral-500">
                          {t.invite_code}
                        </span>
                      </div>
                      <h4 className="mt-4 text-base font-semibold leading-snug text-neutral-900">{info.title}</h4>
                      <p className="mt-2 min-h-16 text-sm leading-relaxed text-neutral-600">{info.description}</p>
                      <p className="mt-3 border-t border-neutral-200 pt-3 text-xs leading-relaxed text-blue-700">{info.skills}</p>
                      <div className="mt-3 flex items-center gap-1 text-xs text-neutral-500"><BookOpen className="h-3.5 w-3.5" />{stages.length} 个阶段 · 提供分步提示</div>
                    </div>

                    <button
                      type="button"
                      onClick={() => handleStartSession(t.id, currentUser?.display_name || internName, true)}
                      className="mt-3 inline-flex w-full items-center justify-center gap-1.5 rounded-lg bg-neutral-900 px-3 py-2 text-xs font-medium text-white transition-colors hover:bg-neutral-800"
                    >
                      开始练习
                      <ArrowRight className="h-3.5 w-3.5" strokeWidth={1.6} />
                    </button>
                  </div>
                );
              })}
            </div>
          </section>
        </div>

        {/* Dedicated 3: My Historical Sessions */}
        {tasks.some(task => !task.id.startsWith("task_default_")) && <section className="rounded-xl border border-neutral-200 bg-white p-5">
          <h3 className="mb-3 text-sm font-semibold">可参加的企业任务</h3>
          <div className="grid gap-3 md:grid-cols-2">{tasks.filter(task => !task.id.startsWith("task_default_")).map(task => <article key={task.id} className="flex items-center justify-between gap-3 rounded-lg border border-neutral-200 p-3">
            <div><h4 className="text-sm font-medium">{task.title}</h4><p className="mt-1 text-xs text-neutral-500">{task.mode === "exam" ? "正式考核" : "训练模式"} · {task.visibility === "public" ? "公开任务" : "已加入口令任务"}</p></div>
            <button type="button" onClick={() => handleStartSession(task.id)} className="shrink-0 rounded-lg bg-blue-600 px-3 py-2 text-xs font-medium text-white">进入任务</button>
          </article>)}</div>
        </section>}
        <section className="rounded-xl border border-neutral-200 bg-white p-5">
          <div className="mb-3 flex items-center justify-between">
            <h3 className="text-sm font-semibold text-neutral-900">
              实训与考核记录（{mySessions.length}）
            </h3>
            <span className="text-xs text-neutral-400">可恢复进度或查看终审意见</span>
          </div>
          {mySessions.length === 0 ? (
            <p className="rounded-lg bg-neutral-50 p-4 text-center text-xs text-neutral-500">
              暂无历史记录，请在上方输入口令或选择靶场开始。
            </p>
          ) : (
            <div className="grid grid-cols-1 gap-2.5 md:grid-cols-2 lg:grid-cols-3">
              {mySessions.map((ms) => {
                const verdictText =
                  ms.supervisor_decision === "approved"
                    ? "已准予交付"
                    : ms.supervisor_decision === "rejected"
                    ? "已退回补强"
                    : ms.latest_score == null ? "材料待补齐" : "待主管审核";
                const verdictCls =
                  ms.supervisor_decision === "approved"
                    ? "bg-emerald-50 text-emerald-800 border-emerald-200"
                    : ms.supervisor_decision === "rejected"
                    ? "bg-red-50 text-red-800 border-red-200"
                    : "bg-neutral-100 text-neutral-600 border-neutral-200";
                return (
                  <button
                    key={ms.session_id}
                    type="button"
                    onClick={() => handleLoadHistorySession(ms.session_id)}
                    className="flex items-center justify-between gap-3 rounded-lg border border-neutral-200 bg-neutral-50 p-3 text-left transition-colors hover:border-neutral-300 hover:bg-white"
                  >
                    <div className="min-w-0 flex-1">
                      <div className="truncate text-xs font-medium text-neutral-900">
                        [{ms.invite_code}] {ms.task_title}
                      </div>
                      <div className="mt-1 flex items-center gap-2 text-xs text-neutral-500">
                        <span>{ms.mode === "exam" ? "正式考核" : "训练模式"}</span>
                        <span>·</span>
                        <span className="font-mono font-semibold tabular-nums text-neutral-700">
                          {ms.latest_score !== null && ms.latest_score !== undefined
                            ? `${ms.latest_score} 分`
                            : "进行中"}
                        </span>
                      </div>
                    </div>
                    <span className={`shrink-0 rounded-md border px-2 py-0.5 text-xs font-medium ${verdictCls}`}>
                      {verdictText}
                    </span>
                  </button>
                );
              })}
            </div>
          )}
        </section>
      </div>
    );
  }

  // ==================== VIEW B: SINGLE-STAGE FOCUSED PAGE ====================
  const stages = session.pipeline_stages || [];
  const currentStageName = stages[activeStageIdx] || stages[0] || "";
  const stageLabel = (name) => session.lab_id?.startsWith("lab_custom_") && name?.includes("压测") ? "业务与边界验证" : name;
  const currentStageKind = getStageKind(currentStageName);
  const currentStageWeight = session.weights?.[currentStageName] ?? 0;
  const writingGuide = getStageWritingGuide(currentStageName);

  const latestSub = session.latest_submission;
  const review = latestSub?.agent_review || {};
  const deliverables = session.stage_deliverables || {};
  const currentDeliverable = deliverables[currentStageName];
  const currentDefects = review.project_defects || [];
  const personalGaps = review.personal_gaps || [];
  const deliveryGate = session.latest_report?.delivery_gate || {};
  const scoreDelta = session.latest_report?.score_delta;
  const quickQuestions = QUICK_QUESTIONS_BY_LAB[session.lab_id] || [];
  const hasInternChatted = (session.messages || []).some((m) => m.role === "intern");
  const latestMentorHint = [...(session.messages || [])]
    .reverse()
    .find((m) => m.role === "mentor");

  const getStageEarnedScore = (st, idx) => {
    const isFinalQa = idx === stages.length - 1;
    // A code review cannot grade an answer the student has not submitted.
    if (isFinalQa) return session.qa_evaluation?.understanding_score ?? null;
    if (deliverables[st]?.score !== undefined) return deliverables[st].score;
    if (!["coding", "testing"].includes(getStageKind(st))) return null;
    if (review.stage_scores?.[st] !== undefined) return review.stage_scores[st];
    return null;
  };
  const allStagesGraded = Boolean(session.assessment?.scoring_complete);
  const qaScore = session.qa_evaluation?.understanding_score;
  const qaReviewPairs = Array.isArray(session.qa_evaluation?.qa_pairs) ? session.qa_evaluation.qa_pairs : [];
  const qaItemScores = Array.isArray(session.qa_evaluation?.item_scores) ? session.qa_evaluation.item_scores : [];
  const canRetryQA = qaScore !== undefined && latestSub?.gate_passed && latestSub?.sandbox_passed
    && session.supervisor_decision !== "approved" && (session.mode === "training" || session.supervisor_decision === "rejected");
  const hasReturnHistory = session.workstations?.events?.some(event => event.event_type === "supervisor_review" && String(event.payload?.decision).toLowerCase() === "rejected");

  return (
    <div className="mx-auto max-w-[1560px] space-y-4 pb-8">
      {/* Compact Session Header */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-neutral-200 bg-white px-4 py-3">
        <div className="flex flex-wrap items-center gap-2.5">
          <button
            type="button"
            onClick={() => setViewMode("hub")}
            className="inline-flex items-center gap-1 rounded-lg border border-neutral-200 bg-neutral-50 px-2.5 py-1.5 text-xs font-medium text-neutral-700 transition-colors hover:bg-neutral-100"
          >
            <ArrowLeft className="h-3.5 w-3.5" strokeWidth={1.6} />
            任务大厅
          </button>
          <span className="rounded-md border border-neutral-200 bg-neutral-50 px-2 py-0.5 text-xs font-medium text-neutral-700">
            {session.state_label}
          </span>
          <h2 className="text-sm font-semibold text-neutral-900">{session.task_title}</h2>
          <span
            className={`rounded-md px-2 py-0.5 text-xs font-medium ${
              session.mode === "exam"
                ? "bg-red-50 text-red-700"
                : "bg-emerald-50 text-emerald-700"
            }`}
          >
            {session.mode === "exam" ? "企业考核闭卷" : "训练模式"}
          </span>
        </div>

        <div className="flex items-center gap-2">
          <span className="text-xs tabular-nums text-neutral-500">
            及格线 <strong className="font-semibold text-neutral-800">{session.pass_score}</strong> · 红线{" "}
            <strong className="font-semibold text-red-700">{session.redlines?.join(" / ") || "无"}</strong>
          </span>
          {allStagesGraded && (
            <button
              type="button"
              onClick={() => setCertOpen(true)}
              className="inline-flex items-center gap-1 rounded-lg bg-neutral-900 px-3 py-1.5 text-xs font-medium text-white transition-colors hover:bg-neutral-800"
            >
              <Award className="h-3.5 w-3.5" strokeWidth={1.6} />
              能力凭证
            </button>
          )}
        </div>
      </div>

      {review.evaluation_reused && <p className="rounded-lg bg-blue-50 p-3 text-xs text-blue-800">本次复用相同证据已保存的AI评价，未重新调用代码评审模型；静态检查与验收用例仍重新执行。</p>}
      {review.review_suggestions?.length > 0 && <details className="rounded-xl border border-neutral-200 bg-white p-4 text-xs"><summary className="cursor-pointer font-medium text-neutral-700">AI改进建议（不计分，需对照工单确认）</summary><div className="mt-3 space-y-3 leading-6">{review.review_suggestions.map((item, index) => <div key={index}><strong>{item.title}</strong><p className="text-neutral-500">{item.plain_explanation}</p></div>)}</div></details>}
      <WorkstationFlow state={session.workstations} sessionId={session.session_id} onShowToast={onShowToast} />

      {/* Enterprise Supervisor Verdict Banner */}
      {(session.supervisor_decision === "approved" ||
        session.supervisor_decision === "rejected") && (
        <div
          className={`flex flex-wrap items-center justify-between gap-3 rounded-xl border px-4 py-3 text-sm ${
            session.supervisor_decision === "approved"
              ? "border-emerald-200 bg-emerald-50 text-emerald-950"
              : "border-red-200 bg-red-50 text-red-950"
          }`}
        >
          <div className="flex items-center gap-2 font-medium">
            {session.supervisor_decision === "approved" ? (
              <CheckCircle2 className="h-4 w-4 text-emerald-600" strokeWidth={1.6} />
            ) : (
              <ShieldAlert className="h-4 w-4 text-red-600" strokeWidth={1.6} />
            )}
            <span>
              {session.supervisor_decision === "approved"
                ? "企业主管终审通过：准予交付客户或纳入转正评估"
                : "企业主管终审退回：请按评语与缺陷清单定向补强后重交"}
            </span>
          </div>
          {session.supervisor_note && (
            <span className="rounded-lg border border-neutral-200 bg-white px-3 py-1 text-xs font-medium text-neutral-800">
              主管评语：{session.supervisor_note}
            </span>
          )}
          {session.supervisor_decision === "rejected" && <div className="w-full space-y-3 border-t border-red-100 pt-3 text-xs leading-6">
            <p>{qaScore !== undefined && qaScore < 70
              ? `优先补强代码理解追问：当前 ${qaScore} 分，需达到 70 分。按逐题反馈补充业务输入、关键判断或计算、预期结果及验证依据。`
              : "按主管评语选择对应阶段修改。代码变更后重新运行检查，并完成当前版本追问；报告变更可在对应阶段重新提交。"}</p>
            <div className="flex flex-wrap gap-2">
              {canRetryQA && <button type="button" disabled={loadingQA} onClick={handleRetryQA} className="rounded-lg bg-blue-600 px-3 py-2 font-semibold text-white disabled:opacity-50">{qaStarted ? "继续补强答辩" : loadingQA ? "正在载入追问…" : "补强答辩并重新提交"}</button>}
              {stages.map((stage, index) => ["coding", "deliverable"].includes(getStageKind(stage)) && <button key={stage} type="button" disabled={loadingQA} onClick={() => setActiveStageIdx(index)} className="rounded-lg border border-neutral-300 bg-white px-3 py-2 text-neutral-800 disabled:opacity-50">修改{stageLabel(stage)}</button>)}
            </div>
            <p>补强答案或阶段材料提交后，最新结果会更新到原工单，主管再次复核后决定是否通过。</p>
          </div>}
        </div>
      )}

      {session.supervisor_decision === "pending" && hasReturnHistory && <p role="status" className="rounded-xl border border-blue-200 bg-blue-50 px-4 py-3 text-xs leading-6 text-blue-900">{deliveryGate.delivery_ready ? "补强材料已重新提交，等待主管复核。" : "补强记录已更新，请继续完成检查与理解核验；主管可查看最新结果。"}</p>}

      {/* Horizontal Clickable Stage Stepper (Each Stage Has Its Own Page & Weight) */}
      <div className="rounded-xl border border-neutral-200 bg-white p-3">
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:flex lg:items-stretch">
          {stages.map((st, idx) => {
            const isCurrent = idx === activeStageIdx;
            const weight = session.weights?.[st] ?? 0;
            const earned = getStageEarnedScore(st, idx);
            return (
              <button
                key={st}
                type="button"
                onClick={() => setActiveStageIdx(idx)}
                className={`flex flex-1 items-center justify-between gap-2 rounded-lg border px-3 py-2.5 text-left transition-colors ${
                  isCurrent
                    ? "border-blue-600 bg-blue-50 ring-1 ring-blue-600"
                    : "border-neutral-200 bg-white hover:border-neutral-300"
                }`}
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-1.5 text-xs font-semibold text-neutral-900">
                    <span
                      className={`inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-md font-mono text-xs ${
                        isCurrent
                          ? "bg-neutral-900 text-white"
                          : earned !== null
                          ? "bg-emerald-600 text-white"
                          : "bg-neutral-200 text-neutral-600"
                      }`}
                    >
                      {idx + 1}
                    </span>
                    <span className="truncate">{stageLabel(st)}</span>
                  </div>
                  <div className="mt-0.5 pl-6 text-xs tabular-nums text-neutral-500">
                    权重 {weight}%
                  </div>
                </div>
                <span
                  className={`shrink-0 rounded-md px-2 py-0.5 font-mono text-xs font-medium tabular-nums ${
                    earned !== null
                      ? earned >= 75
                        ? "bg-emerald-50 text-emerald-800"
                        : "bg-amber-50 text-amber-800"
                      : "bg-neutral-100 text-neutral-400"
                  }`}
                >
                  {earned !== null ? `${earned}分` : "待完成"}
                </span>
              </button>
            );
          })}
        </div>
      </div>

      {/* ==================== FOCUSED PAGE 1: NON-CODING DELIVERABLE STAGE ==================== */}
      {currentStageKind === "deliverable" && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
          {/* Left: Raw Context + Optional PM Clarification */}
          <div className="space-y-4 lg:col-span-5">
            <div className="rounded-xl border border-neutral-200 bg-white p-4">
              <div className="flex items-center justify-between">
                <h3 className="flex items-center gap-1.5 text-sm font-semibold text-neutral-900">
                  <Flame className="h-4 w-4 text-neutral-500" strokeWidth={1.6} />
                  任务背景与故障线索
                </h3>
                <span className="text-xs text-neutral-400">待整理为工程规范</span>
              </div>
              <p className="mt-2.5 text-xs leading-relaxed text-neutral-700">
                {renderInlineCode(session.brief)}
              </p>
              <pre className="mt-3 max-h-44 overflow-auto whitespace-pre-wrap rounded-lg bg-neutral-900 p-3 font-mono text-xs leading-relaxed text-amber-300">
                {session.incident_logs}
              </pre>
            </div>

            {(session.project_files || []).length > 0 && (
              <div className="rounded-xl border border-neutral-200 bg-white p-4">
                <h3 className="mb-2 text-xs font-semibold text-neutral-800">项目源码与调用关系</h3>
                <p className="mb-2 text-xs text-neutral-500">查看各模块，记录现象、怀疑位置、代码或日志依据及验证方法，再进入编码阶段。</p>
                {(session.project_files || []).map((file) => (
                  <details key={file.path} className="border-t border-neutral-100 py-2">
                    <summary className="cursor-pointer font-mono text-xs text-neutral-700">{file.path}</summary>
                    <pre className="mt-2 max-h-64 overflow-auto whitespace-pre rounded-lg bg-neutral-950 p-3 font-mono text-xs text-neutral-200">
                      {(file.content || "").split("\n").map((line, i) => `${String(i + 1).padStart(3, " ")}  ${line}`).join("\n")}
                    </pre>
                  </details>
                ))}
              </div>
            )}

            {/* Compact PM Clarification Box */}
            <div className="rounded-xl border border-neutral-200 bg-white p-4">
              <div className="mb-2 flex items-center justify-between">
                <h3 className="flex items-center gap-1.5 text-xs font-semibold text-neutral-900">
                  <Bot className="h-4 w-4 text-neutral-500" strokeWidth={1.6} />
                  需求助手 · 有疑问随时提问
                </h3>
              </div>

              <div className="max-h-52 space-y-2 overflow-y-auto pr-1">
                {(session.messages || []).map((m, idx) => {
                  const isIntern = m.role === "intern";
                  return (
                    <div
                      key={idx}
                      className={`rounded-lg border p-2.5 text-xs leading-relaxed ${
                        isIntern
                          ? "ml-6 border-neutral-300 bg-white text-neutral-900"
                          : "mr-4 border-neutral-200 bg-neutral-50 text-neutral-800"
                      }`}
                    >
                      <div className="mb-0.5 text-xs font-semibold text-neutral-700">
                        {m.speaker}
                      </div>
                      <div className="whitespace-pre-wrap">{renderInlineCode(m.content)}</div>
                    </div>
                  );
                })}
                <div ref={chatEndRef} />
              </div>

              {!hasInternChatted && quickQuestions.length > 0 && (
                <div className="mt-2.5 flex flex-wrap gap-1.5">
                  {quickQuestions.map((q) => (
                    <button
                      key={q}
                      type="button"
                      disabled={loadingChat}
                      onClick={() => sendChatMessage(q)}
                      className="rounded-md border border-neutral-200 bg-neutral-50 px-2 py-1 text-xs font-medium text-neutral-700 transition-colors hover:bg-neutral-100"
                    >
                      {q}
                    </button>
                  ))}
                </div>
              )}

              <form onSubmit={handleSendChat} className="mt-2.5 flex gap-2">
                <input
                  type="text"
                  value={chatInput}
                  onChange={(e) => setChatInput(e.target.value)}
                  placeholder="追问具体指标、边界条件或异常策略"
                  className="flex-1 rounded-lg border border-neutral-300 px-3 py-1.5 text-xs focus:border-neutral-900 focus:outline-none"
                />
                <button
                  type="submit"
                  disabled={loadingChat}
                  className="inline-flex items-center gap-1 rounded-lg bg-neutral-900 px-3 py-1.5 text-xs font-medium text-white transition-colors hover:bg-neutral-800 disabled:opacity-50"
                >
                  <Send className="h-3.5 w-3.5" strokeWidth={1.6} />
                  提问
                </button>
              </form>
            </div>
          </div>

          {/* Right: Focused Deliverable Editor + Grading Feedback */}
          <div className="flex flex-col gap-4 lg:col-span-7">
            <div className="rounded-xl border border-neutral-200 bg-white p-5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <FileText className="h-4 w-4 text-neutral-600" strokeWidth={1.6} />
                  <h3 className="text-sm font-semibold text-neutral-900">
                    {writingGuide.title}
                  </h3>
                  <span className="rounded-md bg-neutral-100 px-2 py-0.5 text-xs font-medium tabular-nums text-neutral-700">
                    占总分权重 {currentStageWeight}%
                  </span>
                </div>
                <details className="rounded-lg border border-neutral-200 bg-neutral-50 px-2.5 py-1 text-xs text-neutral-700">
                  <summary className="cursor-pointer">查看填写提纲</summary>
                  <pre className="mt-2 whitespace-pre-wrap font-sans leading-6">{writingGuide.outline}</pre>
                </details>
              </div>

              <p className="mt-2 text-xs leading-relaxed text-neutral-600">
                {writingGuide.description}
              </p>
              <p className="mt-1 text-xs text-neutral-500">草稿自动保存在当前浏览器，刷新后可继续填写。</p>

              <textarea
                rows={14}
                value={deliverableText}
                onChange={(e) => updateDeliverableDraft(e.target.value)}
                placeholder={writingGuide.outline}
                className="mt-3 w-full rounded-lg border border-neutral-300 bg-neutral-50/40 p-3.5 text-xs leading-relaxed text-neutral-900 placeholder:text-neutral-400 focus:placeholder:text-transparent focus:border-neutral-900 focus:bg-white focus:outline-none"
              />

              <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
                <button
                  type="button"
                  onClick={() => handleSubmitDeliverable(currentStageName)}
                  disabled={loadingDeliverable}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-neutral-900 px-4 py-2 text-xs font-medium text-white transition-colors hover:bg-neutral-800 disabled:opacity-60"
                >
                  <CheckCircle2 className="h-4 w-4" strokeWidth={1.6} />
                  {loadingDeliverable
                    ? `正在评估本阶段交付物（已耗时 ${elapsedDeliverableSec}s）...`
                    : "提交报告，获取反馈"}
                </button>

                {activeStageIdx < stages.length - 1 && (
                  <button
                    type="button"
                    onClick={() => setActiveStageIdx((i) => Math.min(stages.length - 1, i + 1))}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-neutral-300 bg-white px-4 py-2 text-xs font-medium text-neutral-700 transition-colors hover:bg-neutral-50"
                  >
                    进入下一阶段：{stageLabel(stages[activeStageIdx + 1])}
                    <ArrowRight className="h-3.5 w-3.5" strokeWidth={1.6} />
                  </button>
                )}
              </div>

              {/* Graded Result Card for This Stage */}
              {currentDeliverable && (
                <div className="mt-4 rounded-lg border border-emerald-200 bg-emerald-50/60 p-4 text-xs">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-emerald-900">
                      本阶段已评分（总分权重 {currentStageWeight}%）
                    </span>
                    <span className="font-mono text-lg font-semibold tabular-nums text-emerald-800">
                      {currentDeliverable.score} / 100 分
                    </span>
                  </div>
                  <p className="mt-1.5 leading-relaxed text-neutral-700">
                    {renderInlineCode(currentDeliverable.summary)}
                  </p>
                  {(currentDeliverable.strengths || []).length > 0 && (
                    <div className="mt-2 space-y-1 text-emerald-900">
                      <div className="font-semibold">亮点：</div>
                      {currentDeliverable.strengths.map((s, i) => (
                        <div key={i}>{renderInlineCode(s)}</div>
                      ))}
                    </div>
                  )}
                  {(currentDeliverable.improvements || []).length > 0 && (
                    <div className="mt-2 space-y-1 text-amber-900">
                      <div className="font-semibold">可继续完善：</div>
                      {currentDeliverable.improvements.map((imp, i) => (
                        <div key={i}>{renderInlineCode(imp)}</div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {/* ==================== FOCUSED PAGE 2: CODING WORKSPACE WITH MULTI-FILE TREE ==================== */}
      {currentStageKind === "coding" && (() => {
        const projectFiles = session.project_files || [];
        const activeFile = projectFiles.find((f) => f.path === activeFilePath) || projectFiles[0] || null;
        const activeFileNumbers = lineNumbers;

        return (
          <div className="rounded-xl border border-slate-200 bg-white p-5">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Code2 className="h-4 w-4 text-slate-700" />
                <h3 className="text-sm font-bold text-slate-900">
                  {currentStageName} · 项目工作区 (
                  <code className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-xs text-slate-800">
                    {activeFile?.path || "candidate.py"}
                  </code>
                  )
                </h3>
                <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-semibold text-slate-700">
                  权重 {currentStageWeight}%
                </span>
                <span className="text-xs text-slate-400">长行可横向滚动</span>
                {pasteCount > 0 && (
                  <span className="rounded bg-amber-100 px-2 py-0.5 text-xs font-semibold text-amber-800">
                    粘贴监测：{pasteCount} 次
                  </span>
                )}
              </div>

              <div className="flex flex-wrap items-center gap-1.5">
                {session.mode === "training" ? (
                  [1, 2, 3].map((lv) => (
                    <button
                      key={lv}
                      type="button"
                      onClick={() => handleHint(lv)}
                      disabled={loadingHint}
                      className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100"
                    >
                      <HelpCircle className="h-3.5 w-3.5" />
                      提示 Lv{lv}
                    </button>
                  ))
                ) : (
                  <span className="inline-flex items-center gap-1 rounded-lg bg-rose-50 px-2.5 py-1 text-xs font-medium text-rose-700">
                    <Lock className="h-3.5 w-3.5" /> 考核闭卷锁提示
                  </span>
                )}
                <button
                  type="button"
                  onClick={() => {
                    const initialFiles = session.starter_project_files || session.project_files || [];
                    setWorkingFiles(initialFiles);
                    setCode(initialFiles[0]?.content ?? session.starter_code ?? "");
                    setActiveFilePath(initialFiles[0]?.path || "candidate.py");
                  }}
                  className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                >
                  <RotateCcw className="h-3.5 w-3.5" />
                  恢复初版
                </button>

              </div>
            </div>

            {latestMentorHint && (
              <div className="mb-3 rounded-lg border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-xs leading-relaxed text-slate-800">
                <strong className="mr-1.5">{latestMentorHint.speaker}：</strong>
                {renderInlineCode(latestMentorHint.content)}
              </div>
            )}

            {(session.memory_context?.recalled_decisions || []).length > 0 && (
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-amber-200 bg-amber-50/70 px-3 py-2 text-xs text-neutral-800">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="rounded bg-amber-100 px-1.5 py-0.5 font-mono text-xs font-semibold text-amber-900">
                    团队经验唤醒 · {session.memory_context.recalled_decisions[0].incident_ref}
                  </span>
                  <span className="font-medium text-neutral-800">
                    {session.memory_context.recalled_decisions[0].title}
                  </span>
                </div>
                <button
                  type="button"
                  onClick={() => setDrawerTabReq({ tab: "memory", ts: Date.now() })}
                  className="rounded-md border border-neutral-300 bg-white px-2.5 py-1 text-xs font-medium text-neutral-800 hover:bg-neutral-50"
                >
                  查看为什么弃用旧写法
                </button>
              </div>
            )}

            <p className="mb-3 text-xs leading-relaxed text-slate-500">结合工单、日志与调用关系自行定位问题。项目文件均可修改，请说明修改依据，并保留原有接口与业务契约。</p>
            {/* Multi-File Project Tree + Editor Split */}
            <div className="flex flex-col overflow-hidden rounded-xl border border-slate-300 md:flex-row">
              {projectFiles.length > 0 && (
                <aside className="w-full shrink-0 border-b border-slate-200 bg-slate-50 p-2.5 md:w-52 md:border-b-0 md:border-r">
                  <div className="mb-2 flex items-center gap-1.5 px-1.5 text-xs font-medium text-neutral-600">
                    <FolderTree className="h-3.5 w-3.5" strokeWidth={1.6} />
                    项目目录结构
                  </div>
                  <div className="space-y-1">
                    {projectFiles.map((pf) => {
                      const isSel = (activeFile?.path || "") === pf.path;
                      return (
                        <button
                          key={pf.path}
                          type="button"
                          onClick={() => {
                            if (activeFile) setWorkingFiles((prev) => prev.map((f) => f.path === activeFile.path ? { ...f, content: code } : f));
                            setActiveFilePath(pf.path);
                            setCode(workingFiles.find((f) => f.path === pf.path)?.content ?? pf.content ?? "");
                          }}
                          className={`flex w-full items-center justify-between gap-1.5 rounded-lg px-2 py-1.5 text-left font-mono text-xs transition ${
                            isSel
                              ? "bg-slate-900 font-semibold text-white"
                              : "text-slate-700 hover:bg-slate-200/70"
                          }`}
                        >
                          <span className="flex min-w-0 items-center gap-1.5 truncate">
                            <FileCode className="h-3.5 w-3.5 shrink-0 opacity-80" />
                            <span className="truncate">{pf.path}</span>
                          </span>

                        </button>
                      );
                    })}
                  </div>
                </aside>
              )}

              <div className="flex flex-1 flex-col bg-slate-950">

                <div className="flex h-[420px] overflow-hidden font-mono text-[13px]">
                  <div
                    ref={gutterRef}
                    className="select-none overflow-hidden border-r border-slate-800 bg-slate-900 px-3 py-3 text-right leading-6 text-slate-500"
                  >
                    {activeFileNumbers.map((ln) => (
                      <div key={ln} className="h-6 leading-6">
                        {ln}
                      </div>
                    ))}
                  </div>
                    <textarea
                      value={code}
                      wrap="off"
                      onChange={(e) => {
                        setCode(e.target.value);
                        setWorkingFiles((prev) => prev.map((f) => f.path === activeFilePath ? { ...f, content: e.target.value } : f));
                      }}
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
              </div>
            </div>

            <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
              <span className="text-xs text-slate-500">{session.isolation_label}</span>
              <button
                type="button"
                onClick={handleSubmitCode}
                disabled={loadingSubmit}
                className="inline-flex shrink-0 items-center gap-1.5 rounded-lg bg-slate-900 px-5 py-2.5 text-sm font-bold text-white hover:bg-slate-800 disabled:opacity-60"
              >
                <Play className="h-4 w-4" />
                {loadingSubmit
                  ? `多智能体评审中（已耗时 ${elapsedSubmitSec}s）...`
                  : "提交验证并进入压测报告 →"}
              </button>
            </div>

            {loadingSubmit && (
              <div className="mt-3 rounded-lg border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-xs leading-relaxed text-slate-700">
                正在依次执行：<strong>0 词元前置门禁</strong> →{" "}
                <strong>自动验收测试</strong> → <strong>3 位专员 Agent 并行取证</strong> →{" "}
                <strong>总审仲裁汇总</strong>（真实推理约需 15–30 秒，已耗时 {elapsedSubmitSec}s）
              </div>
            )}
          </div>
        );
      })()}

      {/* ==================== FOCUSED PAGE 3: ISOLATED TEST & REVIEW REPORT ==================== */}
      {currentStageKind === "testing" && (
        <div className="space-y-4">
          {!latestSub ? (
            <div className="rounded-xl border border-dashed border-neutral-300 bg-white p-10 text-center">
              <p className="text-sm font-medium text-neutral-700">
                尚未提交代码运行隔离压测。请先在编码阶段编辑代码并提交。
              </p>
              <button
                type="button"
                onClick={() => {
                  const codeIdx = stages.findIndex((s) => getStageKind(s) === "coding");
                  if (codeIdx >= 0) setActiveStageIdx(codeIdx);
                }}
                className="mt-4 inline-flex items-center gap-1.5 rounded-lg bg-neutral-900 px-4 py-2 text-xs font-medium text-white transition-colors hover:bg-neutral-800"
              >
                <ArrowLeft className="h-3.5 w-3.5" strokeWidth={1.6} />
                前往编码工作区
              </button>
            </div>
          ) : (
            <>
              {/* Gate + Weighted Score Banner */}
              <div
                className={`flex flex-wrap items-center justify-between gap-4 rounded-xl border p-4 ${
                  deliveryGate.delivery_ready
                    ? "border-emerald-200 bg-emerald-50/70"
                    : "border-red-200 bg-red-50/70"
                }`}
              >
                <div>
                  <div className="flex items-center gap-2 text-sm font-semibold text-neutral-900">
                    {deliveryGate.delivery_ready ? (
                      <CheckCircle2 className="h-4 w-4 text-emerald-600" strokeWidth={1.6} />
                    ) : (
                      <ShieldAlert className="h-4 w-4 text-red-600" strokeWidth={1.6} />
                    )}
                    <span>{deliveryGate.status_label}</span>
                  </div>
                  <p className="mt-1 text-xs text-neutral-700">{deliveryGate.summary}</p>
                </div>

                <div className="flex items-center gap-3">
                  {allStagesGraded && scoreDelta?.prev_score !== null && scoreDelta?.prev_score !== undefined && (
                    <span className="rounded-md border border-neutral-200 bg-white px-2.5 py-1 font-mono text-xs font-medium tabular-nums text-neutral-800">
                      {scoreDelta.prev_score} → {scoreDelta.current_score}（
                      {scoreDelta.score_delta >= 0 ? "+" : ""}
                      {scoreDelta.score_delta}）
                    </span>
                  )}
                  <div className="text-right">
                    <div className="text-xs text-neutral-500">{allStagesGraded ? "综合得分" : "总分待全部阶段完成"}</div>
                    <div className="font-mono text-2xl font-semibold tabular-nums text-neutral-900">
                      {allStagesGraded ? `${session.latest_score ?? "--"} 分` : "待完成"}
                    </div>
                  </div>
                </div>
              </div>

              {/* Sandbox Output */}
              <div className="rounded-xl border border-neutral-200 bg-white p-4">
                <div className="mb-2 flex items-center justify-between">
                  <h3 className="flex items-center gap-1.5 text-sm font-semibold text-neutral-900">
                    <Terminal className="h-4 w-4 text-neutral-600" strokeWidth={1.6} />
                    第 {latestSub.round_no} 轮隔离测试实测日志（权重 {currentStageWeight}%）
                  </h3>
                  <span className="font-mono text-xs tabular-nums text-neutral-500">
                    本阶段得分 {review.stage_scores?.[currentStageName] ?? "--"} 分 · 耗时{" "}
                    {latestSub.sandbox_output?.elapsed_ms ?? 0}ms
                  </span>
                </div>
                <div
                  className={`rounded-lg border p-3 font-mono text-xs leading-relaxed ${
                    latestSub.sandbox_passed
                      ? "border-emerald-200 bg-emerald-50 text-emerald-950"
                      : "border-red-200 bg-red-50 text-red-950"
                  }`}
                >
                  {latestSub.sandbox_output?.stdout}
                </div>
              </div>

              {/* Dual Diagnosis Cards */}
              <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                <div className="rounded-xl border border-neutral-200 bg-white p-4">
                  <h4 className="mb-2 text-xs font-semibold text-neutral-900">
                    1. 项目代码缺点（行号定位）
                  </h4>
                  {currentDefects.length === 0 ? (
                    <p className="rounded-lg bg-neutral-50 p-3 text-xs text-neutral-500">
                      本轮未检出显著代码缺陷。
                    </p>
                  ) : (
                    <div className="space-y-2">
                      {currentDefects.map((d, idx) => (
                        <div
                          key={idx}
                          className={`rounded-lg border p-3 text-xs ${
                            d.severity === "redline"
                              ? "border-red-200 bg-red-50/70"
                              : d.severity === "warning"
                              ? "border-amber-200 bg-amber-50/70"
                              : "border-neutral-200 bg-neutral-50"
                          }`}
                        >
                          <div className="flex items-center gap-1.5 font-medium text-neutral-900">
                            <span className="rounded border border-neutral-200 bg-white px-1.5 py-0.5 font-mono">
                              L{String(d.line || 1).padStart(3, "0")}
                            </span>
                            <span className="text-red-700">[{d.rule_code}]</span>
                            <span>{d.title}</span>
                          </div>
                          <p className="mt-1 leading-relaxed text-neutral-700">
                            {renderInlineCode(d.plain_explanation)}
                          </p>
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                <div className="rounded-xl border border-neutral-200 bg-white p-4">
                  <h4 className="mb-2 text-xs font-semibold text-neutral-900">
                    2. 个人能力不足（思维/流程）
                  </h4>
                  {personalGaps.length === 0 ? (
                    <p className="rounded-lg bg-neutral-50 p-3 text-xs text-neutral-500">
                      整体工程思路清晰。
                    </p>
                  ) : (
                    <ul className="space-y-2">
                      {personalGaps.map((g, idx) => (
                        <li
                          key={idx}
                          className="rounded-lg border border-neutral-200 bg-neutral-50 px-3 py-2.5 text-xs leading-relaxed text-neutral-800"
                        >
                          {renderInlineCode(g)}
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2">
                <button
                  type="button"
                  onClick={() => {
                    const codeIdx = stages.findIndex((s) => getStageKind(s) === "coding");
                    if (codeIdx >= 0) setActiveStageIdx(codeIdx);
                  }}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-neutral-300 bg-white px-4 py-2 text-xs font-medium text-neutral-700 transition-colors hover:bg-neutral-50"
                >
                  <ArrowLeft className="h-3.5 w-3.5" strokeWidth={1.6} />
                  返回修改代码
                </button>
                <button
                  type="button"
                  onClick={() => setActiveStageIdx(stages.length - 1)}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-neutral-900 px-4 py-2 text-xs font-medium text-white transition-colors hover:bg-neutral-800"
                >
                  进入下一阶段：{stages[stages.length - 1]}
                  <ArrowRight className="h-3.5 w-3.5" strokeWidth={1.6} />
                </button>
              </div>
            </>
          )}
        </div>
      )}

      {/* ==================== FOCUSED PAGE 4: ANTI-COPYPASTE Q&A & WEIGHTED SUMMARY ==================== */}
      {currentStageKind === "qa" && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
          {/* Left: Targeted Q&A */}
          <div ref={qaPanelRef} className="rounded-xl border border-neutral-200 bg-white p-6 lg:col-span-8">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <ShieldCheck className="h-4 w-4 text-neutral-600" strokeWidth={1.6} />
                <h3 className="text-sm font-semibold text-neutral-900">
                  {currentStageName} · 工程原理追问
                </h3>
                <span className="rounded-md bg-neutral-100 px-2 py-0.5 text-xs font-medium tabular-nums text-neutral-700">
                  权重 {currentStageWeight}%
                </span>
              </div>
              {qaStarted && (
                <span
                  className={`inline-flex items-center gap-1 rounded-md px-2.5 py-1 font-mono text-xs font-medium tabular-nums ${
                    qaSecondsLeft <= 20
                      ? "bg-red-50 text-red-700"
                      : "bg-neutral-100 text-neutral-800"
                  }`}
                >
                  <Clock className="h-3.5 w-3.5" strokeWidth={1.6} />
                  {qaSecondsLeft}s
                </span>
              )}
            </div>

            {!qaStarted && session.qa_evaluation?.understanding_score === undefined && (
              <div className="mt-4 space-y-3 text-xs text-neutral-600">
                <p className="leading-relaxed">
                  通过已发布验收用例后，系统会根据当前代码生成绑定行号的追问（90秒/题），仅核验本工单范围内的设计与边界。
                </p>
                <button
                  type="button"
                  onClick={handleGenerateQA}
                  disabled={loadingQA || !latestSub?.sandbox_passed}
                  className="w-full rounded-lg bg-neutral-900 px-4 py-2.5 text-xs font-medium text-white transition-colors hover:bg-neutral-800 disabled:cursor-not-allowed disabled:bg-neutral-200 disabled:text-neutral-500"
                >
                  {loadingQA
                    ? `正在生成追问（已耗时 ${elapsedQASec}s）...`
                    : latestSub?.sandbox_passed
                    ? "开始答辩复盘（2 题 · 90 秒/题）"
                    : "请先在测试阶段通过代码验收"}
                </button>
              </div>
            )}

            {qaStarted && qaQuestions[qaActiveIdx] && (
              <div className="mt-4 space-y-3 text-xs">
                {qaScore !== undefined && <p className="rounded-lg border border-blue-100 bg-blue-50 p-3 leading-6 text-blue-900">本次补强沿用当前代码的追问，已带入上次答案供修改。上次评分 {qaScore} 分保留至本次提交，新结果提交后由主管再次复核。</p>}
                <div className="rounded-lg border border-neutral-200 bg-neutral-50 p-3.5">
                  <div className="mb-1 flex items-center justify-between font-medium text-neutral-700">
                    <span>
                      追问 {qaActiveIdx + 1} / {qaQuestions.length} · 绑定行号{" "}
                      {qaQuestions[qaActiveIdx].line_ref}
                    </span>
                    {qaTimedOutMap[qaQuestions[qaActiveIdx].id] && (
                      <span className="text-red-600">已超时（仍可补交）</span>
                    )}
                  </div>
                  <p className="font-medium leading-relaxed text-neutral-900">
                    {renderInlineCode(qaQuestions[qaActiveIdx].question)}
                  </p>
                  {qaQuestions[qaActiveIdx].focus && <div className="mt-3 border-t border-neutral-200 pt-3 text-xs leading-6 text-neutral-600"><p>核心关注：{qaQuestions[qaActiveIdx].focus}</p><p>选题依据：{qaQuestions[qaActiveIdx].selection_reason}</p><p>代码位置：{qaQuestions[qaActiveIdx].file_path} 第 {qaQuestions[qaActiveIdx].file_line} 行</p>{qaQuestions[qaActiveIdx].generation_source === "evidence_rule_fallback" && <p className="text-amber-700">当前使用基于业务规则与代码证据的降级追问。</p>}</div>}
                </div>

                <textarea
                  rows={5}
                  disabled={loadingQA}
                  value={qaAnswers[qaQuestions[qaActiveIdx].id] || ""}
                  onChange={(e) =>
                    setQaAnswers((prev) => ({
                      ...prev,
                      [qaQuestions[qaActiveIdx].id]: e.target.value,
                    }))
                  }
                  onPaste={() => setPasteCount((c) => c + 1)}
                  placeholder="结合本题的业务输入、关键代码和预期结果解释原因，并给出验证依据"
                  className="w-full rounded-lg border border-neutral-300 p-3 text-xs focus:border-neutral-900 focus:outline-none"
                />

                <p className="text-neutral-500">提交前可返回检查和修改答案；每题独立计时，切换后保留已用时间。</p>
                <div className="flex flex-wrap gap-3">
                  <button
                    type="button"
                    onClick={() => handleNavigateQA(qaActiveIdx - 1)}
                    disabled={loadingQA || qaActiveIdx === 0}
                    className="inline-flex items-center justify-center gap-1 rounded-lg border border-neutral-300 bg-white px-4 py-2.5 text-xs font-medium text-neutral-700 transition-colors hover:bg-neutral-50 disabled:cursor-not-allowed disabled:opacity-40"
                  >
                    <ArrowLeft className="h-3.5 w-3.5" strokeWidth={1.6} />
                    上一题
                  </button>
                  <button
                    type="button"
                    onClick={handleNextOrSubmitQA}
                    disabled={loadingQA}
                    className="min-w-0 flex-1 rounded-lg bg-neutral-900 px-4 py-2.5 text-xs font-medium text-white transition-colors hover:bg-neutral-800 disabled:cursor-not-allowed disabled:opacity-60"
                  >
                    {loadingQA
                      ? `正在评估并生成凭证（已耗时 ${elapsedQASec}s）...`
                      : qaActiveIdx < qaQuestions.length - 1
                      ? "下一题 →"
                      : qaScore !== undefined ? "提交补强答辩并重新送审" : "提交终审答辩并生成能力凭证"}
                  </button>
                </div>
              </div>
            )}

            {session.qa_evaluation?.understanding_score !== undefined && !qaStarted && (
              <div className="mt-4 space-y-3">
                <div className={`rounded-lg border p-4 text-xs ${qaScore >= 70 ? "border-emerald-200 bg-emerald-50/70" : "border-amber-200 bg-amber-50/70"}`}>
                  <div className={`flex items-center justify-between font-semibold ${qaScore >= 70 ? "text-emerald-900" : "text-amber-900"}`}>
                    <span>原理核验评级：{session.qa_evaluation.verdict}</span>
                    <span className="font-mono text-lg tabular-nums">
                      {session.qa_evaluation.understanding_score} 分
                    </span>
                  </div>
                  <p className="mt-1.5 leading-relaxed text-neutral-700">
                    {renderInlineCode(session.qa_evaluation.feedback)}
                  </p>
                </div>
                {qaReviewPairs.length > 0 && <details className="rounded-lg border border-neutral-200 p-3 text-xs leading-6"><summary className="cursor-pointer font-medium">查看逐题反馈与上次作答（{qaReviewPairs.length} 题）</summary><div className="mt-3 space-y-3">{qaReviewPairs.map((pair, index) => {
                  const item = qaItemScores.find(score => score.id === pair.id);
                  return <div key={pair.id} className="rounded-lg bg-neutral-50 p-3"><p className="font-medium">{index + 1}. {pair.question}</p><p className="mt-1 whitespace-pre-wrap text-neutral-600">上次作答：{pair.answer}</p><p className="mt-1 text-amber-900">{item?.score !== undefined ? `${item.score} 分 · ` : ""}{item?.comment || session.qa_evaluation.feedback}</p></div>;
                })}</div></details>}
                {canRetryQA && <div className="space-y-2 text-xs leading-6 text-neutral-600"><p>结合逐题反馈修改回答后再次提交，系统会重新核验理解并更新原工单的审核材料。</p><button type="button" disabled={loadingQA} onClick={handleRetryQA} className="w-full rounded-lg bg-blue-600 px-4 py-2.5 font-semibold text-white disabled:opacity-50">{loadingQA ? "正在载入追问…" : "补强答辩并重新提交"}</button></div>}
                <button
                  type="button"
                  disabled={!allStagesGraded}
                  onClick={() => setCertOpen(true)}
                  className="inline-flex w-full items-center justify-center gap-1.5 rounded-lg bg-neutral-900 px-4 py-2.5 text-xs font-medium text-white transition-colors hover:bg-neutral-800"
                >
                  <Award className="h-4 w-4" strokeWidth={1.6} />
                  查看能力凭证与雷达图
                </button>
              </div>
            )}
          </div>

          {/* Right: Complete Weighted Breakdown Per Stage */}
          <div className="rounded-xl border border-neutral-200 bg-white p-5 lg:col-span-5">
            <h3 className="text-sm font-semibold text-neutral-900">
              各阶段权重得分明细
            </h3>
            <p className="mt-1 text-xs text-neutral-500">
              各阶段权重占比与对加权总分的贡献：
            </p>
            <div className="mt-3 space-y-2.5 text-xs">
              {stages.map((st, idx) => {
                const w = session.weights?.[st] ?? 0;
                const sc = getStageEarnedScore(st, idx);
                const contrib = sc !== null ? ((sc * w) / 100).toFixed(1) : "--";
                return (
                  <div key={st} className="rounded-lg border border-neutral-200 bg-neutral-50 p-3">
                    <div className="flex items-center justify-between font-medium text-neutral-900">
                      <span>
                        {idx + 1}. {stageLabel(st)}（权重 {w}%）
                      </span>
                      <span className="font-mono font-semibold tabular-nums text-neutral-900">
                        {sc !== null ? `${sc} 分` : "待完成"}
                      </span>
                    </div>
                    <div className="mt-1 flex items-center justify-between text-xs text-neutral-500">
                      <span className="tabular-nums">加权贡献：{contrib} 分</span>
                      <button
                        type="button"
                        onClick={() => setActiveStageIdx(idx)}
                        className="font-medium text-neutral-700 underline hover:text-neutral-900"
                      >
                        查看本页
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>

            <div className="mt-4 flex items-center justify-between rounded-lg bg-neutral-900 px-4 py-3 text-white">
              <span className="text-xs font-medium">{allStagesGraded ? `总加权分（及格线 ${session.pass_score}）` : "全部阶段完成后计算总分"}</span>
              <span className="font-mono text-xl font-semibold tabular-nums">
                {allStagesGraded ? `${session.latest_score ?? "--"} 分` : "待完成"}
              </span>
            </div>
          </div>
        </div>
      )}

      {/* Right-Edge Collapsible Slide-Over Drawer (Hidden Until Clicked) */}
      <TelemetryDrawer session={session} externalTabRequest={drawerTabReq} />

      <CertificateModal
        open={certOpen}
        onClose={() => setCertOpen(false)}
        data={{
          ...session,
          ...review,
          delivery_gate: deliveryGate,
          sandbox_output: latestSub?.sandbox_output,
          redline_violations: latestSub?.redline_violations,
          certificate: session.latest_report?.certificate,
        }}
      />
    </div>
  );
}
