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
import WorkstationFlow from "./WorkstationFlow";

function cleanBadgeText(str) {
  return String(str || "")
    .replace(/^[^\u4e00-\u9fa5A-Za-z0-9]+/, "")
    .trim();
}

function renderUnifiedDiff(diffText) {
  const raw = String(diffText || "").trim();
  if (!raw || raw.includes("尚未相对初始版本产生变更")) {
    return (
      <div className="rounded-xl border border-neutral-200 bg-neutral-50 p-6 text-center text-xs text-neutral-500">
        当前提交代码与初始版本相比尚未产生实质差异（Unified Diff 为空）。
      </div>
    );
  }
  const lines = raw.split("\n");
  let added = 0;
  let removed = 0;
  lines.forEach((ln) => {
    if (ln.startsWith("+") && !ln.startsWith("+++")) added += 1;
    if (ln.startsWith("-") && !ln.startsWith("---")) removed += 1;
  });

  return (
    <div className="overflow-hidden rounded-xl border border-neutral-800 bg-neutral-950">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-neutral-800 bg-neutral-900 px-4 py-2 text-xs">
        <span className="font-mono font-medium text-neutral-200">
          candidate.py（Unified Diff 完整对比）
        </span>
        <div className="flex items-center gap-3 font-mono text-xs tabular-nums">
          <span className="text-emerald-400">+{added} 新增</span>
          <span className="text-red-400">-{removed} 删除</span>
        </div>
      </div>
      <div className="max-h-[620px] overflow-auto p-4 font-mono text-xs leading-6">
        {lines.map((ln, idx) => {
          let cls = "text-neutral-200";
          if (ln.startsWith("+++") || ln.startsWith("---") || ln.startsWith("@@")) {
            cls = "text-neutral-400";
          } else if (ln.startsWith("+")) {
            cls = "bg-emerald-950/60 text-emerald-300 px-2 -mx-2 rounded-sm";
          } else if (ln.startsWith("-")) {
            cls = "bg-red-950/60 text-red-300 px-2 -mx-2 rounded-sm";
          }
          return (
            <div key={idx} className={`whitespace-pre ${cls}`}>
              {ln || " "}
            </div>
          );
        })}
      </div>
    </div>
  );
}

