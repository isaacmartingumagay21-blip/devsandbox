import React, { useEffect, useState } from "react";
import { ArrowRight, Download, RefreshCw } from "lucide-react";
import { api } from "../api";
import { downloadEvidence } from "../utils/evidence";

const buttonClass = "inline-flex items-center justify-center gap-1 rounded-lg bg-neutral-900 px-3 py-2 text-xs font-medium text-white hover:bg-neutral-800 disabled:opacity-50";

export default function TrainingSupport({ onStartTask, onShowToast }) {
  const [data, setData] = useState(null);
  const [catalog, setCatalog] = useState(null);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [form, setForm] = useState({ focus_skills: [], weekly_hours: 3 });
  const [answers, setAnswers] = useState({});
  const [questionIndex, setQuestionIndex] = useState(0);

  const load = async () => {
    setLoading(true); setError("");
    try {
      const result = await api.getLearningDashboard();
      setData(result);
      setForm({ focus_skills: result.profile.focus_skills, weekly_hours: result.profile.weekly_hours });
    } catch (e) { setError(e.message); }
    finally { setLoading(false); }
  };
  useEffect(() => { load(); }, []);
  const act = async (fn, message) => {
    setSaving(true);
    try { await fn(); onShowToast?.(message, "success"); await load(); }
    catch (e) { onShowToast?.(e.message, "error"); }
    finally { setSaving(false); }
  };
  const exportPacket = async (sessionId) => {
    try { await downloadEvidence(sessionId); }
    catch (e) { onShowToast?.(e.message, "error"); }
  };
  const openWarmup = async (event) => {
    if (!event.currentTarget.open || catalog) return;
    try { setCatalog(await api.getLearningCatalog()); }
    catch (e) { onShowToast?.(e.message, "error"); }
  };
  const question = catalog?.diagnostic[questionIndex];

  return <section className="rounded-xl border border-neutral-200 bg-white p-5 space-y-4">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <div><h3 className="text-sm font-semibold text-neutral-900">训练反馈与下一步</h3>
        <p className="mt-1 text-xs text-neutral-600">根据实际提交、检查结果和代码追问调整练习，直接开始实训即可。</p></div>
      <button className="inline-flex items-center gap-1 text-xs font-medium text-blue-700" disabled={loading} onClick={load}><RefreshCw className="h-3.5 w-3.5" />刷新反馈</button>
    </div>
    {error && <p role="alert" className="text-xs text-red-700">反馈暂不可用：{error}。仍可在下方选择任务开始练习。</p>}
    {!data && !error && <p className="text-xs text-neutral-500">正在读取实训记录…</p>}
    {data && <>
      {!data.portfolio.length && !data.profile.focus_skills.length && !data.profile.diagnostic?.items?.length ?
        <p className="rounded-lg bg-neutral-50 p-3 text-xs leading-relaxed text-neutral-600">尚无实训记录，直接从下方领取任务即可。完成实际提交后，这里会展示需要补强的环节和下一步练习。</p> :
      <div className="grid gap-3 md:grid-cols-2">{data.plan.slice(0, 2).map((item) => <article key={item.task_id} className="flex flex-col rounded-lg border border-neutral-200 bg-neutral-50 p-3.5">
        <h4 className="text-sm font-semibold">{item.title}</h4>
        <p className="mt-2 flex-1 text-xs leading-relaxed text-neutral-600">{item.reason}</p>
        <div className="mt-3 flex items-center justify-between gap-2"><span className="text-xs text-neutral-500">建议 {item.suggested_minutes} 分钟</span><button className={buttonClass} onClick={() => onStartTask(item.task_id)}>进入练习<ArrowRight className="h-3 w-3" /></button></div>
      </article>)}</div>}
      <details className="border-t border-neutral-200 pt-3 text-xs">
        <summary className="cursor-pointer font-medium text-neutral-700">查看能力反馈与交付证据（{data.portfolio.length} 项实训记录）</summary>
        <div className="mt-3 grid gap-2 md:grid-cols-3">{data.competencies.map((item) => <div key={item.id} className="rounded-lg border border-neutral-200 p-3">
          <div className="flex justify-between gap-2"><strong>{item.title}</strong><span className="text-blue-700">{item.state}</span></div>
          <p className="mt-1 text-neutral-600">{item.score == null ? "暂无实际证据" : `最近实训参考分 ${item.score}`}</p>
          <p className="mt-1 leading-relaxed text-neutral-500">{item.feedback}</p>
        </div>)}</div>
        <div className="mt-3 space-y-2">{data.portfolio.slice(0, 5).map((item) => <div key={item.session_id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-neutral-50 p-3">
          <div><strong>{item.task_title}</strong><p className="mt-1 text-neutral-500">第 {item.round_no} 版 · {item.sandbox_passed ? "沙箱通过" : "待修复"} · {item.quality}</p></div>
          <button className="inline-flex items-center gap-1 font-medium text-blue-700" onClick={() => exportPacket(item.session_id)}><Download className="h-3.5 w-3.5" />导出交付证据</button>
        </div>)}</div>
      </details>
      <details className="border-t border-neutral-200 pt-3 text-xs">
        <summary className="cursor-pointer text-neutral-600">调整练习重点与时间（可选）</summary>
        <form className="mt-3 space-y-3" onSubmit={(e) => { e.preventDefault(); act(() => api.saveLearningProfile(form), "训练偏好已保存"); }}>
          <div className="flex flex-wrap gap-3">{data.competencies.map((item) => <label key={item.id} className="inline-flex items-center gap-1.5"><input type="checkbox" checked={form.focus_skills.includes(item.id)} onChange={(e) => setForm({ ...form, focus_skills: e.target.checked ? [...form.focus_skills, item.id] : form.focus_skills.filter((key) => key !== item.id) })} />{item.title}</label>)}</div>
          <div className="flex flex-wrap items-center gap-3"><label className="flex items-center gap-2">每周可投入（小时）<input required className="w-20 rounded-lg border border-neutral-300 px-2 py-1" type="number" min="1" max="40" value={form.weekly_hours} onChange={(e) => setForm({ ...form, weekly_hours: Number(e.target.value) })} /></label><button className={buttonClass} disabled={saving}>保存偏好</button><button type="button" className="font-medium text-blue-700" disabled={saving} onClick={() => act(() => api.saveLearningPlan(), "练习建议与依据已归档")}>保存当前练习建议</button></div>
          {data.saved_plan && <p className="text-neutral-500">已归档练习建议；{data.saved_plan.evidence_hash === data.evidence_hash ? "依据未变化" : "实训记录已更新，可重新保存"}。</p>}
        </form>
      </details>
      <details className="border-t border-neutral-200 pt-3 text-xs" onToggle={openWarmup}>
        <summary className="cursor-pointer text-neutral-500">练习热身（可选，可跳过，不计分）</summary>
        <p className="mt-2 leading-relaxed text-neutral-500">用于回顾基础概念，答一题也可保存参考反馈。不影响任务领取、实训评分或主管验收。</p>
        {question && <div className="mt-3 space-y-3 rounded-lg bg-neutral-50 p-4">
          <h4 className="font-semibold">{question.question}</h4>
          <div className="space-y-2">{question.options.map((option) => <label key={option.id} className="flex cursor-pointer items-start gap-2 rounded-lg border border-neutral-200 bg-white p-3 leading-relaxed"><input type="radio" name={`warmup-${question.id}`} className="mt-0.5" checked={answers[question.id] === option.id} onChange={() => setAnswers({ ...answers, [question.id]: option.id })} />{option.text}</label>)}</div>
          <div className="flex flex-wrap items-center justify-between gap-2"><span className="text-neutral-500">题目 {questionIndex+1}/{catalog.diagnostic.length} · 已答 {Object.keys(answers).length} 题</span><div className="flex gap-3"><button type="button" className="font-medium text-blue-700" onClick={() => setQuestionIndex((index) => (index+1)%catalog.diagnostic.length)}>换一题 / 跳过</button><button className={buttonClass} disabled={saving || !Object.keys(answers).length} onClick={() => act(() => api.submitDiagnostic(answers), "已保存热身反馈；实训评分不受影响")}>保存已作答反馈</button></div></div>
        </div>}
        {data.profile.diagnostic?.items?.length > 0 && <div className="mt-3 space-y-1">{data.profile.diagnostic.items.map((item) => <p key={item.skill} className="leading-relaxed text-neutral-600">{item.correct ? "已回顾" : "建议复习"}：{item.feedback}</p>)}</div>}
      </details>
    </>}
  </section>;
}
