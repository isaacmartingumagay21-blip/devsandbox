import React, { useEffect, useState } from "react";
import { ArrowRight, BookOpen, Briefcase, CheckCircle2, ClipboardCheck, Download, RefreshCw, Target } from "lucide-react";
import { api } from "../api";

export async function downloadEvidence(sessionId) {
  const payload = await api.getEvidencePackage(sessionId);
  const url = URL.createObjectURL(new Blob([JSON.stringify(payload, null, 2)], { type: "application/json;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = `${sessionId}-交付证据.json`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

const buttonClass = "inline-flex items-center justify-center gap-1.5 rounded-lg bg-neutral-900 px-3.5 py-2 text-xs font-medium text-white hover:bg-neutral-800 disabled:opacity-50";
const fieldClass = "w-full rounded-lg border border-neutral-300 bg-white px-3 py-2 text-sm text-neutral-900";

export default function LearningCareerPanel({ user, isActive, onStartTask, onShowToast }) {
  const [data, setData] = useState(null);
  const [catalog, setCatalog] = useState(null);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [tab, setTab] = useState("plan");
  const [form, setForm] = useState({ target_role: "backend", weekly_hours: 3, share_with_enterprise: false });
  const [answers, setAnswers] = useState({});
  const [questionIdx, setQuestionIdx] = useState(0);
  const [job, setJob] = useState({ title: "", role_id: "backend", description: "", requirements: {} });
  const enterprise = user.role === "enterprise";

  const load = async () => {
    setLoading(true); setError("");
    try {
      if (enterprise) {
        const result = await api.getCareerEnterprise(); setData(result); setCatalog(result);
        setJob((old) => ({ ...old, requirements: Object.keys(old.requirements).length ? old.requirements : result.roles[0].requirements }));
      } else {
        const [result, cat] = await Promise.all([api.getLearningDashboard(), api.getLearningCatalog()]);
        setData(result); setCatalog(cat);
        setForm({ target_role: result.profile.target_role, weekly_hours: result.profile.weekly_hours, share_with_enterprise: result.profile.share_with_enterprise });
      }
    } catch (e) { setError(e.message); }
    finally { setLoading(false); }
  };
  useEffect(() => { if (isActive) load(); }, [isActive, user.id]);

  const action = async (fn, message) => {
    setSaving(true);
    try { await fn(); onShowToast?.(message, "success"); await load(); }
    catch (e) { onShowToast?.(e.message, "error"); }
    finally { setSaving(false); }
  };
  const exportPacket = async (sessionId) => {
    try { await downloadEvidence(sessionId); }
    catch (e) { onShowToast?.(e.message, "error"); }
  };

  if (!data) return <div className="rounded-xl border border-neutral-200 bg-white p-8 text-sm text-neutral-600">{error || "正在整理学习与岗位证据…"}{error && <button className={`${buttonClass} ml-3`} onClick={load}>重试</button>}</div>;

  if (enterprise) return <div className="space-y-5">
    <header className="flex flex-wrap items-center justify-between gap-3"><div><h2 className="text-xl font-semibold">岗位要求与人才证据</h2><p className="mt-1 text-sm text-neutral-600">发布能力要求，查看主动授权的学生实训结果，最终面试与录用由企业判断。</p></div><button className={buttonClass} onClick={load}><RefreshCw className="h-3.5 w-3.5" />刷新</button></header>
    {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
    <div className="grid gap-5 lg:grid-cols-2">
      <section className="rounded-xl border border-neutral-200 bg-white p-5 space-y-4">
        <h3 className="font-semibold">发布岗位能力要求</h3>
        <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); action(() => api.createCareerJob(job), "岗位要求已发布，学生端可查看匹配依据"); }}>
          <label className="block text-xs font-medium text-neutral-700">岗位名称<input required minLength={2} className={`${fieldClass} mt-1`} value={job.title} onChange={(e) => setJob({ ...job, title: e.target.value })} placeholder="例如：Python 后端开发实习生" /></label>
          <label className="block text-xs font-medium text-neutral-700">岗位方向<select className={`${fieldClass} mt-1`} value={job.role_id} onChange={(e) => { const role = catalog.roles.find((r) => r.id === e.target.value); setJob({ ...job, role_id: role.id, requirements: role.requirements }); }}>{catalog.roles.map((r) => <option key={r.id} value={r.id}>{r.title}</option>)}</select></label>
          <label className="block text-xs font-medium text-neutral-700">任务职责与验收要求<textarea required minLength={10} rows={3} className={`${fieldClass} mt-1`} value={job.description} onChange={(e) => setJob({ ...job, description: e.target.value })} placeholder="说明实际工作内容和需要验证的能力" /></label>
          <div className="grid gap-2 sm:grid-cols-2">{Object.entries(job.requirements).map(([key, target]) => <label key={key} className="flex items-center justify-between gap-2 rounded-lg bg-neutral-50 p-2 text-xs">{catalog.skills.find((s) => s.id === key)?.title}<input aria-label={`${key}能力阈值`} className="w-16 rounded border border-neutral-300 p-1" type="number" min="1" max="100" value={target} onChange={(e) => setJob({ ...job, requirements: { ...job.requirements, [key]: Number(e.target.value) } })} /></label>)}</div>
          <button className={buttonClass} disabled={saving}>发布岗位要求</button>
        </form>
      </section>
      <section className="rounded-xl border border-neutral-200 bg-white p-5"><h3 className="mb-3 font-semibold">已有岗位与能力模板</h3><div className="space-y-3">{data.jobs.map((j) => <div key={j.id} className="rounded-lg border border-neutral-200 p-3"><div className="flex items-center justify-between gap-2"><strong className="text-sm">{j.title}</strong><span className="rounded bg-neutral-100 px-2 py-1 text-xs">{j.source_kind === "template" ? "演示能力模板" : "平台内企业发布"}</span></div><p className="mt-1 text-xs leading-relaxed text-neutral-600">{j.description}</p></div>)}</div></section>
    </div>
    <section className="rounded-xl border border-neutral-200 bg-white p-5"><h3 className="font-semibold">已授权展示的学生（{data.candidates.length}）</h3><p className="mt-1 text-xs text-neutral-500">学生关闭授权后，不再出现在此列表。系统匹配结果不代表录用结论。</p>
      {!data.candidates.length && <p className="mt-4 rounded-lg bg-neutral-50 p-5 text-sm text-neutral-600">暂无学生授权。学生可在“成长与岗位”中选择是否展示自己的能力证据。</p>}
      <div className="mt-4 grid gap-3 md:grid-cols-2">{data.candidates.map((c) => <article key={c.user_id} className="rounded-lg border border-neutral-200 p-4"><h4 className="font-semibold">{c.display_name} <span className="text-xs font-normal text-neutral-500">目标：{c.target_role}</span></h4><div className="mt-3 flex flex-wrap gap-2">{c.competencies.map((s) => <span key={s.id} className="rounded bg-neutral-100 px-2 py-1 text-xs">{s.title}：{s.score ?? "待验证"}</span>)}</div><div className="mt-3 space-y-1 text-xs">{c.matches.filter((m) => m.source_kind === "enterprise").slice(0, 3).map((m) => <p key={m.id}>{m.title} · 符合度 {m.fit_score}% · {m.status}</p>)}</div><div className="mt-3 space-y-2">{c.portfolio.slice(0, 3).map((p) => <button key={p.session_id} className="flex items-center gap-1 text-xs font-medium text-blue-700" onClick={() => exportPacket(p.session_id)}><Download className="h-3 w-3" />{p.task_title} · {p.quality}</button>)}</div></article>)}</div>
    </section>
  </div>;

  const question = catalog.diagnostic[questionIdx];
  const completedDiagnostic = Boolean(data.profile.diagnostic?.items?.length);
  return <div className="space-y-5">
    <header className="flex flex-wrap items-center justify-between gap-3"><div><p className="text-xs font-medium text-blue-700">个性化学习 → 岗位实训 → 职业发展</p><h2 className="mt-1 text-xl font-semibold">用真实交付，连接下一份岗位</h2><p className="mt-1 text-sm text-neutral-600">选择目标、找出待验证能力，再用实训和复核补齐证据。</p></div><button className={buttonClass} onClick={load} disabled={loading}><RefreshCw className="h-3.5 w-3.5" />更新进展</button></header>
    {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
    <form onSubmit={(e) => { e.preventDefault(); action(() => api.saveLearningProfile(form), "学习目标与展示授权已保存"); }} className="rounded-xl border border-neutral-200 bg-white p-5">
      <div className="grid items-end gap-3 sm:grid-cols-[1fr_150px_auto]"><label className="text-xs font-medium text-neutral-700">目标岗位方向<select className={`${fieldClass} mt-1`} value={form.target_role} onChange={(e) => setForm({ ...form, target_role: e.target.value })}>{catalog.roles.map((r) => <option key={r.id} value={r.id}>{r.title}</option>)}</select></label><label className="text-xs font-medium text-neutral-700">每周可投入（小时）<input required className={`${fieldClass} mt-1`} type="number" min="1" max="40" value={form.weekly_hours} onChange={(e) => setForm({ ...form, weekly_hours: Number(e.target.value) })} /></label><button className={buttonClass} disabled={saving}>保存目标</button></div>
      <label className="mt-3 flex items-start gap-2 text-xs leading-relaxed text-neutral-600"><input type="checkbox" className="mt-0.5" checked={form.share_with_enterprise} onChange={(e) => setForm({ ...form, share_with_enterprise: e.target.checked })} />允许本平台企业主管查看我的能力评估和实训交付证据，用于岗位复核（默认关闭，可随时撤回，保存后生效）。</label>
    </form>
    <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">{data.roadmap.map((s, i) => <div key={s.phase} className="rounded-xl border border-neutral-200 bg-white p-4"><div className="flex items-center gap-2 text-sm font-semibold">{s.done ? <CheckCircle2 className="h-4 w-4 text-emerald-600" /> : <span className="flex h-5 w-5 items-center justify-center rounded-full bg-blue-50 text-xs text-blue-700">{i+1}</span>}{s.phase}</div><p className="mt-2 text-xs leading-relaxed text-neutral-600">{s.action}</p></div>)}</div>
    <nav className="inline-flex flex-wrap gap-1 rounded-lg bg-neutral-100 p-1">{[["plan", "我的学习计划", BookOpen], ["diagnostic", "能力起点测评", ClipboardCheck], ["matches", "岗位匹配与发展", Briefcase]].map(([key, label, Icon]) => <button key={key} onClick={() => setTab(key)} className={`inline-flex items-center gap-1.5 rounded-md px-4 py-2 text-xs font-medium ${tab === key ? "bg-white text-neutral-900 shadow-sm" : "text-neutral-600"}`}><Icon className="h-3.5 w-3.5" />{label}</button>)}</nav>
    {tab === "plan" && <>
      <section className="rounded-xl border border-neutral-200 bg-white p-5"><div className="flex flex-wrap items-center justify-between gap-2"><h3 className="font-semibold">能力证据与下一步</h3><span className="text-xs text-neutral-500">优先关注：{data.next_focus.join("、")}</span></div><div className="mt-4 grid gap-3 md:grid-cols-3">{data.competencies.map((s) => <article key={s.id} className="rounded-lg border border-neutral-200 p-3"><div className="flex justify-between gap-2 text-xs font-medium"><span>{s.title}</span><span className="text-blue-700">{s.state}</span></div><div className="mt-2 flex items-end justify-between"><strong className="text-xl tabular-nums">{s.score ?? "—"}</strong><span className="text-xs text-neutral-500">{s.target ? `目标 ${s.target}` : "扩展能力"}</span></div><div className="mt-2 h-1.5 rounded bg-neutral-100"><div className="h-1.5 rounded bg-blue-600" style={{ width: `${s.score || 0}%` }} /></div><p className="mt-2 text-xs leading-relaxed text-neutral-500">{s.evidence ? s.evidence.source.task_title : s.diagnostic_score != null ? `初测参考 ${s.diagnostic_score} 分，尚需实训验证` : "尚无证据，不按零能力评价"}</p></article>)}</div></section>
      <section className="rounded-xl border border-neutral-200 bg-white p-5"><div className="flex flex-wrap items-center justify-between gap-2"><div><h3 className="font-semibold">本周建议 · 按目标和最新证据更新</h3><p className="mt-1 text-xs text-neutral-500">建议时长供安排学习使用；保存后留下当时的计划和证据快照。</p></div><button className={buttonClass} disabled={saving} onClick={() => action(() => api.saveLearningPlan(), "本周计划与依据已归档")}>保存本周计划</button></div>{!completedDiagnostic && <button onClick={() => setTab("diagnostic")} className="mt-3 text-xs font-medium text-blue-700">先完成六题测评，帮助选择训练起点 →</button>}<div className="mt-4 grid gap-3 md:grid-cols-3">{data.plan.map((p, i) => <article key={p.task_id} className="flex flex-col rounded-lg border border-neutral-200 bg-neutral-50 p-4"><span className="text-xs font-medium text-blue-700">建议 {i+1} · {p.suggested_minutes} 分钟</span><h4 className="mt-2 text-sm font-semibold">{p.title}</h4><p className="my-3 flex-1 text-xs leading-relaxed text-neutral-600">{p.reason}</p><button className={buttonClass} onClick={() => onStartTask(p.task_id)}>进入这项实训<ArrowRight className="h-3 w-3" /></button></article>)}</div>{data.saved_plan && <p className="mt-3 text-xs text-neutral-500">最近归档：{data.saved_plan.created_at.replace("T", " ")} UTC · {data.saved_plan.evidence_hash === data.evidence_hash ? "依据未变化" : "目标或证据已更新，可重新保存"}</p>}</section>
      <section className="rounded-xl border border-neutral-200 bg-white p-5"><h3 className="font-semibold">我的交付证据</h3>{!data.portfolio.length ? <p className="mt-3 text-sm text-neutral-500">完成第一次实训提交后，这里会出现版本、检查结果与证据包。</p> : <div className="mt-3 space-y-2">{data.portfolio.map((p) => <div key={p.session_id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-neutral-200 p-3"><div><strong className="text-sm">{p.task_title}</strong><p className="mt-1 text-xs text-neutral-500">第 {p.round_no} 版 · {p.sandbox_passed ? "沙箱通过" : "待修复"} · {p.quality}{p.offline_evaluation && " · 含离线参考评价"}</p></div><button className="inline-flex items-center gap-1 text-xs font-medium text-blue-700" onClick={() => exportPacket(p.session_id)}><Download className="h-3.5 w-3.5" />导出交付证据</button></div>)}</div>}</section>
    </>}
    {tab === "diagnostic" && <section className="mx-auto max-w-3xl rounded-xl border border-neutral-200 bg-white p-6"><div className="flex justify-between text-xs text-neutral-500"><span>六题起点测评 · 用于安排学习</span><span>{Object.keys(answers).length}/6 已作答</span></div><h3 className="mt-5 text-base font-semibold">{questionIdx+1}. {question.question}</h3><div className="mt-4 space-y-3">{question.options.map((opt) => <label key={opt.id} className={`flex cursor-pointer items-start gap-3 rounded-lg border p-4 text-sm leading-relaxed ${answers[question.id] === opt.id ? "border-blue-500 bg-blue-50" : "border-neutral-200"}`}><input className="mt-1" type="radio" name={question.id} checked={answers[question.id] === opt.id} onChange={() => setAnswers({ ...answers, [question.id]: opt.id })} />{opt.text}</label>)}</div><div className="mt-5 flex justify-between gap-2"><button className={buttonClass} disabled={questionIdx === 0} onClick={() => setQuestionIdx((i) => i-1)}>上一题</button>{questionIdx < 5 ? <button className={buttonClass} onClick={() => setQuestionIdx((i) => i+1)}>下一题</button> : <button className={buttonClass} disabled={saving || Object.keys(answers).length !== 6} onClick={() => action(() => api.submitDiagnostic(answers), "测评已保存，个人训练计划已更新")}>提交测评并更新计划</button>}</div><p className="mt-4 text-xs text-neutral-500">测评不替代实际交付、独立考核或企业面试。</p>{completedDiagnostic && <div className="mt-5 space-y-2 border-t border-neutral-200 pt-4"><h4 className="text-sm font-semibold">最近一次测评反馈</h4>{data.profile.diagnostic.items.map((i) => <p key={i.skill} className="text-xs leading-relaxed text-neutral-600">{i.correct ? "✓" : "待补强"} {catalog.skills.find((s) => s.id === i.skill)?.title}：{i.feedback}</p>)}</div>}</section>}
    {tab === "matches" && <><p className="rounded-lg border border-blue-200 bg-blue-50 p-4 text-xs leading-relaxed text-blue-900">{data.method_note} 标记“能力模板”的条目是演示标准，不是真实招聘职位。</p><div className="grid gap-4 lg:grid-cols-3">{data.matches.map((m) => <article key={m.id} className="rounded-xl border border-neutral-200 bg-white p-5"><span className="rounded bg-neutral-100 px-2 py-1 text-xs text-neutral-600">{m.source_kind === "template" ? "演示能力模板" : "平台内企业发布"}</span><h3 className="mt-3 text-base font-semibold">{m.title}</h3><p className="mt-2 text-xs leading-relaxed text-neutral-600">{m.description}</p><div className="my-4 flex items-end gap-2"><strong className="text-3xl tabular-nums text-blue-700">{m.fit_score}%</strong><span className="pb-1 text-xs text-neutral-500">能力符合度</span></div><p className="text-xs">证据覆盖 {m.evidence_coverage}% · {m.status}</p><p className="mt-2 text-xs text-neutral-500">经独立考核与主管复核达到要求：{m.verified_requirements}/{m.requirement_count} 项</p><details className="mt-4 border-t border-neutral-200 pt-3 text-xs"><summary className="cursor-pointer font-medium">查看岗位要求与差距</summary><div className="mt-2 space-y-2">{m.requirements.map((r) => <p key={r.id}>{r.title}：目标 {r.target}</p>)}{m.missing_evidence.length > 0 && <p className="text-amber-700">待验证：{m.missing_evidence.join("、")}</p>}{m.gaps.map((g) => <p key={g.skill} className="text-amber-700">待补强：{g.skill} {g.score}/{g.target}</p>)}</div></details><button onClick={() => setTab("plan")} className="mt-4 inline-flex items-center gap-1 text-xs font-medium text-blue-700"><Target className="h-3.5 w-3.5" />按差距继续训练</button></article>)}</div></>}
  </div>;
}