export default function EnterprisePortal({
  labs,
  isActive,
  onTaskCreatedAndLaunch,
  onLabCreated,
  onShowToast,
}) {
  const [subTab, setSubTab] = useState("publish"); // publish | review | norms
  const [publishMode, setPublishMode] = useState("template"); // template | custom_lab
  const [showAcceptanceSettings, setShowAcceptanceSettings] = useState(false);
  const [showAddNorm, setShowAddNorm] = useState(false);
  const [baselines, setBaselines] = useState([]);
  const [norms, setNorms] = useState([]);

  // Custom project lab authoring state
  const [customContractNotes, setCustomContractNotes] = useState("");
  const [customLabTitle, setCustomLabTitle] = useState("");
  const [customLabState, setCustomLabState] = useState("unstarted");
  const [customLabBrief, setCustomLabBrief] = useState("");
  const [customLabLogs, setCustomLabLogs] = useState("");
  const [customLabStarter, setCustomLabStarter] = useState(
    'def calc_tiered_order(amount: float, coupon_off: float) -> float:\n    """计算优惠后实付金额，禁止出现负数资损与非法入参。"""\n    # TODO: 补充非法入参拦截与最低 0.0 元兜底逻辑\n    return amount - coupon_off\n'
  );
  const [customProjectFiles, setCustomProjectFiles] = useState([
    { path: "candidate.py", editable: true, content: 'def calc_tiered_order(amount: float, coupon_off: float) -> float:\n    """计算优惠后实付金额，禁止出现负数资损与非法入参。"""\n    # TODO: 补充非法入参拦截与最低 0.0 元兜底逻辑\n    return amount - coupon_off\n' },
    { path: "app/__init__.py", editable: false, content: "" },
  ]);
  const [activeCustomFile, setActiveCustomFile] = useState("candidate.py");
  const [customLabTests, setCustomLabTests] = useState(
    'from candidate import calc_tiered_order\n\nassert calc_tiered_order(100.0, 20.0) == 80.0, "正常满减计算错误"\nassert calc_tiered_order(10.0, 50.0) == 0.0, "存在负实付资损漏洞！优惠后不能低于 0"\ntry:\n    calc_tiered_order(-5.0, 0.0)\n    raise AssertionError("负数订单金额应抛出 ValueError")\nexcept ValueError:\n    pass\n'
  );
  const [savingLab, setSavingLab] = useState(false);

  // Task Config state
  const [selectedBaselineId, setSelectedBaselineId] = useState("anti_loss");
  const [selectedLabId, setSelectedLabId] = useState("lab_concurrency_hotfix");
  const [mode, setMode] = useState("training");
  const [visibility, setVisibility] = useState("invite");
  const [customTitle, setCustomTitle] = useState("");
  const [customBrief, setCustomBrief] = useState("");
  const [weights, setWeights] = useState({});
  const [redlines, setRedlines] = useState(["CWE-362", "CWE-89", "CWE-798"]);
  const [budgetCny, setBudgetCny] = useState(1.0);
  const [passScore, setPassScore] = useState(75);
  const [competencyTags, setCompetencyTags] = useState([]);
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
  const [normSupersedes, setNormSupersedes] = useState("");
  const [sanitizePreview, setSanitizePreview] = useState(null);
  const [memoryOverview, setMemoryOverview] = useState({
    pipeline_funnel: {},
    decision_evolutions: [],
    recent_episodes: [],
    episodic_norms: [],
    semantic_relations: [],
    procedural_sops: [],
  });
  const [consolidatingSop, setConsolidatingSop] = useState(false);
  const [knowledgeQuery, setKnowledgeQuery] = useState("");
  const [knowledgeResult, setKnowledgeResult] = useState(null);
  const [searchingKnowledge, setSearchingKnowledge] = useState(false);
  const searchKnowledge = async (e) => {
    e.preventDefault();
    if (!knowledgeQuery.trim()) return;
    setSearchingKnowledge(true);
    setKnowledgeResult(null);
    try {
      setKnowledgeResult(await api.queryMemory({ query: knowledgeQuery.trim() }));
    } catch (err) {
      onShowToast?.(err.message, "error");
    } finally {
      setSearchingKnowledge(false);
    }
  };

  // Review workbench state
  const [reports, setReports] = useState([]);
  const [selectedSessionId, setSelectedSessionId] = useState(null);
  const [reportDetail, setReportDetail] = useState(null);
  const [reviewSection, setReviewSection] = useState("overview"); // overview | diff | qa | agents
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
        visibility,
        pass_score: Number(passScore),
        competency_tags: competencyTags.length ? competencyTags : undefined,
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
        supersedes_codes: normSupersedes.split(/[,，\s]+/).filter(Boolean),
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
        supersedes_codes: normSupersedes.split(/[,，\s]+/).filter(Boolean),
        content: normContent,
      });
      const supMsg = res.supersedes_code ? `，已归档旧版 ${res.supersedes_code}` : "";
      onShowToast?.(
        `[${res.code}@${res.version}] 已脱敏 ${res.replacements_count} 处并入库${supMsg}`,
        "success"
      );
      if (res.access_role === "all" && normRedline) {
        setRedlines((prev) => (prev.includes(res.code) ? prev : [...prev, res.code]));
      }
      setSanitizePreview(null);
      setShowAddNorm(false);
      loadMetadata();
    } catch (err) {
      onShowToast?.(err.message, "error");
    }
  };

  const fillCustomLabSample = () => {
    setCustomLabTitle("企业级订单阶梯满减防负实付计价接口");
    setCustomLabState("unstarted");
    setCustomLabBrief(
      "请完善 calc_tiered_order(amount, coupon_off) 计价接口：1) 禁止负金额或负优惠券抵扣（须抛出 ValueError）；2) 实付金额最低封底 0.00 元，严禁出现负金额资损并保留两位小数。"
    );
    setCustomLabLogs(
      "[WARN] order-pricing: 线上监测到满 20 减 50 测试单出现 real_pay = -30.0 资损告警！"
    );
    setCustomLabStarter(
      'def calc_tiered_order(amount: float, coupon_off: float) -> float:\n    """计算优惠后实付金额，禁止出现负数资损与非法入参。"""\n    # TODO: 补充非法入参拦截与最低 0.0 元兜底逻辑\n    return round(amount - coupon_off, 2)\n'
    );
    setCustomProjectFiles([
      { path: "app/validators.py", editable: false, content: "def validate_amount(amount, coupon_off):\n    if amount < 0 or coupon_off < 0:\n        raise ValueError('金额不能为负数')\n" },
      { path: "candidate.py", editable: false, content: 'def calc_tiered_order(amount: float, coupon_off: float) -> float:\n    """旧版示例，当前目标实现位于 app/pricing.py。"""\n    return amount - coupon_off\n' },
      { path: "app/__init__.py", editable: false, content: "" },
      { path: "app/pricing.py", editable: true, content: "from app.validators import validate_amount\n\ndef calc_tiered_order(amount: float, coupon_off: float) -> float:\n    validate_amount(amount, coupon_off)\n    return round(max(0.0, amount - coupon_off), 2)\n" },
    ]);
    setActiveCustomFile("app/pricing.py");
    setCustomLabTests(
      'from app.pricing import calc_tiered_order\n\nassert calc_tiered_order(100.0, 20.0) == 80.0, "正常满减计算错误"\nassert calc_tiered_order(10.0, 50.0) == 0.0, "出现负实付资损！实付不能小于 0"\ntry:\n    calc_tiered_order(-5.0, 0.0)\n    raise AssertionError("负数订单金额未抛出 ValueError")\nexcept ValueError:\n    pass\n'
    );
  };

  const handleSaveCustomLab = async () => {
    if (!customLabTitle.trim() || !customLabBrief.trim()) {
      onShowToast?.("请填写自定义课题名称与不少于 10 字的业务需求说明。", "error");
      return;
    }
    setSavingLab(true);
    try {
      const created = await api.createCustomLab({
        title: customLabTitle.trim(),
        project_state: customLabState,
        brief: customLabBrief.trim(),
        incident_logs: customLabLogs.trim(),
        starter_code: (customProjectFiles.find((f) => f.editable)?.content || customLabStarter),
        project_files: customProjectFiles,
        contract_notes: customContractNotes,
        test_harness_code: customLabTests,
      });
      await onLabCreated?.();
      if (created?.lab?.id) {
        setSelectedLabId(created.lab.id);
      }
      setPublishMode("template");
      onShowToast?.(
        `自定义课题「${created.lab.title}」已入库，可直接配置权重与红线并发布口令！`,
        "success"
      );
    } catch (err) {
      onShowToast?.(err.message, "error");
    } finally {
      setSavingLab(false);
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
      await loadMetadata();
    } catch (err) {
      onShowToast?.(err.message, "error");
    }
  };

  const weightSum = Object.values(weights).reduce((a, b) => a + Number(b || 0), 0);
  const selectedCustomFile = customProjectFiles.find((f) => f.path === activeCustomFile) || customProjectFiles[0];
  const updateCustomFile = (patch) => {
    setCustomProjectFiles((prev) => prev.map((f) => f.path === activeCustomFile ? { ...f, ...patch } : f));
    if (activeCustomFile === customProjectFiles.find((f) => f.editable)?.path && patch.content !== undefined) setCustomLabStarter(patch.content);
  };
  const addCustomFile = () => {
    let n = 1;
    let path = `app/new_module_${n}.py`;
    while (customProjectFiles.some((f) => f.path === path)) path = `app/new_module_${++n}.py`;
    setCustomProjectFiles((prev) => [...prev, { path, editable: false, content: "" }]);
    setActiveCustomFile(path);
  };
  const importCustomFiles = async (files) => {
    const imported = await Promise.all(Array.from(files).filter((f) => f.name.endsWith(".py")).map(async (file) => ({
      path: (file.webkitRelativePath || file.name).replace(/^[^/]+\//, "").replace(/\\/g, "/"),
      editable: false,
      content: await file.text(),
    })));
    if (!imported.length) return;
    setCustomProjectFiles((prev) => {
      const merged = new Map(prev.map((f) => [f.path, f]));
      imported.forEach((f) => merged.set(f.path, { ...f, editable: merged.get(f.path)?.editable || false }));
      return Array.from(merged.values());
    });
    setActiveCustomFile(imported[0].path);
  };
  const generateCustomTests = () => {
    const files = customProjectFiles;
    const rows = ["\"\"\"自动生成的验收测试草稿：先验证模块可导入、公开函数/类存在，再按需求补充业务输入与预期结果。\"\"\"", "import importlib", ""];
    files.forEach((f, index) => {
      const moduleName = f.path.replace(/\.py$/, "").replace(/\\/g, "/").replace(/\//g, ".").replace(/(^|\.)__init__$/, "").replace(/^\.+|\.+$/g, "");
      if (!moduleName) return;
      const names = [...f.content.matchAll(/^\s*(?:async\s+)?def\s+([A-Za-z_]\w*)|^\s*class\s+([A-Za-z_]\w*)/gm)].map((m) => m[1] || m[2]).filter((n) => !n.startsWith("_"));
      rows.push(`module_${index} = importlib.import_module(${JSON.stringify(moduleName)})`);
      names.forEach((name) => rows.push(`assert hasattr(module_${index}, ${JSON.stringify(name)}), ${JSON.stringify(`${moduleName}.${name} 应存在`)}`));
      rows.push("");
    });
    setCustomLabTests(rows.join("\n").trim() + "\n");
    onShowToast?.("已生成测试草稿；请补充业务输入和预期结果后保存。", "info");
  };

  return (
    <div className="w-full space-y-6">
      {/* Clean Single-Row Sub-Navigation */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-neutral-200 pb-3">
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() => setSubTab("publish")}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-2 text-xs font-semibold transition-colors ${
              subTab === "publish"
                ? "bg-neutral-900 text-white"
                : "border border-neutral-200 bg-white text-neutral-700 hover:bg-neutral-50"
            }`}
          >
            <Sliders className="h-3.5 w-3.5" strokeWidth={1.6} />
            发布任务
          </button>
          <button
            type="button"
            onClick={() => {
              setSubTab("review");
              loadReports();
            }}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-2 text-xs font-semibold transition-colors ${
              subTab === "review"
                ? "bg-neutral-900 text-white"
                : "border border-neutral-200 bg-white text-neutral-700 hover:bg-neutral-50"
            }`}
          >
            <ClipboardCheck className="h-3.5 w-3.5" strokeWidth={1.6} />
            验收审核（{reports.length}）
          </button>
          <button
            type="button"
            onClick={() => setSubTab("norms")}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-2 text-xs font-semibold transition-colors ${
              subTab === "norms"
                ? "bg-neutral-900 text-white"
                : "border border-neutral-200 bg-white text-neutral-700 hover:bg-neutral-50"
            }`}
          >
            <BookOpen className="h-3.5 w-3.5" strokeWidth={1.6} />
            团队知识库（{memoryOverview.decision_evolutions?.length || 0}）
          </button>
        </div>

        <span className="text-xs text-neutral-500">
          发布任务后生成考核口令，实习生凭口令作答并提交主管终审
        </span>
      </div>

      {/* ==================== TAB 1: PUBLISH TASK + CUSTOM LAB AUTHORING ==================== */}
      {subTab === "publish" && (
        <div className="mx-auto max-w-6xl space-y-4">
          <div className="rounded-xl border border-neutral-200 bg-white p-6">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-neutral-200 pb-4">
              <div>
                <h2 className="text-base font-semibold text-neutral-900">
                  创建一项实训任务
                </h2>
                <p className="mt-1 text-xs text-neutral-600">
                  选好课题、确认验收要求，发布口令后即可邀请学生开始。
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-1.5 rounded-lg border border-neutral-200 bg-neutral-100 p-1">
                <button
                  type="button"
                  onClick={() => setPublishMode("template")}
                  className={`rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
                    publishMode === "template"
                      ? "bg-white text-neutral-900 shadow-sm"
                      : "text-neutral-600 hover:text-neutral-900"
                  }`}
                >
                  选用课题发题（{labs.length}）
                </button>
                <button
                  type="button"
                  onClick={() => setPublishMode("custom_lab")}
                  className={`rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
                    publishMode === "custom_lab"
                      ? "bg-white text-neutral-900 shadow-sm"
                      : "text-neutral-600 hover:text-neutral-900"
                  }`}
                >
                  + 新建自定义项目课题
                </button>
              </div>
            </div>

            {publishMode === "custom_lab" ? (
              <div className="mt-5 space-y-5">
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-neutral-200 bg-neutral-50 px-4 py-2.5 text-xs">
                  <span className="text-neutral-700">
                    填写业务需求，组织项目文件并设置自动判卷用例；学生提交后系统会自动运行检查。
                  </span>
                  <button
                    type="button"
                    onClick={fillCustomLabSample}
                    className="shrink-0 rounded-md border border-neutral-300 bg-white px-2.5 py-1 text-xs font-medium text-neutral-800 hover:bg-neutral-100"
                  >
                    填入示例自定义课题
                  </button>
                </div>

                <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
                  <div className="space-y-4 lg:col-span-5">
                    <div>
                      <label className="text-xs font-semibold text-neutral-800">
                        自定义课题名称
                      </label>
                      <input
                        type="text"
                        value={customLabTitle}
                        onChange={(e) => setCustomLabTitle(e.target.value)}
                        placeholder="如：企业级订单阶梯满减防负实付计价接口"
                        className="mt-1 w-full rounded-lg border border-neutral-300 px-3 py-2 text-xs text-neutral-900"
                      />
                    </div>
                    <div>
                      <label className="text-xs font-semibold text-neutral-800">
                        研发阶段流水线形态（自适应 4/5 阶段）
                      </label>
                      <select
                        value={customLabState}
                        onChange={(e) => setCustomLabState(e.target.value)}
                        className="mt-1 w-full rounded-lg border border-neutral-300 px-3 py-2 text-xs font-medium text-neutral-900"
                      >
                        <option value="unstarted">重构构建（从 0 到 1 需求澄清→架构→实现→压测→追问）</option>
                        <option value="half_completed">增量开发（遗留解读→合规改造→安全压测→追问）</option>
                        <option value="completed">故障排查（日志定位→最小修复→回归压测→追问）</option>
                      </select>
                    </div>
                    <div>
                      <label className="text-xs font-semibold text-neutral-800">
                        工单业务需求说明（自动脱敏敏感信息）
                      </label>
                      <textarea
                        rows={4}
                        value={customLabBrief}
                        onChange={(e) => setCustomLabBrief(e.target.value)}
                        placeholder="描述实习生要完成的函数签名、业务规则、异常处理及边界要求..."
                        className="mt-1 w-full rounded-lg border border-neutral-300 p-2.5 text-xs leading-relaxed text-neutral-900"
                      />
                    </div>
                    <div>
                      <label className="text-xs font-semibold text-neutral-800">
                        线上告警日志或上下文（可选）
                      </label>
                      <textarea
                        rows={3}
                        value={customLabLogs}
                        onChange={(e) => setCustomLabLogs(e.target.value)}
                        placeholder="[WARN] 可贴入脱敏后的故障日志，供实习生第一步排障..."
                        className="mt-1 w-full rounded-lg border border-neutral-300 p-2.5 font-mono text-xs leading-relaxed text-neutral-900"
                      />
                    </div>
                  </div>

                  <div className="space-y-4 lg:col-span-7">
                    <label className="block text-xs font-semibold text-neutral-800">接口与验收约定（学生可见）
                      <textarea rows={3} value={customContractNotes} onChange={(e) => setCustomContractNotes(e.target.value)} placeholder="说明输入、返回值、成功/失败行为及边界；请勿填写参考实现。未声明的约定由教师补充，助手不会自行编造。" className="mt-2 w-full rounded-lg border border-neutral-300 p-3 text-xs font-normal" />
                    </label>
                    <div>
                      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                        <div>
                          <label className="text-xs font-semibold text-neutral-800">项目文件</label>
                          <p className="mt-0.5 text-[11px] text-neutral-500">所有项目源码均向学生开放修改；验收脚本单独保管。接口入口仅用于兼容单文件提交。</p>
                        </div>
                        <div className="flex gap-2">
                          <label className="cursor-pointer rounded-md border border-neutral-300 bg-white px-2.5 py-1.5 text-xs font-medium hover:bg-neutral-50">
                            导入 .py 文件
                            <input type="file" accept=".py,text/x-python" multiple className="hidden" onChange={(e) => { importCustomFiles(e.target.files); e.target.value = ""; }} />
                          </label>
                          <label className="cursor-pointer rounded-md border border-neutral-300 bg-white px-2.5 py-1.5 text-xs font-medium hover:bg-neutral-50">
                            导入项目文件夹
                            <input type="file" accept=".py,text/x-python" multiple webkitdirectory="" directory="" className="hidden" onChange={(e) => { importCustomFiles(e.target.files); e.target.value = ""; }} />
                          </label>
                          <button type="button" onClick={addCustomFile} className="rounded-md border border-neutral-300 bg-white px-2.5 py-1.5 text-xs font-medium hover:bg-neutral-50">+ 新增模块</button>
                        </div>
                      </div>
                      <div className="overflow-hidden rounded-lg border border-neutral-300">
                        <div className="flex flex-wrap content-start gap-1.5 border-b border-neutral-200 bg-neutral-50 p-2">
                          {customProjectFiles.map((f) => (
                            <div key={f.path} className={`flex items-center gap-1 rounded-md border px-2 py-1 ${activeCustomFile === f.path ? "border-neutral-800 bg-white" : "border-neutral-200 bg-white"}`}>
                              <button type="button" onClick={() => setActiveCustomFile(f.path)} className="max-w-36 truncate font-mono text-[11px]">{f.path}</button>
                              <button type="button" onClick={() => setCustomProjectFiles((prev) => prev.map((item) => item.path === f.path ? { ...item, editable: true } : { ...item, editable: false }))} className={`rounded px-1 py-0.5 text-[10px] ${f.editable ? "bg-emerald-100 text-emerald-800" : "bg-neutral-200 text-neutral-600"}`}>{f.editable ? "接口入口" : "项目源码"}</button>
                              {customProjectFiles.length > 1 && <button type="button" aria-label={`删除 ${f.path}`} onClick={() => { setCustomProjectFiles((prev) => prev.filter((item) => item.path !== f.path)); if (activeCustomFile === f.path) setActiveCustomFile(customProjectFiles.find((item) => item.path !== f.path)?.path || ""); }} className="px-1 text-neutral-400 hover:text-red-600">×</button>}
                            </div>
                          ))}
                        </div>
                        {selectedCustomFile && <div className="bg-neutral-950">
                          <div className="border-b border-neutral-800 px-3 py-2 font-mono text-[11px] text-neutral-400"><input key={selectedCustomFile.path} defaultValue={selectedCustomFile.path} aria-label="项目文件路径" className="w-full rounded bg-neutral-800 px-2 py-1 text-neutral-100" onBlur={(e) => {
                            const path = e.target.value.trim().replace(/\\/g, "/");
                            if (!/^[A-Za-z_]\w*(?:\/[A-Za-z_]\w*)*\.py$/.test(path) || customProjectFiles.some((f) => f.path === path && f.path !== selectedCustomFile.path)) { e.target.value = selectedCustomFile.path; onShowToast?.("请输入不重复的 Python 模块路径，如 app/service.py", "error"); return; }
                            setCustomProjectFiles((prev) => prev.map((f) => f.path === selectedCustomFile.path ? { ...f, path } : f)); setActiveCustomFile(path);
                          }} /></div>
                          <textarea rows={10} value={selectedCustomFile.content} onChange={(e) => updateCustomFile({ content: e.target.value })}  className={`w-full p-3 font-mono text-xs leading-relaxed text-neutral-100 bg-neutral-950`} />
                        </div>}
                      </div>
                    </div>
                    <div>
                      <div className="mb-1 flex items-center justify-between text-xs">
                        <label className="font-semibold text-neutral-800">
                          自动判卷测试用例（<span className="font-mono">custom_tests.py</span>）
                        </label>
                        <button type="button" onClick={generateCustomTests} className="rounded-md border border-neutral-300 bg-white px-2 py-1 text-xs font-medium hover:bg-neutral-50">根据项目代码生成测试草稿</button>
                      </div>
                      <textarea
                        rows={8}
                        value={customLabTests}
                        onChange={(e) => setCustomLabTests(e.target.value)}
                        className="w-full rounded-lg border border-neutral-300 bg-neutral-950 p-3 font-mono text-xs leading-relaxed text-emerald-300"
                      />
                      <p className="mt-1 text-[11px] text-neutral-500">草稿会检查模块可导入和公开接口存在；请结合业务需求补充输入值与预期结果。</p>
                    </div>
                  </div>
                </div>

                <div className="flex items-center justify-end gap-3 border-t border-neutral-200 pt-4">
                  <button
                    type="button"
                    onClick={() => setPublishMode("template")}
                    className="rounded-lg border border-neutral-300 bg-white px-4 py-2 text-xs font-medium text-neutral-700 hover:bg-neutral-50"
                  >
                    返回选用课题
                  </button>
                  <button
                    type="button"
                    onClick={handleSaveCustomLab}
                    disabled={savingLab}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-neutral-900 px-5 py-2.5 text-xs font-semibold text-white transition-colors hover:bg-neutral-800 disabled:opacity-60"
                  >
                    <PlusCircle className="h-4 w-4" strokeWidth={1.6} />
                    {savingLab ? "检验入库中..." : "保存自定义课题并前往生成口令"}
                  </button>
                </div>
              </div>
            ) : (
              <>
                <div className="mt-4 flex flex-wrap items-center justify-end gap-1.5">
                  <span className="text-xs text-neutral-600">验收模板：</span>
                  {baselines.map((b) => (
                    <button
                      key={b.id}
                      type="button"
                      onClick={() => applyBaseline(b)}
                      className={`rounded-lg border px-2.5 py-1 text-xs font-medium transition-colors ${
                        selectedBaselineId === b.id
                          ? "border-neutral-900 bg-neutral-900 text-white"
                          : "border-neutral-200 bg-neutral-50 text-neutral-700 hover:bg-neutral-100"
                      }`}
                    >
                      {b.name}
                    </button>
                  ))}
                </div>

                <div className="mt-4 grid grid-cols-1 gap-6 lg:grid-cols-12">
                  {/* Left Column: Task Definition & Budget */}
                  <div className="space-y-4 lg:col-span-6">
                    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                      <div>
                        <label className="text-xs font-semibold text-neutral-800">选择课题</label>
                        <select
                          value={selectedLabId}
                          onChange={(e) => setSelectedLabId(e.target.value)}
                          className="mt-1 w-full rounded-lg border border-neutral-300 px-3 py-2 text-xs font-medium text-neutral-900"
                        >
                          {labs.map((l) => (
                            <option key={l.id} value={l.id}>
                              [{l.is_custom ? "自定义课题 · " : ""}{l.state_label}] {l.title}
                            </option>
                          ))}
                        </select>
                      </div>

                      <div>
                        <label className="text-xs font-semibold text-neutral-800">任务模式</label>
                        <select
                          value={mode}
                          onChange={(e) => setMode(e.target.value)}
                          className="mt-1 w-full rounded-lg border border-neutral-300 px-3 py-2 text-xs font-medium text-neutral-900"
                        >
                          <option value="training">训练模式（允许分级辅导）</option>
                          <option value="exam">正式考核（闭卷锁提示 + 粘贴监测）</option>
                        </select>
                      <label className="mt-3 block text-xs text-neutral-700">任务参与方式
                        <select value={visibility} onChange={(e) => setVisibility(e.target.value)} className="mt-1 w-full rounded-lg border border-neutral-300 bg-white px-3 py-2 text-xs">
                          <option value="invite">凭口令加入（未加入者不可见）</option>
                          <option value="public">公开练习（所有学生可参加）</option>
                        </select>
                      </label>
                      </div>
                    </div>

                    <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
                      <div>
                        <label className="text-xs font-semibold text-neutral-800">
                          任务名称（可选）
                        </label>
                        <input
                          type="text"
                          value={customTitle}
                          onChange={(e) => setCustomTitle(e.target.value)}
                          placeholder="留空按课题与模式命名"
                          className="mt-1 w-full rounded-lg border border-neutral-300 px-3 py-2 text-xs text-neutral-900"
                        />
                      </div>
                      <div>
                        <label className="text-xs font-semibold text-neutral-800">通过分数</label>
                        <input
                          type="number"
                          min="40"
                          max="99"
                          value={passScore}
                          onChange={(e) => setPassScore(e.target.value)}
                          className="mt-1 w-full rounded-lg border border-neutral-300 px-3 py-2 text-xs text-neutral-900"
                        />
                      </div>
                      <div>
                        <label className="text-xs font-semibold text-neutral-800">
                          单人 AI 费用上限（元）
                        </label>
                        <input
                          type="number"
                          step="0.1"
                          min="0.1"
                          max="20"
                          value={budgetCny}
                          onChange={(e) => setBudgetCny(e.target.value)}
                          className="mt-1 w-full rounded-lg border border-neutral-300 px-3 py-2 text-xs text-neutral-900"
                        />
                      </div>
                    </div>

                    <div>
                      <label className="text-xs font-semibold text-neutral-800">
                        补充业务背景（可选）
                      </label>
                      <textarea
                        rows={4}
                        value={customBrief}
                        onChange={(e) => setCustomBrief(e.target.value)}
                        placeholder="例如：本工单对应双十二大促核心券包接口，严禁超卖与明文打印客户号码..."
                        className="mt-1 w-full rounded-lg border border-neutral-300 p-2.5 text-xs leading-relaxed text-neutral-900"
                      />
                    </div>
                  </div>

                  {/* Acceptance defaults are ready to publish; detailed controls are optional. */}
                  <div className="space-y-4 lg:col-span-6">
                    <div className="rounded-xl border border-blue-100 bg-blue-50/60 p-5">
                      <div className="flex items-center gap-2 font-semibold text-neutral-900"><ShieldCheck className="h-5 w-5 text-blue-600" />确认验收要求</div>
                      <p className="mt-2 text-sm leading-relaxed text-neutral-600">已根据所选课题配置评分规则，可直接发布，也可以按企业要求调整。</p>
                      <div className="mt-4 grid grid-cols-3 gap-2">
                        <div><div className="text-xl font-semibold text-blue-700">{passScore}<span className="ml-1 text-xs font-normal">分</span></div><div className="mt-1 text-xs text-neutral-500">通过分数</div></div>
                        <div><div className="text-xl font-semibold text-neutral-900">{Object.keys(weights).length}<span className="ml-1 text-xs font-normal">阶段</span></div><div className="mt-1 text-xs text-neutral-500">独立评分</div></div>
                        <div><div className="text-xl font-semibold text-neutral-900">{redlines.length}<span className="ml-1 text-xs font-normal">项</span></div><div className="mt-1 text-xs text-neutral-500">安全要求</div></div>
                      </div>
                      <button type="button" aria-expanded={showAcceptanceSettings} onClick={() => setShowAcceptanceSettings((v) => !v)} className="mt-5 rounded-lg border border-blue-200 bg-white px-3 py-2 text-sm font-medium text-blue-700 hover:bg-blue-50">{showAcceptanceSettings ? "收起详细设置" : "调整评分与安全要求"}</button>
                    </div>
                    {Math.abs(weightSum - 100) > 0.5 && <p role="alert" className="rounded-lg bg-red-50 p-3 text-sm text-red-700">评分占比合计为 {weightSum}%，请展开设置并调整为 100%。</p>}
                    <div className={showAcceptanceSettings ? "space-y-4" : "hidden"}>
                    <div className="rounded-lg border border-neutral-200 bg-neutral-50 p-4">
                      <div className="mb-2.5 flex items-center justify-between text-xs">
                        <span className="font-semibold text-neutral-800">
                          各阶段评分占比
                        </span>
                        <span
                          className={`font-mono font-semibold tabular-nums ${
                            Math.abs(weightSum - 100) <= 0.5 ? "text-emerald-700" : "text-red-700"
                          }`}
                        >
                          当前合计：{weightSum}%
                        </span>
                      </div>
                      <div className="space-y-2.5">
                        {Object.entries(weights).map(([stage, val]) => (
                          <div key={stage} className="flex items-center gap-3 text-xs">
                            <span className="w-44 truncate font-medium text-neutral-800">{stage}</span>
                            <input
                              type="range"
                              min="0"
                              max="80"
                              value={val}
                              onChange={(e) => handleWeightChange(stage, e.target.value)}
                              className="flex-1 accent-neutral-900"
                            />
                            <span className="w-10 text-right font-mono font-semibold tabular-nums text-neutral-900">
                              {val}%
                            </span>
                          </div>
                        ))}
                      </div>
                    </div>

                    <div>
                      <div className="mb-2 flex items-center justify-between text-xs">
                        <span className="font-semibold text-neutral-800">
                          必须满足的安全要求
                        </span>
                        <button
                          type="button"
                          onClick={() => setShowAddNorm((v) => !v)}
                          className="rounded border border-neutral-300 bg-white px-2 py-0.5 text-xs font-medium text-neutral-800 hover:bg-neutral-50"
                        >
                          {showAddNorm ? "收起自定义红线面板" : "+ 新增自定义红线"}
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
                                    ? "border-red-300 bg-red-50 font-semibold text-red-900"
                                    : "border-neutral-200 bg-white text-neutral-700"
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
                                  [<span className="font-mono">{n.code}</span>] {n.title}
                                </span>
                              </label>
                            );
                          })}
                      </div>

                      {/* On-Demand Collapsible Enterprise Redline / Norm Drawer */}
                      {showAddNorm && (
                        <div className="mt-3 space-y-3 rounded-xl border border-neutral-300 bg-neutral-50 p-4 text-xs">
                          <div className="flex items-center justify-between">
                            <span className="flex items-center gap-1.5 font-semibold text-neutral-900">
                              <ShieldCheck className="h-4 w-4 text-emerald-600" strokeWidth={1.6} />
                              新增企业自定义红线（自动脱敏 + 冲突检测归并）
                            </span>
                            <span className="text-xs text-neutral-500">入库后自动勾选至本任务</span>
                          </div>
                          <div className="grid grid-cols-2 gap-2">
                            <input
                              type="text"
                              value={normCode}
                              onChange={(e) => setNormCode(e.target.value)}
                              placeholder="编号如 CUSTOM-01"
                              className="rounded-lg border border-neutral-300 bg-white px-2.5 py-1.5 font-mono text-neutral-900"
                            />
                            <input
                              type="text"
                              value={normTitle}
                              onChange={(e) => setNormTitle(e.target.value)}
                              placeholder="规范标题"
                              className="rounded-lg border border-neutral-300 bg-white px-2.5 py-1.5 text-neutral-900"
                            />
                          </div>
                          <textarea
                            rows={2}
                            value={normContent}
                            onChange={(e) => setNormContent(e.target.value)}
                            className="w-full rounded-lg border border-neutral-300 bg-white p-2 text-xs leading-relaxed text-neutral-900"
                          />
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <label className="inline-flex items-center gap-1.5 font-medium text-neutral-800">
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
                              className="rounded-lg border border-neutral-300 bg-white px-2.5 py-1 text-xs text-neutral-900"
                            >
                              <option value="all">通用规范 · 全员可读</option>
                              <option value="enterprise_only">受限工程资料 · 主管可读</option>
                            </select>
                          </div>
                          <label className="block text-xs text-neutral-700">
                            明确替代的现行编号（可选，逗号分隔；同主题可并存）
                            <input value={normSupersedes} onChange={(e) => setNormSupersedes(e.target.value)}
                              placeholder="例如 LEGACY-PHONE-DBG；留空则不替代其他编号"
                              className="mt-1 w-full rounded-lg border border-neutral-300 px-2.5 py-1.5" />
                          </label>
                          <div className="flex gap-2">
                            <button
                              type="button"
                              onClick={handlePreviewSanitize}
                              className="flex-1 rounded-lg border border-neutral-300 bg-white px-3 py-1.5 font-semibold text-neutral-800 hover:bg-neutral-100"
                            >
                              预检脱敏与冲突
                            </button>
                            <button
                              type="button"
                              onClick={handleSaveCustomNorm}
                              className="flex-1 rounded-lg bg-neutral-900 px-3 py-1.5 font-semibold text-white hover:bg-neutral-800"
                            >
                              脱敏入库并生效
                            </button>
                          </div>
                          {sanitizePreview && (
                            <div className="space-y-1 rounded-lg border border-neutral-200 bg-white p-2.5">
                              <div className="font-semibold text-neutral-900">
                                更新预检：{sanitizePreview.action === "add" ? "新增，可与相关条目并存" : `明确修订 / 替代 -> ${sanitizePreview.next_version}`}（已脱敏 {sanitizePreview.replacements_count} 处）
                              </div>
                              <p className="text-neutral-700">{renderInlineCode(sanitizePreview.reason)}</p>
                              {(sanitizePreview.related_norms || []).length > 0 && <p className="text-neutral-600">相关但不自动废止：{sanitizePreview.related_norms.map((n) => n.code).join("、")}</p>}
                              <p className="font-mono text-neutral-800">{sanitizePreview.sanitized_text}</p>
                            </div>
                          )}
                        </div>
                      )}
                    </div>
                    </div>
                  </div>
                </div>

                <fieldset className="mt-4 rounded-lg border border-neutral-200 p-3">
                  <legend className="px-1 text-xs font-medium text-neutral-700">训练能力标签（可选，未选则按场景关联）</legend>
                  <div className="flex flex-wrap gap-3 text-xs text-neutral-600">{[["requirements", "需求与设计"], ["implementation", "代码交付"], ["testing", "测试验证"], ["security", "安全合规"], ["concurrency", "并发可靠性"], ["explanation", "理解与表达"]].map(([id, name]) => <label key={id} className="inline-flex items-center gap-1"><input type="checkbox" checked={competencyTags.includes(id)} onChange={(e) => setCompetencyTags((old) => e.target.checked ? [...old, id] : old.filter((v) => v !== id))} />{name}</label>)}</div>
                </fieldset>
                <div className="mt-5 flex items-center justify-end gap-3 border-t border-neutral-200 pt-4">
                  <button
                    type="button"
                    onClick={handlePublishTask}
                    disabled={creating || Math.abs(weightSum - 100) > 0.5}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-neutral-900 px-5 py-2.5 text-xs font-semibold text-white transition-colors hover:bg-neutral-800 disabled:opacity-60"
                  >
                    <PlusCircle className="h-4 w-4" strokeWidth={1.6} />
                    {creating ? "创建中..." : "发布任务并生成口令"}
                  </button>
                </div>
              </>
            )}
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

      {/* ==================== TAB 2: SUPERVISOR REVIEW (4-TAB FULL-WIDTH EVIDENCE) ==================== */}
      {subTab === "review" && (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
          {/* Slim Session List */}
          <div className="rounded-xl border border-neutral-200 bg-white p-4 lg:col-span-3">
            <h3 className="mb-3 text-sm font-semibold text-neutral-900">实习生提交列表</h3>
            {reports.length === 0 ? (
              <p className="rounded-lg bg-neutral-50 p-4 text-xs text-neutral-500">
                暂无提交记录，请先在学生端完成任务提交。
              </p>
            ) : (
              <div className="max-h-[680px] space-y-2 overflow-y-auto pr-0.5">
                {reports.map((rep) => {
                  const active = selectedSessionId === rep.session_id;
                  return (
                    <div
                      key={rep.session_id}
                      onClick={() => handleSelectReport(rep.session_id)}
                      className={`cursor-pointer rounded-lg border p-3 text-xs transition-colors ${
                        active
                          ? "border-neutral-900 bg-neutral-50"
                          : "border-neutral-200 hover:border-neutral-300"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2 font-semibold">
                        <span className="truncate text-neutral-900">
                          {rep.intern_name} · {rep.mode === "exam" ? "考核" : "训练"}
                        </span>
                        <span className="shrink-0 font-mono text-sm tabular-nums text-neutral-900">
                          {rep.latest_score ?? "--"} 分
                        </span>
                      </div>
                      <div className="mt-1 truncate text-neutral-600">{rep.task_title}</div>
                      <div className="mt-2 flex flex-wrap items-center gap-1.5">
                        <span
                          className={`rounded-md px-2 py-0.5 text-xs font-medium ${
                            rep.delivery_ready
                              ? "bg-emerald-50 text-emerald-700"
                              : "bg-red-50 text-red-700"
                          }`}
                        >
                          {rep.delivery_ready ? "可交付" : "未达标/阻断"}
                        </span>
                        <span className="rounded-md bg-neutral-100 px-2 py-0.5 text-xs text-neutral-600">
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

          {/* Spacious 9-Col Evidence Workspace */}
          <div className="min-w-0 rounded-xl border border-neutral-200 bg-white p-5 lg:col-span-9">
            {!reportDetail ? (
              <div className="py-20 text-center text-xs text-neutral-400">
                请在左侧选择一名实习生的提交记录进行验收审核。
              </div>
            ) : (
              <div className="space-y-5">
                {/* Compact Header + Status Gate */}
                <div className="flex flex-wrap items-start justify-between gap-3 border-b border-neutral-200 pb-4">
                  <div className="min-w-0 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <h3 className="text-base font-semibold text-neutral-900">
                        {reportDetail.intern_name} — {reportDetail.task_title}
                      </h3>
                      <span
                        className={`inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-xs font-medium ${
                          reportDetail.delivery_gate?.delivery_ready
                            ? "bg-emerald-50 text-emerald-700 border border-emerald-200"
                            : "bg-red-50 text-red-700 border border-red-200"
                        }`}
                      >
                        {reportDetail.delivery_gate?.delivery_ready ? (
                          <CheckCircle2 className="h-3.5 w-3.5" strokeWidth={1.6} />
                        ) : (
                          <ShieldAlert className="h-3.5 w-3.5" strokeWidth={1.6} />
                        )}
                        {reportDetail.delivery_gate?.status_label || "待完成终审"}
                      </span>
                    </div>
                    <div className="flex flex-wrap items-center gap-2.5 text-xs text-neutral-500">
                      <span className="font-mono font-semibold text-neutral-900">
                        综合 {reportDetail.latest_score ?? "--"} 分（及格线 {reportDetail.pass_score}）
                      </span>
                      <span>·</span>
                      <span>提交 {reportDetail.rounds_count} 轮</span>
                      <span>·</span>
                      <span className="font-mono">成本 ¥{(reportDetail.total_cost_cny || 0).toFixed(4)}</span>
                      <span>·</span>
                      <span
                        className={
                          reportDetail.paste_events_count > 0 ? "font-semibold text-amber-700" : ""
                        }
                      >
                        粘贴监测 {reportDetail.paste_events_count} 次
                      </span>
                    </div>
                  </div>

                  <button
                    type="button"
                    onClick={() => setCertOpen(true)}
                    className="inline-flex shrink-0 items-center gap-1.5 rounded-lg border border-neutral-200 bg-neutral-50 px-3 py-1.5 text-xs font-semibold text-neutral-800 transition-colors hover:bg-neutral-100"
                  >
                    <Award className="h-4 w-4 text-neutral-700" strokeWidth={1.6} />
                    能力凭证与雷达图
                  </button>
                </div>

                <WorkstationFlow state={reportDetail.workstations} sessionId={reportDetail.session_id} onShowToast={onShowToast} />

                {/* 4-Tab Evidence Switch Bar */}
                <div className="flex flex-wrap gap-1.5 border-b border-neutral-200 pb-3">
                  {[
                    ["overview", "评分与压测总览"],
                    ["diff", "代码改动 Diff"],
                    [
                      "qa",
                      `靶向追问原件（${(reportDetail.qa_evaluation?.qa_pairs || []).length}）`,
                    ],
                    [
                      "agents",
                      `多智能体取证与仲裁（${(reportDetail.agent_trace || []).length}）`,
                    ],
                  ].map(([secKey, secLabel]) => (
                    <button
                      key={secKey}
                      type="button"
                      onClick={() => setReviewSection(secKey)}
                      className={`rounded-lg px-3.5 py-2 text-xs font-medium transition-colors ${
                        reviewSection === secKey
                          ? "bg-neutral-900 text-white"
                          : "border border-neutral-200 bg-white text-neutral-700 hover:bg-neutral-50"
                      }`}
                    >
                      {secLabel}
                    </button>
                  ))}
                </div>

                {/* VIEW 1: SCORES & SANDBOX OVERVIEW */}
                {reviewSection === "overview" && (
                  <div className="space-y-4">
                    <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                      <div className="rounded-xl border border-neutral-200 bg-white p-4">
                        <div className="mb-3 text-xs font-semibold text-neutral-900">
                          各阶段权重与得分明细
                        </div>
                        <div className="space-y-3 text-xs">
                          {Object.entries(reportDetail.weights || {}).map(([stage, w]) => {
                            const sc = reportDetail.stage_scores?.[stage] ?? 0;
                            return (
                              <div key={stage}>
                                <div className="flex justify-between gap-2 text-xs">
                                  <span className="text-neutral-700">
                                    {stage}（{w}%）
                                  </span>
                                  <span className="font-mono font-semibold tabular-nums text-neutral-900">
                                    {sc} 分
                                  </span>
                                </div>
                                <div className="mt-1 h-1.5 overflow-hidden rounded-sm bg-neutral-200">
                                  <div
                                    className="h-full bg-neutral-900"
                                    style={{ width: `${sc}%` }}
                                  />
                                </div>
                              </div>
                            );
                          })}
                        </div>
                      </div>

                      <div className="rounded-xl border border-neutral-200 bg-white p-4 text-xs space-y-3">
                        <div className="text-xs font-semibold text-neutral-900">
                          隔离压测与红线门禁实据
                        </div>
                        <div className="rounded-lg border border-neutral-800 bg-neutral-950 p-3 font-mono text-xs leading-relaxed text-neutral-100 whitespace-pre-wrap break-words">
                          {reportDetail.sandbox_output?.stdout || "暂无压测日志"}
                        </div>
                        {(reportDetail.redline_violations || []).length > 0 && (
                          <div className="space-y-1.5">
                            {reportDetail.redline_violations.map((v, i) => (
                              <div
                                key={i}
                                className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs font-medium text-red-800"
                              >
                                红线阻断 [{v.code}]：{v.title}
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    </div>

                    {((reportDetail.project_defects || []).length > 0 ||
                      (reportDetail.personal_gaps || []).length > 0) && (
                      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                        <div className="rounded-xl border border-neutral-200 bg-neutral-50 p-4 space-y-2">
                          <div className="text-xs font-semibold text-neutral-900">
                            代码行级缺陷诊断（{reportDetail.project_defects?.length || 0}）
                          </div>
                          {(reportDetail.project_defects || []).length === 0 ? (
                            <p className="text-xs text-neutral-500">无显著阻断性缺陷。</p>
                          ) : (
                            <div className="space-y-2 text-xs">
                              {reportDetail.project_defects.map((d, idx) => (
                                <div
                                  key={idx}
                                  className="rounded-lg border border-neutral-200 bg-white p-2.5 space-y-1"
                                >
                                  <div className="flex flex-wrap items-center gap-1.5 font-medium text-neutral-900">
                                    <span className="rounded border border-neutral-200 bg-neutral-50 px-1.5 py-0.5 font-mono text-xs">
                                      L{String(d.line || 1).padStart(3, "0")}
                                    </span>
                                    <span className="font-mono text-red-700">[{d.rule_code}]</span>
                                    <span>{d.title}</span>
                                  </div>
                                  <p className="leading-relaxed text-neutral-600 break-words">
                                    {renderInlineCode(d.plain_explanation)}
                                  </p>
                                </div>
                              ))}
                            </div>
                          )}
                        </div>

                        <div className="rounded-xl border border-neutral-200 bg-neutral-50 p-4 space-y-2">
                          <div className="text-xs font-semibold text-neutral-900">
                            个人工程思维与流程短板
                          </div>
                          {(reportDetail.personal_gaps || []).length === 0 ? (
                            <p className="text-xs text-neutral-500">整体工程排查思路清晰。</p>
                          ) : (
                            <ul className="space-y-2 text-xs">
                              {reportDetail.personal_gaps.map((g, idx) => (
                                <li
                                  key={idx}
                                  className="rounded-lg border border-neutral-200 bg-white px-3 py-2 leading-relaxed text-neutral-700 break-words"
                                >
                                  {renderInlineCode(g)}
                                </li>
                              ))}
                            </ul>
                          )}
                        </div>
                      </div>
                    )}
                  </div>
                )}

                {/* VIEW 2: FULL-WIDTH CODE DIFF */}
                {reviewSection === "diff" && (
                  <div className="space-y-2">
                    <div className="flex items-center justify-between text-xs text-neutral-600">
                      <span className="flex items-center gap-1.5 font-semibold text-neutral-900">
                        <FileCode className="h-4 w-4 text-neutral-600" strokeWidth={1.6} />
                        实习生提交代码完整变更对照（相对初始基线）
                      </span>
                      <span className="text-xs text-neutral-500">支持全幅查看与横向滚动</span>
                    </div>
                    {renderUnifiedDiff(reportDetail.code_diff)}
                  </div>
                )}

                {/* VIEW 3: FULL-WIDTH ANTI-COPYPASTE Q&A TRANSCRIPT (NO CLIPPING) */}
                {reviewSection === "qa" && (
                  <div className="space-y-3">
                    <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-neutral-200 bg-neutral-50 px-4 py-3 text-xs">
                      <span className="flex items-center gap-1.5 font-semibold text-neutral-900">
                        <FileCheck2 className="h-4 w-4 text-neutral-600" strokeWidth={1.6} />
                        防 AI 代写靶向追问原件 · 判定：{reportDetail.qa_evaluation?.verdict || "待完成"}
                      </span>
                      <span className="font-mono font-semibold tabular-nums text-neutral-900">
                        理解度得分：{reportDetail.qa_evaluation?.understanding_score ?? "--"} 分
                      </span>
                    </div>

                    {(reportDetail.qa_evaluation?.qa_pairs || []).length === 0 ? (
                      <div className="rounded-xl border border-dashed border-neutral-300 bg-white p-8 text-center text-xs text-neutral-500">
                        实习生尚未提交靶向追问作答记录。
                      </div>
                    ) : (
                      <div className="space-y-3">
                        {reportDetail.qa_evaluation.qa_pairs.map((pair, idx) => (
                          <div
                            key={idx}
                            className="rounded-xl border border-neutral-200 bg-white p-4 space-y-2.5"
                          >
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <span className="rounded border border-neutral-200 bg-neutral-50 px-2 py-0.5 font-mono text-xs font-semibold text-neutral-900">
                                第 {idx + 1} 题 · 行号 {pair.line_ref}
                              </span>
                              <span className="font-mono text-xs tabular-nums text-neutral-500">
                                限时作答耗时 {pair.elapsed_sec}s
                              </span>
                            </div>
                            <div className="text-sm font-medium leading-relaxed text-neutral-900 whitespace-pre-wrap break-words">
                              {renderInlineCode(pair.question)}
                            </div>
                            <div className="rounded-lg border border-neutral-200 bg-neutral-50 p-3.5 text-xs leading-relaxed text-neutral-800 whitespace-pre-wrap break-words">
                              <span className="mr-1.5 font-semibold text-neutral-900">实习生原答：</span>
                              {pair.answer || "（未作答）"}
                            </div>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                )}

                {/* VIEW 4: FULL-WIDTH REWRITTEN MULTI-AGENT EVIDENCE & ARBITRATION */}
                {reviewSection === "agents" && (
                  <div className="space-y-3">
                    {reportDetail.arbitration_summary && (
                      <div className="rounded-xl border border-neutral-300 bg-neutral-50 p-4 space-y-1.5">
                        <div className="text-xs font-semibold text-neutral-900">
                          总审交叉质证总结论（Arbiter）
                        </div>
                        <p className="text-xs leading-relaxed text-neutral-800 whitespace-pre-wrap break-words">
                          {renderInlineCode(reportDetail.arbitration_summary)}
                        </p>
                      </div>
                    )}

                    {(reportDetail.agent_trace || []).length === 0 ? (
                      <div className="rounded-xl border border-dashed border-neutral-300 bg-white p-8 text-center text-xs text-neutral-500">
                        暂无多智能体工具取证记录。
                      </div>
                    ) : (
                      <div className="space-y-3">
                        {reportDetail.agent_trace.map((ag, idx) => (
                          <div
                            key={idx}
                            className="min-w-0 overflow-hidden rounded-xl border border-neutral-200 bg-white p-4 space-y-2.5"
                          >
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <div className="flex flex-wrap items-center gap-2 min-w-0">
                                <span className="rounded-md bg-neutral-900 px-2 py-0.5 text-xs font-medium text-white">
                                  {cleanBadgeText(ag.role_badge)}
                                </span>
                                <span className="text-sm font-semibold text-neutral-900">
                                  {ag.agent_name}
                                </span>
                                {ag.model && (
                                  <span className="rounded border border-neutral-200 bg-neutral-50 px-2 py-0.5 font-mono text-xs text-neutral-600">
                                    {ag.model}
                                  </span>
                                )}
                              </div>
                              <span className="font-mono text-xs tabular-nums text-neutral-500">
                                耗时 {ag.latency_ms ?? 0} ms
                              </span>
                            </div>

                            {(ag.tools_called || []).length > 0 && (
                              <div className="flex min-w-0 flex-wrap items-center gap-2">
                                {ag.tools_called.map((tc, tIdx) => (
                                  <div
                                    key={tIdx}
                                    className="max-w-full rounded-md border border-neutral-200 bg-neutral-50 px-2.5 py-1 text-xs leading-relaxed"
                                  >
                                    <span className="text-neutral-500">调用工具 </span>
                                    <code className="break-all font-mono font-semibold text-neutral-900">
                                      {tc.tool}
                                    </code>
                                    {tc.summary && (
                                      <span className="ml-1.5 break-words text-neutral-600">
                                        · {tc.summary}
                                      </span>
                                    )}
                                  </div>
                                ))}
                              </div>
                            )}

                            <div className="rounded-lg border border-neutral-200 bg-neutral-50 p-3 text-xs leading-relaxed text-neutral-800 whitespace-pre-wrap break-words">
                              {renderInlineCode(ag.conclusion || "已完成该域规范核验与证据采集。")}
                            </div>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                )}

                {(reportDetail.review_readiness?.blockers || []).length > 0 && <p className="rounded-lg bg-amber-50 p-3 text-xs text-amber-800">验收前需补齐：{reportDetail.review_readiness.blockers.join("；")}</p>}
                {/* Supervisor Final Sign-off Footer */}
                <div className="rounded-xl border border-neutral-200 bg-neutral-50 p-4">
                  <div className="mb-2 text-xs font-semibold text-neutral-900">主管终审签批意见</div>
                  <div className="flex flex-wrap gap-2">
                    <input
                      type="text"
                      value={supervisorNote}
                      onChange={(e) => setSupervisorNote(e.target.value)}
                      placeholder="填写终审评语（例如：并发事务锁理解清晰，准予接入正式项目交付）..."
                      className="min-w-[220px] flex-1 rounded-lg border border-neutral-300 bg-white px-3 py-2 text-xs text-neutral-900"
                    />
                    <button
                      type="button"
                      onClick={() => handleDecision("approved")}
                      disabled={!reportDetail.delivery_gate?.delivery_ready || (reportDetail.review_readiness?.blockers || []).length > 0}
                      title={reportDetail.delivery_gate?.delivery_ready ? "核对当前版本证据后验收" : "当前提交尚未达到交付要求，请先修复"}
                      className="inline-flex items-center gap-1 rounded-lg bg-emerald-700 px-3.5 py-2 text-xs font-semibold text-white transition-colors hover:bg-emerald-800 disabled:cursor-not-allowed disabled:opacity-50"
                    >
                      <ThumbsUp className="h-3.5 w-3.5" strokeWidth={1.6} />
                      验收通过
                    </button>
                    <button
                      type="button"
                      onClick={() => handleDecision("rejected")}
                      className="inline-flex items-center gap-1 rounded-lg border border-red-300 bg-white px-3.5 py-2 text-xs font-semibold text-red-700 transition-colors hover:bg-red-50"
                    >
                      <ThumbsDown className="h-3.5 w-3.5" strokeWidth={1.6} />
                      退回补强
                    </button>
                    {reportDetail.supervisor_decision === "approved" && (
                      <button
                        type="button"
                        onClick={handleConsolidateSop}
                        disabled={consolidatingSop}
                        className="inline-flex items-center gap-1 rounded-lg border border-neutral-300 bg-white px-3.5 py-2 text-xs font-semibold text-neutral-800 transition-colors hover:bg-neutral-100 disabled:opacity-60"
                      >
                        {consolidatingSop ? "沉淀中..." : "发布修复经验与 SOP"}
                      </button>
                    )}
                  </div>
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* ==================== TAB 3: UNIFIED THREE-LAYER MEMORY PIPELINE ==================== */}
      {subTab === "norms" && (
        <div className="mx-auto max-w-[1500px] space-y-6">
          {/* Row 1: 3-Stage Pipeline Funnel (0 Extra LLM API Calls) */}
          <div className="rounded-xl border border-neutral-200 bg-white p-5 space-y-3.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h3 className="text-[15px] font-semibold text-neutral-900">
                  工程记忆转化流水线（本地 AST + Diff + 沙箱实测 · 0 额外 API 开销）
                </h3>
                <p className="mt-1 text-xs leading-relaxed text-neutral-600">
                  提交与终审保存为原始事件；最新提交验证通过且主管批准后，可发布经过脱敏的修复案例、关系链与操作 SOP。新提交或撤销批准会停止复用旧经验。
                </p>
              </div>
              <span className="rounded-md border border-neutral-200 bg-neutral-50 px-3 py-1 text-xs text-neutral-700 tabular-nums">
                额外 API 调用：
                <span className="font-mono font-semibold text-neutral-900">
                  {memoryOverview.pipeline_funnel?.external_api_calls ?? 0}
                </span>{" "}
                次
              </span>
            </div>

            <div className="grid grid-cols-2 gap-3.5 md:grid-cols-4">
              <div className="rounded-lg border border-neutral-200 bg-neutral-50 p-3.5">
                <div className="text-xs font-medium text-neutral-600">① 情景记忆 · 原始事件</div>
                <div className="mt-1 font-mono text-xl font-semibold tabular-nums text-neutral-900">
                  {memoryOverview.pipeline_funnel?.episodes_count ??
                    memoryOverview.recent_episodes?.length ??
                    0}
                </div>
                <div className="mt-0.5 text-xs text-neutral-600">沙箱修复 / 主管终审 / 规范变更</div>
              </div>
              <div className="rounded-lg border border-neutral-200 bg-neutral-50 p-3.5">
                <div className="text-xs font-medium text-neutral-600">② 语义记忆 · 弃用决策演进</div>
                <div className="mt-1 font-mono text-xl font-semibold tabular-nums text-neutral-900">
                  {memoryOverview.pipeline_funnel?.decisions_count ??
                    memoryOverview.decision_evolutions?.length ??
                    0}
                </div>
                <div className="mt-0.5 text-xs text-neutral-600">旧写法弃用原因 + 替代代码</div>
              </div>
              <div className="rounded-lg border border-neutral-200 bg-neutral-50 p-3.5">
                <div className="text-xs font-medium text-neutral-600">③ 程序记忆 · 固化 SOP</div>
                <div className="mt-1 font-mono text-xl font-semibold tabular-nums text-neutral-900">
                  {memoryOverview.pipeline_funnel?.sops_count ??
                    memoryOverview.procedural_sops?.length ??
                    0}
                </div>
                <div className="mt-0.5 text-xs text-neutral-600">沉淀自已验证闭环与终审经验</div>
              </div>
              <div className="rounded-lg border border-neutral-200 bg-neutral-50 p-3.5">
                <div className="text-xs font-medium text-neutral-600">④ 主动工作记忆带教</div>
                <div className="mt-1 font-mono text-xl font-semibold tabular-nums text-emerald-700">
                  {memoryOverview.pipeline_funnel?.helped_interns_total ?? 0}{" "}
                  <span className="font-sans text-xs font-medium">人次</span>
                </div>
                <div className="mt-0.5 text-xs text-neutral-600">实习生写出旧写法时自动唤醒</div>
              </div>
            </div>
          </div>

          <section className="rounded-xl border border-neutral-200 bg-white p-5 space-y-3">
            <h3 className="text-[15px] font-semibold text-neutral-900">检索团队知识与修复经验</h3>
            <form onSubmit={searchKnowledge} className="flex gap-2">
              <input value={knowledgeQuery} onChange={(e) => setKnowledgeQuery(e.target.value)}
                placeholder="例如：claim_coupon 关联哪些规范？配送费用计算怎么修复？"
                className="min-w-0 flex-1 rounded-lg border border-neutral-300 px-3 py-2 text-sm" />
              <button disabled={searchingKnowledge} className="rounded-lg bg-neutral-900 px-4 py-2 text-xs text-white disabled:opacity-60">
                {searchingKnowledge ? "检索中…" : "检索"}
              </button>
            </form>
            {knowledgeResult && <div className="space-y-3">
              <div className="whitespace-pre-wrap break-words rounded-lg bg-neutral-50 p-3 text-xs leading-relaxed">{knowledgeResult.answer_summary}</div>
              {(knowledgeResult.evidence || []).map((evidence, i) => <details key={`${evidence.source_id}-${i}`} className="rounded-lg border border-neutral-200 p-3 text-xs">
                <summary className="cursor-pointer font-medium">来源原文：{evidence.title} {evidence.version && `· ${evidence.version}`}</summary>
                <pre className="mt-2 max-h-72 overflow-auto whitespace-pre-wrap break-words font-mono leading-relaxed">{evidence.quote}</pre>
              </details>)}
            </div>}
          </section>

          {/* Row 2: Unified Decision Evolution Timeline */}
          <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-[15px] font-semibold text-neutral-900">
                团队方案弃用演进与衍生 SOP 时间线（改前旧写法 → 为什么舍弃 → 改用新代码）
              </h3>
              <span className="text-xs text-neutral-600">同一经验的三层演化视图</span>
            </div>

            <div className="space-y-3.5">
              {(memoryOverview.decision_evolutions || []).map((d) => (
                <div
                  key={d.id}
                  className="rounded-xl border border-neutral-200 bg-white p-5 space-y-3"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="rounded bg-neutral-900 px-2.5 py-0.5 font-mono text-xs font-medium text-white">
                        {d.norm_citation}
                      </span>
                      <span className="text-xs text-neutral-600">{d.origin === "approved_session" ? "真实会话 · 已审核发布" : "预置示例经验"}</span>
                      {d.superseded_norm && (
                        <span className="rounded border border-neutral-200 bg-neutral-50 px-2.5 py-0.5 text-xs text-neutral-700">
                          替代 <span className="font-mono font-medium">{d.superseded_norm}</span>
                        </span>
                      )}
                      <span className="rounded border border-amber-200 bg-amber-50 px-2.5 py-0.5 text-xs text-amber-900">
                        依据 <span className="font-mono font-medium">{d.incident_ref}</span>
                      </span>
                      <h4 className="text-[15px] font-semibold text-neutral-900">{d.title}</h4>
                    </div>
                    <div className="flex items-center gap-2 text-xs tabular-nums text-neutral-600">
                      <span>关联事件 {d.source_episode_count} 次</span>
                      <span>·</span>
                      <span className="font-medium text-emerald-700">
                        已帮 {d.helped_intern_count} 人次避坑
                      </span>
                    </div>
                  </div>

                  <div className="rounded-lg border border-neutral-200 bg-neutral-50 px-3.5 py-2.5 text-[13px] leading-relaxed text-neutral-800">
                    <strong className="text-neutral-900">为什么被舍弃：</strong>
                    {d.why_abandoned}
                    <div className="mt-1.5 text-xs text-neutral-600">
                      跨模态依赖链路：
                      <span className="font-mono text-neutral-700">{d.relation_chain}</span>
                    </div>
                  </div>

                  <div className="grid grid-cols-1 gap-3.5 md:grid-cols-2">
                    <div className="space-y-1.5">
                      <div className="text-xs font-medium text-red-700">
                        旧实现 / 修复前代码
                      </div>
                      <pre className="overflow-x-auto rounded-lg border border-red-200 bg-red-50/40 p-3 font-mono text-xs leading-relaxed text-neutral-800">
                        {d.deprecated_code}
                      </pre>
                    </div>
                    <div className="space-y-1.5">
                      <div className="text-xs font-medium text-emerald-700">
                        已验证实现（复用时需重新验证）
                      </div>
                      <pre className="overflow-x-auto rounded-lg border border-emerald-200 bg-emerald-50/40 p-3 font-mono text-xs leading-relaxed text-neutral-900">
                        {d.replacement_code}
                      </pre>
                    </div>
                  </div>

                  {(d.sop_steps || []).length > 0 && (
                    <details className="rounded-lg border border-neutral-200 bg-neutral-50 px-3.5 py-2.5 text-xs">
                      <summary className="cursor-pointer font-medium text-neutral-800">
                        衍生程序记忆：{d.sop_title || "团队标准化排障 SOP"}（{d.sop_steps.length} 步）
                      </summary>
                      <div className="mt-2.5 space-y-1.5 text-neutral-800">
                        {d.sop_steps.map((st, sIdx) => (
                          <div key={sIdx} className="rounded border border-neutral-200 bg-white p-2.5 leading-relaxed">
                            {renderInlineCode(st)}
                          </div>
                        ))}
                      </div>
                    </details>
                  )}
                </div>
              ))}
            </div>
          </div>

          {/* Row 3: Pure Read-Only Memory Ledger (Episodic Stream + Norm Version Ledger) */}
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <div className="rounded-xl border border-neutral-200 bg-white p-5">
              <div className="mb-3 flex items-center justify-between">
                <h3 className="text-[15px] font-semibold text-neutral-900">
                  实时情景记忆事件流（Episodic Stream）
                </h3>
                <span className="text-xs text-neutral-600">自动写入 · 向上归并</span>
              </div>
              <div className="max-h-[460px] space-y-2.5 overflow-y-auto pr-1">
                {(memoryOverview.recent_episodes || []).map((ep) => {
                  const typeLabel =
                    ep.event_type === "verified_fix"
                      ? "压测修复通过"
                      : ep.event_type === "submission_defect"
                      ? "压测缺陷拦截"
                      : ep.event_type === "supervisor_review"
                      ? "主管终审批注"
                      : ep.event_type === "norm_evolution"
                      ? "规范演进变更"
                      : "历史事故复盘";
                  const badgeCls =
                    ep.event_type === "verified_fix"
                      ? "bg-emerald-50 text-emerald-700"
                      : ep.event_type === "submission_defect"
                      ? "bg-red-50 text-red-700"
                      : "bg-neutral-100 text-neutral-700";
                  return (
                    <div
                      key={ep.id}
                      className="rounded-lg border border-neutral-200 bg-neutral-50 p-3.5 space-y-1.5"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <span className={`rounded px-2 py-0.5 text-xs font-medium ${badgeCls}`}>
                            {typeLabel}
                          </span>
                          <span className="text-xs font-semibold text-neutral-900">{ep.actor}</span>
                        </div>
                        <span className="font-mono text-xs tabular-nums text-neutral-600">
                          {ep.created_at?.replace("T", " ").slice(0, 16)}
                        </span>
                      </div>
                      <p className="text-[13px] leading-relaxed text-neutral-800">
                        {renderInlineCode(ep.why_abandoned)}
                      </p>
                      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-neutral-600">
                        <span>
                          依据：<span className="font-mono text-neutral-800">{ep.incident_ref || ep.rule_code}</span>
                        </span>
                        {ep.consolidated_to && (
                          <span>
                            归并至：<span className="font-mono text-neutral-800">{ep.consolidated_to}</span>
                          </span>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>

            <div className="rounded-xl border border-neutral-200 bg-white p-5">
              <div className="mb-3 flex items-center justify-between">
                <h3 className="flex items-center gap-1.5 text-[15px] font-semibold text-neutral-900">
                  <ShieldCheck className="h-4 w-4 text-emerald-600" strokeWidth={1.6} />
                  规范与工程资料版本台账（{(memoryOverview.episodic_norms?.length || norms.length)} 条）
                </h3>
                <span className="text-xs text-neutral-600">通用规范全员可读 · 工程资料按范围读取</span>
              </div>
              <div className="max-h-[460px] space-y-2.5 overflow-y-auto pr-1">
                {(memoryOverview.episodic_norms?.length ? memoryOverview.episodic_norms : norms).map((n) => (
                  <div
                    key={n.id}
                    className={`rounded-lg border p-3.5 ${
                      n.status === "superseded"
                        ? "border-neutral-200 bg-neutral-100 opacity-80"
                        : "border-neutral-200 bg-neutral-50"
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-1.5">
                      <span className="text-xs font-semibold text-neutral-900">
                        <span className="mr-1.5 font-mono">[{n.code}@{n.version || "v1.0"}]</span>
                        {n.title}
                      </span>
                      <div className="flex items-center gap-1.5">
                        {n.access_role === "enterprise_only" && (
                          <span className="rounded bg-amber-100 px-2 py-0.5 text-xs font-medium text-amber-900">
                            仅主管
                          </span>
                        )}
                        <span
                          className={`rounded px-2 py-0.5 text-xs font-medium ${
                            n.status === "superseded"
                              ? "bg-neutral-200 text-neutral-700"
                              : n.is_redline
                              ? "bg-red-100 text-red-700"
                              : "bg-emerald-50 text-emerald-700"
                          }`}
                        >
                          {n.status === "superseded" ? "已废止" : n.is_redline ? "现行红线" : "现行"}
                        </span>
                      </div>
                    </div>
                    <p className="mt-1.5 text-xs leading-relaxed text-neutral-700">
                      {renderInlineCode(n.content)}
                    </p>
                  </div>
                ))}
              </div>
            </div>
          </div>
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
