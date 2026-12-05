import React from "react";
import { CheckCircle2, Download, FileCheck2 } from "lucide-react";
import { downloadEvidence } from "../utils/evidence";

export default function WorkstationFlow({ state, sessionId, onShowToast }) {
  if (!state) return null;
  const labels = { contract: "验收标准", code: "代码版本", test_run: "运行记录", technical_pass: "技术检查通过", understanding: "代码追问", supervisor_approval: "主管签批", references_resolve: "来源可解析" };
  const exportPacket = async () => {
    try { await downloadEvidence(sessionId); }
    catch (e) { onShowToast?.(e.message, "error"); }
  };
  return <section className="rounded-xl border border-neutral-200 bg-white p-4">
    <div className="mb-3 flex flex-wrap items-center justify-between gap-2"><h3 className="inline-flex items-center gap-1.5 text-sm font-semibold"><FileCheck2 className="h-4 w-4 text-blue-700" />四工位协作 · 从需求到交付证据</h3><button className="inline-flex items-center gap-1 text-xs font-medium text-blue-700" onClick={exportPacket}><Download className="h-3.5 w-3.5" />导出交付证据包</button></div>
    {state.contract.scoring_policy && <details className="mb-4 rounded-lg border border-blue-100 bg-blue-50/50 p-3 text-xs"><summary className="cursor-pointer font-medium text-blue-800">本工单评分依据：技术验证、实际报告与代码追问</summary><div className="mt-3 space-y-2 leading-6 text-neutral-700">{Object.entries(state.contract.scoring_policy).filter(([key]) => key !== "version").map(([key, value]) => <p key={key}>{value}</p>)}<p>技术验收满分不代表项目质量完美；AI改进建议单独展示，不直接计分。</p></div></details>}
    <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-4">{state.stations.map((s) => <details key={s.id} className="rounded-lg border border-neutral-200 bg-neutral-50 p-3"><summary className="cursor-pointer text-xs"><span className="font-semibold">{s.title}</span><span className="ml-2 text-neutral-500">{s.id}</span><p className="mt-1.5 font-medium text-blue-700">{s.status}</p></summary><p className="mt-2 text-xs leading-relaxed text-neutral-600">{s.actor}：{s.detail}</p></details>)}</div>
    <details className="mt-3 text-xs"><summary className="cursor-pointer text-neutral-600">查看验收标准、材料完整性与协作记录（{state.events.length} 条）</summary><div className="mt-3 space-y-3"><p className="leading-relaxed">{state.contract.goal}</p><div className="flex flex-wrap gap-2">{Object.entries(state.completeness).map(([k, ok]) => <span key={k} className={`inline-flex items-center gap-1 rounded px-2 py-1 ${ok ? "bg-emerald-50 text-emerald-800" : "bg-amber-50 text-amber-800"}`}>{ok && <CheckCircle2 className="h-3 w-3" />}{labels[k]}：{ok ? "已具备" : "待补充"}</span>)}</div><p className="text-neutral-500">测试来源：{state.test_source}；最终签批由主管完成。证据包缺项时按草稿导出。</p><div className="max-h-40 space-y-1 overflow-auto font-mono text-[11px] text-neutral-600">{state.events.map((e) => <p key={e.id}>{e.role_id} · {e.event_type} · {e.source_ref}</p>)}</div></div></details>
  </section>;
}
