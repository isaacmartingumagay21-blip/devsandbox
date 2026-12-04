import React, { useEffect, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Coins, Database, RefreshCw, ShieldCheck, TrendingDown } from "lucide-react";
import { api } from "../api";

export default function RoiTelemetryView({ isActive, onShowToast }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);

  const loadData = async () => {
    setLoading(true);
    try {
      const res = await api.getRoiTelemetry();
      setData(res);
    } catch (err) {
      onShowToast?.(err.message, "error");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (isActive) {
      loadData();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isActive]);

  if (!data) {
    return (
      <div className="rounded-2xl border border-slate-200 bg-white p-8 text-center text-xs text-slate-500">
        正在加载词元经济与产教 ROI 遥测数据...
      </div>
    );
  }

  const roi = data.roi_comparison || {};
  const cachePct = Math.round((data.cumulative_cache_hit_rate || 0) * 100);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-slate-200 bg-white px-4 py-3 shadow-sm">
        <div>
          <h2 className="text-sm font-extrabold text-slate-900">
            词元经济（Token Economics）与企业带教 ROI 核算驾驶舱
          </h2>
          <p className="text-xs text-slate-500">{data.data_provenance_label}</p>
        </div>
        <button
          onClick={loadData}
          disabled={loading}
          className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
          刷新实时遥测
        </button>
      </div>

      {/* KPI Row */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
          <div className="flex items-center justify-between text-xs text-slate-500">
            <span>累计实训会话 / API 调用</span>
            <Database className="h-4 w-4 text-indigo-600" />
          </div>
          <div className="mt-2 text-2xl font-extrabold text-slate-900">
            {data.session_count} 场 / {data.api_calls_count} 次
          </div>
          <div className="mt-1 text-xs text-slate-500">
            累计消耗 {data.total_tokens} Tokens · 实付 ¥{data.total_cost_cny}
          </div>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
          <div className="flex items-center justify-between text-xs text-slate-500">
            <span>Prefix Caching 累计命中率</span>
            <TrendingDown className="h-4 w-4 text-emerald-600" />
          </div>
          <div className="mt-2 text-2xl font-extrabold text-emerald-700">{cachePct}%</div>
          <div className="mt-1 text-xs text-slate-500">
            已命中静态规范前缀 {data.cache_hit_tokens} Tokens（首次调用为 0%，多轮递增）
          </div>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
          <div className="flex items-center justify-between text-xs text-slate-500">
            <span>0 词元门禁前置拦截省下</span>
            <ShieldCheck className="h-4 w-4 text-amber-600" />
          </div>
          <div className="mt-2 text-2xl font-extrabold text-amber-700">
            {data.saved_gate_tokens} Tok
          </div>
          <div className="mt-1 text-xs text-slate-500">
            折合直接节省无效大模型费用约 ¥{data.saved_gate_cny}
          </div>
        </div>

        <div className="rounded-2xl border border-indigo-200 bg-indigo-50/60 p-4 shadow-sm">
          <div className="flex items-center justify-between text-xs text-indigo-700">
            <span>单人带教边际成本对比</span>
            <Coins className="h-4 w-4 text-indigo-600" />
          </div>
          <div className="mt-2 text-2xl font-extrabold text-indigo-900">
            ¥{roi.ai_sandbox_cny_per_intern}{" "}
            <span className="text-xs font-normal text-slate-500 line-through">
              ¥{roi.traditional_mentoring_cny_per_intern}
            </span>
          </div>
          <div className="mt-1 text-xs text-indigo-800">
            主管人工耗时从 {roi.traditional_hours_per_intern}h 压缩至{" "}
            {roi.ai_hours_per_intern}h 抽查
          </div>
        </div>
      </div>

      {/* Weakness Heatmap + Cost Architecture */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm lg:col-span-7">
          <div className="mb-3 flex items-center justify-between">
            <h3 className="text-sm font-bold text-slate-900">
              实习生高频规范短板分布（实测提交聚合）
            </h3>
            <span className="rounded bg-slate-100 px-2 py-0.5 text-[11px] text-slate-600">
              数据来源：本机 SQLite 真实提交库
            </span>
          </div>
          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.weakness_heatmap || []}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="rule_code" tick={{ fontSize: 12 }} />
                <YAxis allowDecimals={false} tick={{ fontSize: 12 }} />
                <Tooltip />
                <Bar dataKey="count" name="触发缺陷次数" fill="#4f46e5" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="space-y-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm lg:col-span-5">
          <h3 className="text-sm font-bold text-slate-900">
            三层词元降本工程架构与 OPC 账本
          </h3>
          <div className="space-y-2.5 text-xs">
            <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
              <div className="font-bold text-slate-900">
                1. 0 词元前置门禁（Zero-Token Gatekeeper）
              </div>
              <p className="mt-1 text-slate-600">
                语法错、禁用系统调用、硬编码密钥与缺省函数签名在本地 AST 秒级拦截，零词元直接打回。
              </p>
            </div>
            <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
              <div className="font-bold text-slate-900">
                2. Git Diff 切片 + 磁盘前缀缓存（Prefix Caching）
              </div>
              <p className="mt-1 text-slate-600">
                仅送审变更 Unified Diff 与显式行号；规范库从 Token 0 起严格静态固定，多轮复用缓存单价骤降。
              </p>
            </div>
            <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
              <div className="font-bold text-slate-900">
                3. 异构模型分级路由 + 预算封顶熔断
              </div>
              <p className="mt-1 text-slate-600">
                日常对话与 JSON 打标走{" "}
                <code className="rounded bg-slate-200/70 px-1 py-0.5 font-mono text-[11px] text-indigo-700">
                  deepseek-chat
                </code>
                ，深度评审与防代写追问走{" "}
                <code className="rounded bg-slate-200/70 px-1 py-0.5 font-mono text-[11px] text-indigo-700">
                  deepseek-reasoner
                </code>
                ，且支持一键切换接入“人民词元工厂”网关。
              </p>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
