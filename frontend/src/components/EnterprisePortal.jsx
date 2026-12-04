import React, { useEffect, useState } from "react";
import {
  Award,
  BookOpen,
  CheckCircle2,
  ClipboardCheck,
  FileCheck2,
  FileCode,
  PlusCircle,
  ShieldAlert,
  ShieldCheck,
  Sliders,
  ThumbsDown,
  ThumbsUp,
} from "lucide-react";
import { api } from "../api";
import CertificateModal from "./CertificateModal";
import { renderInlineCode } from "../utils/inlineCode";

export default function EnterprisePortal({
  labs,
  isActive,
  onTaskCreatedAndLaunch,
  onShowToast,
}) {
  const [subTab, setSubTab] = useState("publish"); // publish | review | norms
  const [baselines, setBaselines] = useState([]);
  const [norms, setNorms] = useState([]);

  // Task Config state
  const [selectedBaselineId, setSelectedBaselineId] = useState("anti_loss");
  const [selectedLabId, setSelectedLabId] = useState("lab_concurrency_hotfix");
  const [mode, setMode] = useState("training");
  const [customTitle, setCustomTitle] = useState("");
  const [customBrief, setCustomBrief] = useState("");
  const [weights, setWeights] = useState({});
  const [redlines, setRedlines] = useState(["CWE-362", "CWE-89", "CWE-798"]);
  const [budgetCny, setBudgetCny] = useState(1.0);
  const [passScore, setPassScore] = useState(75);
  const [creating, setCreating] = useState(false);
  const [lastCreatedTask, setLastCreatedTask] = useState(null);

  // Custom norm uploader with live desensitization preview
  const [normCode, setNormCode] = useState("CUSTOM-01");
  const [normTitle, setNormTitle] = useState("禁止测试环境密钥与生产数据库直连");
  const [normContent, setNormContent] = useState(
    "禁止在代码中保留测试密钥 sk-test1234567890 或内网地址 mysql://root:pass@192.168.1.20/prod 与联系人手机 13812345678。"
  );
  const [normRedline, setNormRedline] = useState(true);
  const [normAccessRole, setNormAccessRole] = useState("all");
  const [sanitizePreview, setSanitizePreview] = useState(null);
  const [normSubView, setNormSubView] = useState("norms"); // norms | relations | sops | query
  const [memoryOverview, setMemoryOverview] = useState({
    episodic_norms: [],
    semantic_relations: [],
    procedural_sops: [],
  });
  const [memQueryText, setMemQueryText] = useState("手机号日志还能打明文吗？去年旧版不是允许吗？");
  const [memQueryRole, setMemQueryRole] = useState("intern");
  const [memQueryResult, setMemQueryResult] = useState(null);
  const [loadingMemQuery, setLoadingMemQuery] = useState(false);
  const [consolidatingSop, setConsolidatingSop] = useState(false);

  // Review workbench state
  const [reports, setReports] = useState([]);
  const [selectedSessionId, setSelectedSessionId] = useState(null);
  const [reportDetail, setReportDetail] = useState(null);
  const [supervisorNote, setSupervisorNote] = useState("");
  const [certOpen, setCertOpen] = useState(false);

  const loadMetadata = async () => {
    try {
      const [bRes, mRes] = await Promise.all([
        api.getBaselines(),
        api.getMemoryOverview().catch(() => null),
      ]);
      setBaselines(bRes.baselines || []);
      setNorms(bRes.norms || []);
      if (mRes) setMemoryOverview(mRes);
    } catch (err) {
      onShowToast?.(err.message, "error");
    }
  };

  const loadReports = async () => {
    try {
      const rRes = await api.getReports();
      const list = rRes.reports || [];
      setReports(list);
      if (list.length > 0 && !selectedSessionId) {
        handleSelectReport(list[0].session_id);
      }
    } catch (err) {
      onShowToast?.(err.message, "error");
    }
  };

  useEffect(() => {
    loadMetadata();
    loadReports();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (isActive) {
      loadReports();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isActive]);

  // Sync weights whenever lab changes
  useEffect(() => {
    const lab = labs.find((l) => l.id === selectedLabId);
    if (lab) {
      const wObj = {};
      lab.pipeline_stages.forEach((s, idx) => {
        wObj[s] = lab.default_weights[idx];
      });
      setWeights(wObj);
    }
  }, [selectedLabId, labs]);

  const applyBaseline = (b) => {
    setSelectedBaselineId(b.id);
    setSelectedLabId(b.recommended_lab_id);
    setRedlines(b.redlines || []);
    setPassScore(b.pass_score || 75);
    setBudgetCny(b.budget_cny || 1.0);
    const lab = labs.find((l) => l.id === b.recommended_lab_id);
    if (lab) {
      const rawW = b.weights_by_state?.[lab.project_state] || lab.default_weights;
      const wObj = {};
      lab.pipeline_stages.forEach((s, i) => {
        wObj[s] = rawW[i];
      });
      setWeights(wObj);
    }
    onShowToast?.(`已套用模板：${b.name}`, "info");
  };

  const handleWeightChange = (stage, newVal) => {
    const clamped = Math.max(0, Math.min(100, Number(newVal) || 0));
    const keys = Object.keys(weights);
    if (keys.length <= 1) return;
    const otherKeys = keys.filter((k) => k !== stage);
    const remaining = 100 - clamped;
    const oldOthersSum = otherKeys.reduce((acc, k) => acc + (weights[k] || 0), 0);

    const next = { ...weights, [stage]: clamped };
    if (oldOthersSum <= 0) {
      const each = Math.floor(remaining / otherKeys.length);
      otherKeys.forEach((k, i) => {
        next[k] = i === otherKeys.length - 1 ? remaining - each * (otherKeys.length - 1) : each;
      });
    } else {
      let allocated = 0;
      otherKeys.forEach((k, i) => {
        if (i === otherKeys.length - 1) {
          next[k] = Math.max(0, remaining - allocated);
        } else {
          const share = Math.round(((weights[k] || 0) / oldOthersSum) * remaining);
          next[k] = share;
          allocated += share;
        }
      });
    }
    setWeights(next);
  };

  const handlePublishTask = async () => {
    setCreating(true);
    try {
      const payload = {
        title: customTitle || undefined,
        lab_id: selectedLabId,
        mode,
        baseline_id: selectedBaselineId,
        custom_brief: customBrief,
        weights,
        redlines,
        budget_cny: Number(budgetCny),
        pass_score: Number(passScore),
      };
      const created = await api.createTask(payload);
      setLastCreatedTask(created);
      onTaskCreatedAndLaunch?.(created.id, created.invite_code);
    } catch (err) {
      onShowToast?.(err.message, "error");
    } finally {
      setCreating(false);
    }
  };

  const handlePreviewSanitize = async () => {
    try {
      const res = await api.checkNormConflict({
        title: normTitle,
        code: normCode,
        category: "企业自定义规范",
        severity: normRedline ? "redline" : "warning",
        is_redline: normRedline,
        access_role: normAccessRole,
        content: normContent,
      });
      setSanitizePreview(res);
    } catch (err) {
      onShowToast?.(err.message, "error");
    }
  };

  const handleSaveCustomNorm = async () => {
    try {
      const res = await api.createNorm({
        title: normTitle,
        code: normCode,
        category: "企业自定义规范",
        severity: normRedline ? "redline" : "warning",
        is_redline: normRedline,
        access_role: normAccessRole,
        content: normContent,
      });
      const supMsg = res.supersedes_code ? `，已归档旧版 ${res.supersedes_code}` : "";
      onShowToast?.(
        `[${res.code}@${res.version}] 已脱敏 ${res.replacements_count} 处并入库${supMsg}`,
        "success"
      );
      setSanitizePreview(null);
      loadMetadata();
    } catch (err) {
      onShowToast?.(err.message, "error");
    }
  };

  const handleQueryMemory = async (overrideQuery, overrideRole) => {
    const q = (overrideQuery ?? memQueryText).trim();
    const r = overrideRole ?? memQueryRole;
    if (!q) return;
    if (overrideQuery !== undefined) setMemQueryText(overrideQuery);
    if (overrideRole !== undefined) setMemQueryRole(overrideRole);
    setLoadingMemQuery(true);
    try {
      const res = await api.queryMemory({ query: q, role: r, query_type: "auto" });
      setMemQueryResult(res);
    } catch (err) {
      onShowToast?.(err.message, "error");
    } finally {
      setLoadingMemQuery(false);
    }
  };

  const handleConsolidateSop = async () => {
    if (!selectedSessionId || consolidatingSop) return;
    setConsolidatingSop(true);
    try {
      const sop = await api.consolidateSessionSop(selectedSessionId);
      onShowToast?.(`已沉淀团队 SOP：${sop.title}`, "success");
      loadMetadata();
    } catch (err) {
      onShowToast?.(err.message, "error");
    } finally {
      setConsolidatingSop(false);
    }
  };

  const handleSelectReport = async (sessionId) => {
    setSelectedSessionId(sessionId);
    try {
      const detail = await api.getReportDetail(sessionId);
      setReportDetail(detail);
      setSupervisorNote(detail.supervisor_note || "");
    } catch (err) {
      onShowToast?.(err.message, "error");
    }
  };

  const handleDecision = async (decision) => {
    if (!selectedSessionId) return;
    try {
      await api.submitDecision(selectedSessionId, decision, supervisorNote);
      onShowToast?.(
        decision === "approved" ? "已签批通过，准予交付。" : "已退回实习生定向补强。",
        decision === "approved" ? "success" : "info"
      );
      await loadReports();
      await handleSelectReport(selectedSessionId);
    } catch (err) {
      onShowToast?.(err.message, "error");
    }
  };

  const weightSum = Object.values(weights).reduce((a, b) => a + Number(b || 0), 0);

  return (
    <div className="mx-auto max-w-6xl space-y-5">
      {/* Clean Single-Row Sub-Navigation */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 pb-3">
        <div className="flex gap-2">
          <button
            type="button"
            onClick={() => setSubTab("publish")}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-2 text-xs font-semibold transition ${
              subTab === "publish"
                ? "bg-slate-900 text-white"
                : "border border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
            }`}
          >
            <Sliders className="h-3.5 w-3.5" />
            发布任务
          </button>
          <button
            type="button"
            onClick={() => {
              setSubTab("review");
              loadReports();
            }}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-2 text-xs font-semibold transition ${
              subTab === "review"
                ? "bg-slate-900 text-white"
                : "border border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
            }`}
          >
            <ClipboardCheck className="h-3.5 w-3.5" />
            验收审核（{reports.length}）
          </button>
          <button
            type="button"
            onClick={() => setSubTab("norms")}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-2 text-xs font-semibold transition ${
              subTab === "norms"
                ? "bg-slate-900 text-white"
                : "border border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
            }`}
          >
            <BookOpen className="h-3.5 w-3.5" />
            规范管理（{norms.length}）
          </button>
        </div>

        <span className="text-xs text-slate-500">
          发布任务后生成考核口令，实习生凭口令作答并提交主管终审
        </span>
      </div>

      {/* ==================== TAB 1: PUBLISH TASK ==================== */}
      {subTab === "publish" && (
        <div className="mx-auto max-w-3xl space-y-4">
          <div className="rounded-xl border border-slate-200 bg-white p-6">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-4">
              <div>
                <h2 className="text-base font-bold text-slate-900">发布实训 / 考核任务</h2>
                <p className="mt-0.5 text-xs text-slate-500">
                  选择课题、分配阶段评分权重与红线项，系统自动生成口令供实习生领取
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="text-xs text-slate-400">快速套用模板：</span>
                {baselines.map((b) => (
                  <button
                    key={b.id}
                    type="button"
                    onClick={() => applyBaseline(b)}
                    className={`rounded-lg border px-2.5 py-1 text-xs font-medium transition ${
                      selectedBaselineId === b.id
                        ? "border-slate-900 bg-slate-900 text-white"
                        : "border-slate-200 bg-slate-50 text-slate-700 hover:bg-slate-100"
                    }`}
                  >
                    {b.name}
                  </button>
                ))}
              </div>
            </div>

            <div className="mt-4 space-y-4">
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <div>
                  <label className="text-xs font-semibold text-slate-700">选择课题</label>
                  <select
                    value={selectedLabId}
                    onChange={(e) => setSelectedLabId(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs font-medium text-slate-900"
                  >
                    {labs.map((l) => (
                      <option key={l.id} value={l.id}>
                        [{l.state_label}] {l.title}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="text-xs font-semibold text-slate-700">任务模式</label>
                  <select
                    value={mode}
                    onChange={(e) => setMode(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs font-medium text-slate-900"
                  >
                    <option value="training">训练模式（允许渐进提示与参考对比）</option>
                    <option value="exam">正式考核（闭卷锁提示 + 粘贴监测）</option>
                  </select>
                </div>
              </div>

              <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
                <div>
                  <label className="text-xs font-semibold text-slate-700">
                    任务名称（可选）
                  </label>
                  <input
                    type="text"
                    value={customTitle}
                    onChange={(e) => setCustomTitle(e.target.value)}
                    placeholder="留空按课题与模式命名"
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                  />
                </div>
                <div>
                  <label className="text-xs font-semibold text-slate-700">交付及格线</label>
                  <input
                    type="number"
                    min="40"
                    max="99"
                    value={passScore}
                    onChange={(e) => setPassScore(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                  />
                </div>
                <div>
                  <label className="text-xs font-semibold text-slate-700">
                    单人推理预算上限 (¥)
                  </label>
                  <input
                    type="number"
                    step="0.1"
                    min="0.1"
                    max="20"
                    value={budgetCny}
                    onChange={(e) => setBudgetCny(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                  />
                </div>
              </div>

              {/* Stage Weights */}
              <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-3.5">
                <div className="mb-2 flex items-center justify-between text-xs">
                  <span className="font-semibold text-slate-800">
                    阶段评分权重（合计须等于 100%）
                  </span>
                  <span
                    className={`font-mono font-bold ${
                      Math.abs(weightSum - 100) <= 0.5 ? "text-emerald-700" : "text-rose-600"
                    }`}
                  >
                    当前合计：{weightSum}%
                  </span>
                </div>
                <div className="space-y-2">
                  {Object.entries(weights).map(([stage, val]) => (
                    <div key={stage} className="flex items-center gap-3 text-xs">
                      <span className="w-44 truncate font-medium text-slate-700">{stage}</span>
                      <input
                        type="range"
                        min="0"
                        max="80"
                        value={val}
                        onChange={(e) => handleWeightChange(stage, e.target.value)}
                        className="flex-1 accent-slate-900"
                      />
                      <span className="w-10 text-right font-mono font-bold text-slate-900">
                        {val}%
                      </span>
                    </div>
                  ))}
                </div>
              </div>

              {/* Redline Checkboxes */}
              <div>
                <div className="mb-1.5 flex items-center justify-between text-xs">
                  <span className="font-semibold text-slate-800">
                    交付红线一票否决项（命中即阻断交付）
                  </span>
                  <button
                    type="button"
                    onClick={() => setSubTab("norms")}
                    className="text-slate-500 underline hover:text-slate-900"
                  >
                    前往“规范管理”新增自定义红线
                  </button>
                </div>
                <div className="flex flex-wrap gap-2">
                  {norms
                    .filter((n) => n.is_redline && n.status !== "superseded" && n.access_role !== "enterprise_only")
                    .map((n) => {
                      const checked = redlines.includes(n.code);
                      return (
                        <label
                          key={n.code}
                          className={`inline-flex cursor-pointer items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs ${
                            checked
                              ? "border-rose-300 bg-rose-50 font-semibold text-rose-900"
                              : "border-slate-200 bg-white text-slate-600"
                          }`}
                        >
                          <input
                            type="checkbox"
                            checked={checked}
                            onChange={() =>
                              setRedlines((prev) =>
                                prev.includes(n.code)
                                  ? prev.filter((c) => c !== n.code)
                                  : [...prev, n.code]
                              )
                            }
                          />
                          <span>
                            [{n.code}] {n.title}
                          </span>
                        </label>
                      );
                    })}
                </div>
              </div>

              <div>
                <label className="text-xs font-semibold text-slate-700">
                  补充业务背景（可选）
                </label>
                <textarea
                  rows={2}
                  value={customBrief}
                  onChange={(e) => setCustomBrief(e.target.value)}
                  placeholder="例如：本工单对应双十二大促核心券包接口，严禁超卖与明文打印客户号码..."
                  className="mt-1 w-full rounded-lg border border-slate-300 p-2.5 text-xs"
                />
              </div>

              <div className="flex items-center justify-end gap-3 border-t border-slate-100 pt-3">
                <button
                  type="button"
                  onClick={handlePublishTask}
                  disabled={creating}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-5 py-2.5 text-xs font-bold text-white hover:bg-slate-800 disabled:opacity-60"
                >
                  <PlusCircle className="h-4 w-4" />
                  {creating ? "创建中..." : "发布任务并生成口令"}
                </button>
              </div>
            </div>
          </div>

          {lastCreatedTask && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs text-emerald-950">
              <span>
                任务已创建：<strong>{lastCreatedTask.title}</strong>
              </span>
              <span>
                考核口令：{" "}
                <code className="rounded bg-white px-2 py-0.5 font-mono text-sm font-bold text-emerald-800">
                  {lastCreatedTask.invite_code}
                </code>
              </span>
            </div>
          )}
        </div>
      )}

      {/* ==================== TAB 2: SUPERVISOR REVIEW ==================== */}
      {subTab === "review" && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
          {/* Session List */}
          <div className="rounded-xl border border-slate-200 bg-white p-4 lg:col-span-4">
            <h3 className="mb-3 text-sm font-bold text-slate-900">实习生提交列表</h3>
            {reports.length === 0 ? (
              <p className="rounded-lg bg-slate-50 p-4 text-xs text-slate-500">
                暂无提交记录，请先在学生端完成任务提交。
              </p>
            ) : (
              <div className="space-y-2">
                {reports.map((rep) => {
                  const active = selectedSessionId === rep.session_id;
                  return (
                    <div
                      key={rep.session_id}
                      onClick={() => handleSelectReport(rep.session_id)}
                      className={`cursor-pointer rounded-lg border p-3 text-xs transition ${
                        active
                          ? "border-slate-900 bg-slate-50"
                          : "border-slate-200 hover:border-slate-300"
                      }`}
                    >
                      <div className="flex items-center justify-between font-bold">
                        <span className="text-slate-900">
                          {rep.intern_name} · {rep.mode === "exam" ? "考核" : "训练"}
                        </span>
                        <span className="font-mono text-sm text-slate-900">
                          {rep.latest_score ?? "--"} 分
                        </span>
                      </div>
                      <div className="mt-1 truncate text-slate-600">{rep.task_title}</div>
                      <div className="mt-2 flex flex-wrap items-center gap-1.5">
                        <span
                          className={`rounded-md px-2 py-0.5 text-[11px] font-medium ${
                            rep.delivery_ready
                              ? "bg-emerald-100 text-emerald-800"
                              : "bg-rose-100 text-rose-800"
                          }`}
                        >
                          {rep.delivery_ready ? "可交付" : "未达标/阻断"}
                        </span>
                        <span className="rounded-md bg-neutral-100 px-2 py-0.5 text-[11px] text-neutral-600">
                          {rep.supervisor_decision === "approved"
                            ? "已准予交付"
                            : rep.supervisor_decision === "rejected"
                            ? "已退回补强"
                            : "待终审"}
                        </span>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          {/* Detail Inspection */}
          <div className="rounded-xl border border-slate-200 bg-white p-5 lg:col-span-8">
            {!reportDetail ? (
              <div className="py-16 text-center text-xs text-slate-400">
                请在左侧选择一名实习生的提交记录进行验收审核。
              </div>
            ) : (
              <div className="space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 pb-3">
                  <div>
                    <h3 className="text-base font-bold text-slate-900">
                      {reportDetail.intern_name} — {reportDetail.task_title}
                    </h3>
                    <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-slate-500">
                      <span>提交 {reportDetail.rounds_count} 轮</span>
                      <span>·</span>
                      <span>推理成本 ¥{(reportDetail.total_cost_cny || 0).toFixed(4)}</span>
                      <span>·</span>
                      <span
                        className={
                          reportDetail.paste_events_count > 0
                            ? "font-bold text-amber-700"
                            : ""
                        }
                      >
                        粘贴监测 {reportDetail.paste_events_count} 次
                      </span>
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() => setCertOpen(true)}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-semibold text-slate-800 hover:bg-slate-100"
                  >
                    <Award className="h-4 w-4 text-slate-700" />
                    能力凭证与雷达图
                  </button>
                </div>

                {/* Delivery Gate Banner */}
                <div
                  className={`flex items-center justify-between rounded-lg border p-3 text-xs ${
                    reportDetail.delivery_gate?.delivery_ready
                      ? "border-emerald-200 bg-emerald-50 text-emerald-900"
                      : "border-rose-200 bg-rose-50 text-rose-900"
                  }`}
                >
                  <div className="flex items-center gap-2 font-bold">
                    {reportDetail.delivery_gate?.delivery_ready ? (
                      <CheckCircle2 className="h-4 w-4 text-emerald-600" />
                    ) : (
                      <ShieldAlert className="h-4 w-4 text-rose-600" />
                    )}
                    <span>
                      {reportDetail.delivery_gate?.status_label || "尚未完成提交验收"}
                    </span>
                  </div>
                  <span className="font-mono text-base font-semibold tabular-nums">
                    {reportDetail.latest_score ?? "--"} 分（及格线 {reportDetail.pass_score}）
                  </span>
                </div>

                {/* Stage Score Bars + Sandbox */}
                <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                  <div className="rounded-lg border border-slate-200 p-3">
                    <div className="mb-2 text-xs font-bold text-slate-800">
                      各阶段权重与得分
                    </div>
                    <div className="space-y-2 text-xs">
                      {Object.entries(reportDetail.weights || {}).map(([stage, w]) => {
                        const sc = reportDetail.stage_scores?.[stage] ?? 0;
                        return (
                          <div key={stage}>
                            <div className="flex justify-between text-xs">
                              <span className="text-slate-700">
                                {stage}（{w}%）
                              </span>
                              <span className="font-mono font-bold text-slate-900">{sc} 分</span>
                            </div>
                            <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-slate-100">
                              <div
                                className="h-full bg-slate-800"
                                style={{ width: `${sc}%` }}
                              />
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  </div>

                  <div className="rounded-lg border border-slate-200 p-3 text-xs">
                    <div className="mb-2 text-xs font-bold text-slate-800">
                      隔离压测与红线门禁实据
                    </div>
                    <div className="rounded-lg bg-slate-900 p-2.5 font-mono text-xs text-slate-100">
                      {reportDetail.sandbox_output?.stdout || "暂无压测日志"}
                    </div>
                    {(reportDetail.redline_violations || []).length > 0 && (
                      <div className="mt-2 space-y-1">
                        {reportDetail.redline_violations.map((v, i) => (
                          <div
                            key={i}
                            className="rounded bg-rose-50 px-2 py-1 text-xs font-semibold text-rose-800"
                          >
                            红线阻断 [{v.code}]：{v.title}
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                </div>

                {/* Code Diff + Anti-copypaste Q&A Transcript */}
                <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                  <div className="rounded-lg border border-slate-200 p-3">
                    <div className="mb-1.5 flex items-center gap-1.5 text-xs font-bold text-slate-800">
                      <FileCode className="h-3.5 w-3.5 text-slate-700" />
                      <span>代码改动 Unified Diff</span>
                      <span className="ml-auto text-[11px] font-normal text-slate-400">
                        支持横向滚动
                      </span>
                    </div>
                    <pre className="max-h-48 overflow-auto whitespace-pre rounded-lg bg-slate-950 p-2.5 font-mono text-xs text-emerald-300">
                      {reportDetail.code_diff}
                    </pre>
                  </div>

                  <div className="rounded-lg border border-slate-200 p-3 text-xs">
                    <div className="mb-1.5 flex items-center gap-1.5 font-bold text-slate-800">
                      <FileCheck2 className="h-3.5 w-3.5 text-slate-700" />
                      靶向追问原件（{reportDetail.qa_evaluation?.verdict || "待完成"}）
                    </div>
                    {(reportDetail.qa_evaluation?.qa_pairs || []).length === 0 ? (
                      <p className="text-slate-400">实习生尚未提交靶向追问回答。</p>
                    ) : (
                      <div className="max-h-48 space-y-2 overflow-y-auto pr-1">
                        {reportDetail.qa_evaluation.qa_pairs.map((pair, idx) => (
                          <div key={idx} className="rounded-lg bg-slate-50 p-2">
                            <div className="font-semibold text-slate-800">
                              [{pair.line_ref}] {renderInlineCode(pair.question)}
                            </div>
                            <div className="mt-1 text-slate-600">
                              答：{pair.answer || "(未作答)"}（用时 {pair.elapsed_sec}s）
                            </div>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                </div>

                {/* Multi-Agent Arbitration Trace Strip */}
                {(reportDetail.agent_trace || []).length > 0 && (
                  <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs">
                    <div className="mb-2 space-y-1">
                      <div className="font-bold text-slate-900">
                        多智能体并行工具取证与仲裁轨迹
                      </div>
                      {reportDetail.arbitration_summary && (
                        <p className="font-normal leading-relaxed text-slate-700">
                          {renderInlineCode(reportDetail.arbitration_summary)}
                        </p>
                      )}
                    </div>
                    <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4">
                      {reportDetail.agent_trace.map((ag, idx) => (
                        <div
                          key={idx}
                          className="rounded-lg border border-slate-200 bg-white p-2"
                        >
                          <div className="font-bold text-slate-900">{ag.role_badge}</div>
                          <div className="mt-1 flex flex-wrap gap-1">
                            {(ag.tools_called || []).map((tc, tIdx) => (
                              <span
                                key={tIdx}
                                className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[11px] text-slate-700"
                              >
                                {tc.tool}
                              </span>
                            ))}
                          </div>
                          <div className="mt-1 line-clamp-2 text-slate-600">{ag.conclusion}</div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {/* Supervisor Final Sign-off */}
                <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                  <div className="mb-2 text-xs font-bold text-slate-800">主管终审意见</div>
                  <div className="flex flex-wrap gap-2">
                    <input
                      type="text"
                      value={supervisorNote}
                      onChange={(e) => setSupervisorNote(e.target.value)}
                      placeholder="填写终审评语（例如：并发事务锁理解清晰，准予接入正式项目交付）..."
                      className="flex-1 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs"
                    />
                    <button
                      type="button"
                      onClick={() => handleDecision("approved")}
                      className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-3.5 py-2 text-xs font-bold text-white hover:bg-emerald-700"
                    >
                      <ThumbsUp className="h-3.5 w-3.5" />
                      验收通过
                    </button>
                    <button
                      type="button"
                      onClick={() => handleDecision("rejected")}
                      className="inline-flex items-center gap-1 rounded-lg bg-rose-600 px-3.5 py-2 text-xs font-bold text-white hover:bg-rose-700"
                    >
                      <ThumbsDown className="h-3.5 w-3.5" />
                      退回补强
                    </button>
                    {reportDetail.supervisor_decision === "approved" && (
                      <button
                        type="button"
                        onClick={handleConsolidateSop}
                        disabled={consolidatingSop}
                        className="inline-flex items-center gap-1 rounded-lg border border-neutral-300 bg-white px-3.5 py-2 text-xs font-semibold text-neutral-800 hover:bg-neutral-100 disabled:opacity-60"
                      >
                        {consolidatingSop ? "沉淀中..." : "沉淀为团队 SOP"}
                      </button>
                    )}
                  </div>
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* ==================== TAB 3: THREE-LAYER MEMORY & NORM MANAGEMENT ==================== */}
      {subTab === "norms" && (
        <div className="mx-auto max-w-5xl space-y-4">
          {/* Sub-switch inside Norm & Memory Management */}
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-neutral-200 bg-white px-4 py-2.5">
            <div className="flex flex-wrap gap-1.5">
              {[
                ["norms", `情景记忆 · 规范演进 (${memoryOverview.episodic_norms?.length || norms.length})`],
                ["relations", `语义记忆 · 异构关联 (${memoryOverview.semantic_relations?.length || 0})`],
                ["sops", `程序记忆 · 排障 SOP (${memoryOverview.procedural_sops?.length || 0})`],
                ["query", "三层检索与越权验证台"],
              ].map(([k, label]) => (
                <button
                  key={k}
                  type="button"
                  onClick={() => setNormSubView(k)}
                  className={`rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
                    normSubView === k
                      ? "bg-neutral-900 text-white"
                      : "bg-neutral-100 text-neutral-700 hover:bg-neutral-200"
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>
            <span className="text-[11px] text-neutral-500">
              冲突归并保留历史版本 · 按身份过滤高密记忆
            </span>
          </div>

          {normSubView === "norms" && (
            <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
              <div className="space-y-3 rounded-xl border border-neutral-200 bg-white p-5">
                <h3 className="flex items-center gap-1.5 text-sm font-semibold text-neutral-900">
                  <ShieldCheck className="h-4 w-4 text-emerald-600" strokeWidth={1.6} />
                  写入企业规范（自动脱敏 + 冲突检测归并）
                </h3>
                <p className="text-xs text-neutral-500">
                  写入前自动清洗密钥/手机号/内网地址，并检测是否与现行规范同编号修订或规则冲突，保留历史版本作溯源而不直接覆盖。
                </p>

                <div className="grid grid-cols-2 gap-2 text-xs">
                  <input
                    type="text"
                    value={normCode}
                    onChange={(e) => setNormCode(e.target.value)}
                    placeholder="规范编号如 CUSTOM-01"
                    className="rounded-lg border border-neutral-300 px-2.5 py-2 font-mono"
                  />
                  <input
                    type="text"
                    value={normTitle}
                    onChange={(e) => setNormTitle(e.target.value)}
                    placeholder="规范标题"
                    className="rounded-lg border border-neutral-300 px-2.5 py-2"
                  />
                </div>

                <textarea
                  rows={4}
                  value={normContent}
                  onChange={(e) => setNormContent(e.target.value)}
                  className="w-full rounded-lg border border-neutral-300 p-2.5 text-xs"
                />

                <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                  <label className="inline-flex items-center gap-2 font-medium text-neutral-700">
                    <input
                      type="checkbox"
                      checked={normRedline}
                      onChange={(e) => setNormRedline(e.target.checked)}
                    />
                    设为交付红线
                  </label>
                  <select
                    value={normAccessRole}
                    onChange={(e) => setNormAccessRole(e.target.value)}
                    className="rounded-lg border border-neutral-300 px-2.5 py-1.5 text-xs text-neutral-800"
                  >
                    <option value="all">全员可见（all）</option>
                    <option value="enterprise_only">仅主管可见（enterprise_only）</option>
                  </select>
                </div>

                <div className="flex gap-2">
                  <button
                    type="button"
                    onClick={handlePreviewSanitize}
                    className="flex-1 rounded-lg border border-neutral-300 px-3 py-2 text-xs font-semibold text-neutral-700 hover:bg-neutral-50"
                  >
                    预检脱敏与冲突
                  </button>
                  <button
                    type="button"
                    onClick={handleSaveCustomNorm}
                    className="flex-1 rounded-lg bg-neutral-900 px-3 py-2 text-xs font-semibold text-white hover:bg-neutral-800"
                  >
                    脱敏并归并入库
                  </button>
                </div>

                {sanitizePreview && (
                  <div className="space-y-1.5 rounded-lg border border-neutral-200 bg-neutral-50 p-3 text-xs">
                    <div className="font-semibold text-neutral-900">
                      冲突检测判定：{sanitizePreview.action === "add" ? "新增 v1.0" : sanitizePreview.action === "revise" ? `同编号修订 -> ${sanitizePreview.next_version}` : `规则冲突废止旧版 -> ${sanitizePreview.next_version}`}
                    </div>
                    <p className="text-neutral-600">{renderInlineCode(sanitizePreview.reason)}</p>
                    <div className="font-medium text-emerald-800">
                      脱敏拦截 {sanitizePreview.replacements_count} 处敏感信息：
                    </div>
                    <p className="font-mono text-[11px] text-neutral-700">
                      {sanitizePreview.sanitized_text}
                    </p>
                  </div>
                )}
              </div>

              <div className="rounded-xl border border-neutral-200 bg-white p-5">
                <div className="mb-3 flex items-center justify-between">
                  <h3 className="text-sm font-semibold text-neutral-900">
                    情景记忆时间线（含现行与已废止历史版本）
                  </h3>
                  <span className="text-xs text-neutral-400">支持版本溯源</span>
                </div>
                <div className="max-h-[430px] space-y-2 overflow-y-auto pr-1 text-xs">
                  {(memoryOverview.episodic_norms?.length ? memoryOverview.episodic_norms : norms).map((n) => (
                    <div
                      key={n.id}
                      className={`rounded-lg border p-3 ${
                        n.status === "superseded"
                          ? "border-neutral-200 bg-neutral-50 opacity-75"
                          : "border-neutral-200 bg-white"
                      }`}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-1.5">
                        <span className="font-semibold text-neutral-900">
                          <span className="mr-1.5 font-mono">[{n.code}@{n.version || "v1.0"}]</span>
                          {n.title}
                        </span>
                        <div className="flex items-center gap-1">
                          {n.access_role === "enterprise_only" && (
                            <span className="rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-medium text-amber-900">
                              仅主管
                            </span>
                          )}
                          <span
                            className={`rounded px-1.5 py-0.5 text-[10px] font-medium ${
                              n.status === "superseded"
                                ? "bg-neutral-200 text-neutral-600"
                                : n.is_redline
                                ? "bg-red-100 text-red-700"
                                : "bg-emerald-50 text-emerald-700"
                            }`}
                          >
                            {n.status === "superseded" ? "已废止" : n.is_redline ? "现行红线" : "现行"}
                          </span>
                        </div>
                      </div>
                      <div className="mt-1 flex flex-wrap gap-2 font-mono text-[10px] text-neutral-500">
                        <span>生效：{n.effective_date || "2026-01-01"}</span>
                        {n.supersedes_code && <span>替代：{n.supersedes_code}</span>}
                      </div>
                      <p className="mt-1 leading-relaxed text-neutral-600">{renderInlineCode(n.content)}</p>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          )}

          {normSubView === "relations" && (
            <div className="rounded-xl border border-neutral-200 bg-white p-5">
              <div className="mb-3 flex items-center justify-between">
                <h3 className="text-sm font-semibold text-neutral-900">
                  语义记忆：跨模态异构关联图谱（代码模块 ↔ 业务域 ↔ 历史事故 ↔ 规范）
                </h3>
                <span className="text-xs text-neutral-400">补充 AST 之外的非代码依赖与事故依据</span>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full border-collapse text-left text-xs">
                  <thead>
                    <tr className="border-b border-neutral-200 bg-neutral-50 text-neutral-600">
                      <th className="px-3 py-2 font-medium">源实体</th>
                      <th className="px-3 py-2 font-medium">关系</th>
                      <th className="px-3 py-2 font-medium">目标实体</th>
                      <th className="px-3 py-2 font-medium">依据出处</th>
                      <th className="px-3 py-2 font-medium">可见权限</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(memoryOverview.semantic_relations || []).map((rel) => (
                      <tr key={rel.id} className="border-b border-neutral-100">
                        <td className="px-3 py-2 font-mono text-neutral-900">{rel.source_entity}</td>
                        <td className="px-3 py-2 text-neutral-600">{rel.relation}</td>
                        <td className="px-3 py-2 font-mono text-neutral-900">{rel.target_entity}</td>
                        <td className="px-3 py-2 font-mono text-neutral-500">{rel.source_ref}</td>
                        <td className="px-3 py-2">
                          <span className="rounded bg-neutral-100 px-1.5 py-0.5 text-[11px] text-neutral-700">
                            {rel.access_role === "enterprise_only" ? "仅主管" : "全员"}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {normSubView === "sops" && (
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
              {(memoryOverview.procedural_sops || []).map((sop) => (
                <div key={sop.id} className="rounded-xl border border-neutral-200 bg-white p-5">
                  <div className="flex items-center justify-between gap-2">
                    <h4 className="text-sm font-semibold text-neutral-900">{sop.title}</h4>
                    <span className="rounded bg-neutral-100 px-2 py-0.5 text-[11px] text-neutral-700">
                      {sop.domain}
                    </span>
                  </div>
                  <div className="mt-3 space-y-2 text-xs text-neutral-700">
                    {(sop.steps || []).map((st, idx) => (
                      <div key={idx} className="rounded-lg border border-neutral-200 bg-neutral-50 p-2.5">
                        {renderInlineCode(st)}
                      </div>
                    ))}
                  </div>
                  <div className="mt-2.5 font-mono text-[11px] text-neutral-500">
                    溯源依据：{(sop.source_refs || []).join(" · ")}
                  </div>
                </div>
              ))}
            </div>
          )}

          {normSubView === "query" && (
            <div className="rounded-xl border border-neutral-200 bg-white p-5 space-y-4">
              <div>
                <h3 className="text-sm font-semibold text-neutral-900">
                  三层记忆路由检索、强制引用与 RBAC 越权拦截验证台
                </h3>
                <p className="mt-1 text-xs text-neutral-500">
                  切换不同角色发起提问，实测新旧冲突消解、多跳图谱推理、有序 SOP 召回与高密规范越权拦截。
                </p>
              </div>

              <div className="flex flex-wrap gap-2">
                {[
                  ["新旧冲突：手机号日志旧版允许吗？", "手机号日志还能打明文吗？去年旧版不是允许吗？", "intern"],
                  ["跨模态多跳：改 claim_coupon 触发什么？", "改 app/service.py::claim_coupon 会关联什么事故和规范？", "intern"],
                  ["程序记忆：高并发超卖排查步骤", "高并发优惠券超卖怎么排查步骤 SOP", "intern"],
                  ["越权拦截（实习生查高密主库）", "核心生产双活主库 db-prod-master 切换阈值是多少？", "intern"],
                  ["授权查看（主管查高密主库）", "核心生产双活主库 db-prod-master 切换阈值是多少？", "enterprise"],
                ].map(([btnLabel, qText, qRole]) => (
                  <button
                    key={btnLabel}
                    type="button"
                    onClick={() => handleQueryMemory(qText, qRole)}
                    className="rounded-lg border border-neutral-200 bg-neutral-50 px-2.5 py-1.5 text-xs font-medium text-neutral-700 hover:bg-neutral-100"
                  >
                    {btnLabel}
                  </button>
                ))}
              </div>

              <div className="flex flex-wrap gap-2">
                <select
                  value={memQueryRole}
                  onChange={(e) => setMemQueryRole(e.target.value)}
                  className="rounded-lg border border-neutral-300 px-3 py-2 text-xs font-medium text-neutral-800"
                >
                  <option value="intern">以实习生身份检索</option>
                  <option value="enterprise">以企业主管身份检索</option>
                </select>
                <input
                  type="text"
                  value={memQueryText}
                  onChange={(e) => setMemQueryText(e.target.value)}
                  placeholder="输入检索问题..."
                  className="flex-1 rounded-lg border border-neutral-300 px-3 py-2 text-xs"
                />
                <button
                  type="button"
                  onClick={() => handleQueryMemory()}
                  disabled={loadingMemQuery}
                  className="rounded-lg bg-neutral-900 px-4 py-2 text-xs font-semibold text-white hover:bg-neutral-800 disabled:opacity-60"
                >
                  {loadingMemQuery ? "检索中..." : "执行记忆检索"}
                </button>
              </div>

              {memQueryResult && (
                <div className="space-y-3 rounded-lg border border-neutral-200 bg-neutral-50 p-4 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2 border-b border-neutral-200 pb-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="rounded bg-neutral-900 px-2 py-0.5 font-mono text-[11px] text-white">
                        路由：{memQueryResult.route}
                      </span>
                      <span className="rounded bg-white px-2 py-0.5 font-mono text-[11px] text-neutral-700">
                        身份：{memQueryResult.role}
                      </span>
                      {memQueryResult.blocked_restricted_count > 0 && (
                        <span className="rounded bg-red-100 px-2 py-0.5 font-medium text-red-800">
                          已拦截 {memQueryResult.blocked_restricted_count} 条高密越权条目
                        </span>
                      )}
                    </div>
                    <span className="font-mono text-[11px] tabular-nums text-neutral-500">
                      耗时 {memQueryResult.latency_ms} ms
                    </span>
                  </div>

                  <div className="whitespace-pre-wrap leading-relaxed text-neutral-800">
                    {renderInlineCode(memQueryResult.answer_summary)}
                  </div>

                  {(memQueryResult.citations || []).length > 0 && (
                    <div className="flex flex-wrap items-center gap-1.5 pt-1">
                      <span className="text-[11px] font-medium text-neutral-500">强制引用出处：</span>
                      {memQueryResult.citations.map((c, idx) => (
                        <span
                          key={idx}
                          className="rounded border border-neutral-200 bg-white px-2 py-0.5 font-mono text-[11px] text-neutral-800"
                        >
                          {c}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>
          )}
        </div>
      )}

      <CertificateModal
        open={certOpen}
        onClose={() => setCertOpen(false)}
        data={reportDetail}
      />
    </div>
  );
}
