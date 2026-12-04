import React from "react";
import {
  PolarAngleAxis,
  PolarGrid,
  PolarRadiusAxis,
  Radar,
  RadarChart,
  ResponsiveContainer,
  Tooltip,
} from "recharts";
import { CheckCircle2, Download, ShieldAlert, ShieldCheck, X } from "lucide-react";
import { renderInlineCode } from "../utils/inlineCode";

const LAB_TITLE_MAP = {
  lab_concurrency_hotfix: "高并发优惠券秒杀超卖缺陷修复",
  lab_sqli_redaction: "遗留订单查询服务重构与安全加固",
  lab_ratelimit_api: "企业级退款策略与接口限流服务研发",
};

const SHORT_STAGE_LABELS = {
  "日志排障与根因定位": "日志排障",
  "最小侵入修复": "最小修复",
  "并发回归压测": "并发压测",
  "靶向追问与故障复盘": "靶向追问",
  "遗留代码解读与接口对齐": "代码对齐",
  "增量编码与合规加固": "合规加固",
  "安全与边界压测": "安全压测",
  "靶向追问与PR交付": "追问交付",
  "模糊需求澄清": "需求澄清",
  "架构与接口设计": "架构设计",
  "核心编码实现": "核心编码",
  "限流与边界压测": "限流压测",
  "靶向追问与规范交付": "规范交付",
};

