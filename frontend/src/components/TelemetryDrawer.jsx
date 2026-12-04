import React, { useState } from "react";
import {
  Activity,
  ChevronLeft,
  ChevronRight,
  Coins,
  Cpu,
} from "lucide-react";
import { renderInlineCode } from "../utils/inlineCode";

export default function TelemetryDrawer({ session }) {
  const [open, setOpen] = useState(false);

  if (!session) return null;

  const telemetry = session.telemetry || {};
  const latestSub = session.latest_submission;
  const review = latestSub?.agent_review || {};
  const deliverables = session.stage_deliverables || {};
  const stages = session.pipeline_stages || [];
  const weights = session.weights || {};
  const stageScores = review.stage_scores || {};

  const budgetCny = Number(session.budget_cny || 1.0);
  const spentCny = Number(telemetry.total_cost_cny || 0);
  const budgetPct = Math.min(100, Math.round((spentCny / Math.max(0.01, budgetCny)) * 100));
  const cachePct = Math.round((telemetry.cumulative_cache_hit_rate || 0) * 100);
  const hasUpdates = Boolean(
    latestSub || Object.keys(deliverables).length > 0 || telemetry.total_tokens > 0
  );

  return (
    <>
      {/* Quiet Right-Edge Collapse Tab */}
      {!open && (
        <button
          type="button"
          onClick={() => setOpen(true)}
          aria-label="展开右侧观测台"
          className="fixed right-0 top-1/2 z-40 flex -translate-y-1/2 flex-col items-center gap-1.5 rounded-l-lg border border-r-0 border-neutral-300 bg-white px-2 py-3 text-neutral-700 shadow-[0_2px_8px_rgba(0,0,0,0.06)] transition-colors hover:bg-neutral-50 hover:text-neutral-900"
        >
          <ChevronLeft className="h-4 w-4 text-neutral-600" strokeWidth={1.6} />
          <span
            className="text-xs font-medium"
            style={{ writingMode: "vertical-rl" }}
          >
            观测台
          </span>
          {hasUpdates && (
            <span className="h-1.5 w-1.5 rounded-full bg-neutral-900" title="已有评测数据" />
          )}
        </button>
      )}

      {/* Calm Scrim */}
      {open && (
        <div
          className="fixed inset-0 z-40 bg-neutral-950/20"
          onClick={() => setOpen(false)}
        />
      )}

      {/* Slide-Over Panel */}
      <aside
        className={`fixed inset-y-0 right-0 z-50 flex w-80 flex-col border-l border-neutral-200 bg-white shadow-[0_8px_24px_rgba(0,0,0,0.08)] transition-transform duration-200 sm:w-96 ${
          open ? "translate-x-0" : "translate-x-full"
        }`}
      >
        <div className="flex items-center justify-between border-b border-neutral-200 bg-neutral-50 px-4 py-3">
          <div className="flex items-center gap-2">
            <Cpu className="h-4 w-4 text-neutral-600" strokeWidth={1.6} />
            <h3 className="text-xs font-semibold text-neutral-900">
              得分明细与词元额度
            </h3>
          </div>
          <button
            type="button"
            onClick={() => setOpen(false)}
            aria-label="收起观测台"
            className="inline-flex items-center gap-1 rounded-md border border-neutral-200 bg-white px-2 py-1 text-xs font-medium text-neutral-600 transition-colors hover:bg-neutral-100"
          >
            <ChevronRight className="h-3.5 w-3.5" strokeWidth={1.6} />
            收起
          </button>
        </div>

        <div className="flex-1 space-y-5 overflow-y-auto p-4 text-xs">
          {/* 1. Stage Weights & Earned Scores */}
          <section className="space-y-2.5">
            <div className="flex items-center justify-between">
              <span className="flex items-center gap-1.5 font-semibold text-neutral-900">
                <Activity className="h-4 w-4 text-neutral-500" strokeWidth={1.6} />
                阶段权重与得分进度
              </span>
              {session.latest_score !== null && session.latest_score !== undefined && (
                <span className="rounded-md bg-neutral-100 px-2 py-0.5 font-mono text-xs font-semibold tabular-nums text-neutral-900">
                  综合 {session.latest_score} 分
                </span>
              )}
            </div>

            <div className="space-y-2.5 rounded-xl border border-neutral-200 bg-neutral-50 p-3">
              {stages.map((st, idx) => {
                const weight = weights[st] ?? 0;
                const isFinalQa = idx === stages.length - 1;
                let earned = null;
                if (deliverables[st]?.score !== undefined) {
                  earned = deliverables[st].score;
                } else if (isFinalQa && session.qa_evaluation?.understanding_score !== undefined) {
                  earned = session.qa_evaluation.understanding_score;
                } else if (stageScores[st] !== undefined) {
                  earned = stageScores[st];
                }

                return (
                  <div key={st} className="space-y-1">
                    <div className="flex items-center justify-between">
                      <span className="text-neutral-700">
                        {idx + 1}. {st}（{weight}%）
                      </span>
                      <span
                        className={`font-mono font-medium tabular-nums ${
                          earned === null
                            ? "text-neutral-400"
                            : earned >= 75
                            ? "text-emerald-700"
                            : "text-amber-700"
                        }`}
                      >
                        {earned === null ? "待评" : `${earned} 分`}
                      </span>
                    </div>
                    <div className="h-1.5 overflow-hidden rounded-sm bg-neutral-200">
                      <div
                        className={`h-full transition-transform ${
                          earned === null
                            ? "bg-neutral-300"
                            : earned >= 75
                            ? "bg-emerald-600"
                            : "bg-amber-600"
                        }`}
                        style={{ width: `${Math.min(100, Number(earned || 0))}%` }}
                      />
                    </div>
                  </div>
                );
              })}
            </div>
          </section>

          {/* 2. Token & Budget Quota */}
          <section className="space-y-2.5">
            <div className="flex items-center justify-between font-semibold text-neutral-900">
              <span className="flex items-center gap-1.5">
                <Coins className="h-4 w-4 text-neutral-500" strokeWidth={1.6} />
                词元与预算额度
              </span>
              <span className="font-mono font-medium tabular-nums text-neutral-600">
                ¥{spentCny.toFixed(4)} / ¥{budgetCny.toFixed(2)}
              </span>
            </div>

            <div className="space-y-2.5 rounded-xl border border-neutral-200 bg-neutral-50 p-3">
              <div>
                <div className="mb-1 flex justify-between text-[11px] text-neutral-500">
                  <span>费用上限占用</span>
                  <span className="font-mono font-medium tabular-nums text-neutral-700">
                    {budgetPct}%
                  </span>
                </div>
                <div className="h-1.5 overflow-hidden rounded-sm bg-neutral-200">
                  <div
                    className={`h-full ${
                      budgetPct >= 85 ? "bg-red-600" : "bg-neutral-900"
                    }`}
                    style={{ width: `${budgetPct}%` }}
                  />
                </div>
              </div>

              <div className="grid grid-cols-2 gap-2">
                <div className="rounded-lg border border-neutral-200 bg-white p-2.5">
                  <div className="text-[11px] text-neutral-500">0 词元门禁省下</div>
                  <div className="mt-0.5 font-mono text-sm font-semibold tabular-nums text-neutral-900">
                    {telemetry.saved_gate_tokens || 0} Tok
                  </div>
                </div>
                <div className="rounded-lg border border-neutral-200 bg-white p-2.5">
                  <div className="text-[11px] text-neutral-500">累计前缀缓存命中</div>
                  <div className="mt-0.5 font-mono text-sm font-semibold tabular-nums text-neutral-900">
                    {cachePct}%
                  </div>
                </div>
                <div className="rounded-lg border border-neutral-200 bg-white p-2.5">
                  <div className="text-[11px] text-neutral-500">本轮缓存命中</div>
                  <div className="mt-0.5 font-mono text-sm font-semibold tabular-nums text-neutral-900">
                    {telemetry.latest_call?.cache_hit_tokens ?? 0} Tok
                  </div>
                </div>
                <div className="rounded-lg border border-neutral-200 bg-white p-2.5">
                  <div className="text-[11px] text-neutral-500">会话总消耗</div>
                  <div className="mt-0.5 font-mono text-sm font-semibold tabular-nums text-neutral-900">
                    {telemetry.total_tokens || 0}
                  </div>
                </div>
              </div>

              <div className="rounded-lg border border-neutral-200 bg-white px-2.5 py-2 text-[11px] text-neutral-600">
                最近调用：<span className="font-medium text-neutral-900">{telemetry.latest_call?.agent_name || "待运行"}</span>
                <div className="mt-0.5 font-mono text-neutral-400">
                  模型：{telemetry.latest_call?.model || "local-ready"}
                </div>
              </div>
            </div>
          </section>

          {/* 3. Multi-Agent Tool Trace */}
          {(review.agent_trace || []).length > 0 && (
            <section className="space-y-2">
              <div className="flex items-center justify-between font-semibold text-neutral-900">
                <span>并行取证与仲裁记录</span>
                <span className="font-mono text-[11px] text-neutral-500 tabular-nums">
                  {review.agent_trace.length} 个执行单元
                </span>
              </div>
              {review.arbitration_summary && (
                <div className="rounded-lg border border-neutral-200 bg-neutral-50 p-2.5 text-[11px] leading-relaxed text-neutral-700">
                  {renderInlineCode(review.arbitration_summary)}
                </div>
              )}
              <div className="space-y-2">
                {review.agent_trace.map((ag, idx) => (
                  <div key={idx} className="rounded-xl border border-neutral-200 bg-white p-2.5">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-medium text-neutral-900">{ag.agent_name}</span>
                      <span className="font-mono text-[11px] tabular-nums text-neutral-500">
                        {ag.latency_ms}ms
                      </span>
                    </div>
                    <div className="mt-1 flex flex-wrap gap-1">
                      {(ag.tools_called || []).map((tc, tIdx) => (
                        <span
                          key={tIdx}
                          className="rounded border border-neutral-200 bg-neutral-50 px-1.5 py-0.5 font-mono text-[10px] text-neutral-700"
                        >
                          {tc.tool}
                        </span>
                      ))}
                    </div>
                    <p className="mt-1 text-[11px] leading-relaxed text-neutral-600">
                      {renderInlineCode(ag.conclusion)}
                    </p>
                  </div>
                ))}
              </div>
            </section>
          )}
        </div>
      </aside>
    </>
  );
}