export default function CertificateModal({ open, onClose, data }) {
  if (!open || !data) return null;

  const stageScores = data.stage_scores || {};
  const radarData = Object.entries(stageScores).map(([stage, score]) => ({
    subject: SHORT_STAGE_LABELS[stage] || stage.slice(0, 4),
    fullName: stage,
    score: Number(score) || 0,
  }));

  // Ensure 5 points on radar if fewer than 5 stages by adding compliance index
  if (radarData.length > 0 && radarData.length < 5) {
    radarData.push({
      subject: "红线合规",
      fullName: "安全红线合规度",
      score: (data.redline_violations || []).length === 0 ? 100 : 35,
    });
  }

  const deliveryGate = data.delivery_gate || {};
  const deliveryReady = Boolean(deliveryGate.delivery_ready ?? data.delivery_ready);
  const cert = data.certificate || {};
  const sha256 = cert.sha256 || data.certificate_fingerprint || "完成代码验证后自动生成";
  const displayTaskTitle = data.task_title || LAB_TITLE_MAP[data.lab_id] || data.lab_id;

  const handleExportJson = () => {
    const payload = cert.people_chain_payload || {
      schema_version: "devsandbox.cert.v1",
      adapter_target: "people_chain_open_attestation_reserved",
      content_sha256: sha256,
      intern_name: data.intern_name,
      task_title: displayTaskTitle,
      weighted_score: data.latest_score ?? data.weighted_score,
      delivery_ready: deliveryReady,
    };
    const blob = new Blob([JSON.stringify(payload, null, 2)], {
      type: "application/json;charset=utf-8",
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `devsandbox_certificate_${data.session_id || "snapshot"}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-neutral-950/50 p-4">
      <div className="relative max-h-[90vh] w-full max-w-3xl overflow-y-auto rounded-2xl border border-neutral-200 bg-white shadow-[0_8px_24px_rgba(0,0,0,0.08)]">
        <div className="flex items-center justify-between border-b border-neutral-200 px-6 py-4">
          <div className="flex items-center gap-2.5">
            <ShieldCheck className="h-5 w-5 text-neutral-700" strokeWidth={1.6} />
            <div>
              <h3 className="text-base font-semibold text-neutral-900">
                岗位实训能力与交付准入凭证
              </h3>
              <p className="text-xs text-neutral-500">
                本地 SHA-256 存证指纹 · 预留“人民链”开放存证接入接口
              </p>
            </div>
          </div>
          <button
            onClick={onClose}
            aria-label="关闭弹窗"
            className="rounded-lg p-1.5 text-neutral-400 transition-colors hover:bg-neutral-100 hover:text-neutral-700"
          >
            <X className="h-5 w-5" strokeWidth={1.6} />
          </button>
        </div>

        <div className="space-y-5 p-6">
          {/* Header status */}
          <div
            className={`flex flex-wrap items-center justify-between gap-4 rounded-xl border p-4 ${
              deliveryReady
                ? "border-emerald-200 bg-emerald-50/70"
                : "border-rose-200 bg-rose-50/70"
            }`}
          >
            <div>
              <div className="text-sm font-medium text-slate-600">
                实训成员：{data.intern_name} · 任务：{displayTaskTitle}
              </div>
              <div className="mt-1 flex items-center gap-2">
                {deliveryReady ? (
                  <CheckCircle2 className="h-5 w-5 text-emerald-600" />
                ) : (
                  <ShieldAlert className="h-5 w-5 text-rose-600" />
                )}
                <span
                  className={`text-base font-bold ${
                    deliveryReady ? "text-emerald-800" : "text-rose-800"
                  }`}
                >
                  {deliveryGate.status_label ||
                    (deliveryReady ? "绿灯 · 符合企业交付标准" : "红灯阻断 · 触发红线拦截")}
                </span>
              </div>
              <p className="mt-1 text-xs text-slate-600">{deliveryGate.summary}</p>
            </div>
            <div className="text-right">
              <div className="text-xs text-neutral-500">加权综合得分</div>
              <div className="font-mono text-3xl font-semibold tabular-nums text-neutral-900">
                {data.latest_score ?? data.weighted_score ?? "--"}
                <span className="ml-1 text-sm font-normal text-neutral-500">分</span>
              </div>
            </div>
          </div>

          {/* Radar + Evidence */}
          <div className="grid grid-cols-1 gap-5 md:grid-cols-2">
            <div className="rounded-xl border border-neutral-200 bg-neutral-50 p-4">
              <div className="mb-1 text-sm font-semibold text-neutral-900">
                全流程能力雷达图
              </div>
              <div className="h-[300px] w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <RadarChart
                    data={radarData}
                    cx="50%"
                    cy="52%"
                    outerRadius="74%"
                    margin={{ top: 12, right: 20, bottom: 12, left: 20 }}
                  >
                    <PolarGrid stroke="#d4d4d8" />
                    <PolarAngleAxis
                      dataKey="subject"
                      tick={{ fill: "#171717", fontSize: 12, fontWeight: 500 }}
                    />
                    <PolarRadiusAxis
                      angle={90}
                      domain={[0, 100]}
                      tickCount={5}
                      axisLine={false}
                      tick={{ fill: "#737373", fontSize: 10 }}
                      tickFormatter={(v) => (v === 0 || v === 100 ? "" : String(v))}
                    />
                    <Radar
                      name="能力得分"
                      dataKey="score"
                      stroke="#1d4ed8"
                      strokeWidth={2}
                      fill="#1d4ed8"
                      fillOpacity={0.18}
                      dot={{ r: 3.5, fill: "#1d4ed8", stroke: "#ffffff", strokeWidth: 1.5 }}
                    />
                    <Tooltip
                      formatter={(val, _name, props) => [`${val} 分`, props?.payload?.fullName || "得分"]}
                    />
                  </RadarChart>
                </ResponsiveContainer>
              </div>
              {radarData.length > 0 && (
                <div className="mt-2 flex flex-wrap justify-center gap-1.5">
                  {radarData.map((item) => (
                    <span
                      key={item.subject}
                      className="rounded-md border border-neutral-200 bg-white px-2 py-0.5 text-[11px] text-neutral-700"
                    >
                      {item.subject}{" "}
                      <span className="font-mono font-semibold tabular-nums text-neutral-900">
                        {item.score}分
                      </span>
                    </span>
                  ))}
                </div>
              )}
            </div>

            <div className="space-y-3 rounded-xl border border-slate-200 bg-slate-50/60 p-4">
              <div className="text-sm font-semibold text-slate-800">
                关键证据链（代码行号与压测实据绑定）
              </div>
              <div className="space-y-2 text-xs">
                <div className="rounded-lg border border-slate-200 bg-white p-2.5 leading-relaxed">
                  <span className="font-semibold text-slate-700">隔离测试实据：</span>
                  <span className="text-slate-600">
                    {data.sandbox_output?.stdout || data.sandbox_summary?.stdout || "已运行真实隔离压测"}
                  </span>
                </div>
                {(data.project_defects || []).slice(0, 3).map((d, idx) => (
                  <div key={idx} className="rounded-lg border border-slate-200 bg-white p-2.5">
                    <span className="mr-1.5 rounded bg-slate-100 px-1.5 py-0.5 font-mono text-xs font-semibold text-slate-700">
                      L{String(d.line || 1).padStart(3, "0")}
                    </span>
                    <span className="font-semibold text-slate-800">[{d.rule_code}] {d.title}</span>
                  </div>
                ))}
                {(data.personal_gaps || []).slice(0, 2).map((g, idx) => (
                  <div key={idx} className="rounded-lg border border-amber-200 bg-amber-50/60 p-2.5 text-amber-900">
                    能力短板提示：{renderInlineCode(g)}
                  </div>
                ))}
              </div>
            </div>
          </div>

          {/* SHA-256 fingerprint box */}
          <div className="rounded-xl border border-neutral-200 bg-neutral-50 p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <div className="text-xs font-medium text-neutral-900">
                  本地 SHA-256 存证指纹（预留“人民链”开放存证接入接口）
                </div>
                <div className="mt-1 break-all font-mono text-xs text-neutral-600">
                  {sha256}
                </div>
              </div>
              <button
                onClick={handleExportJson}
                className="inline-flex items-center gap-1.5 rounded-lg bg-neutral-900 px-3.5 py-2 text-xs font-medium text-white transition-colors hover:bg-neutral-800"
              >
                <Download className="h-4 w-4" strokeWidth={1.6} />
                导出标准存证 JSON
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
