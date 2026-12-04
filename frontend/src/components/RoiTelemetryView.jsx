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
      <div className="rounded-xl border border-neutral-200 bg-white p-8 text-center text-xs text-neutral-500">
        正在加载成本与提交统计数据...
      </div>
    );
  }

  const roi = data.roi_comparison || {};
  const cachePct = Math.round((data.cumulative_cache_hit_rate || 0) * 100);

  return (
    <div className="mx-auto max-w-6xl space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-neutral-200 pb-3">
        <div>
          <h2 className="text-sm font-semibold text-neutral-900">
            词元消耗与带教成本统计
          </h2>
          <p className="mt-0.5 text-xs text-neutral-500">{data.data_provenance_label}</p>
        </div>
        <button
          onClick={loadData}
          disabled={loading}
          className="inline-flex items-center gap-1.5 rounded-lg border border-neutral-200 bg-white px-3 py-1.5 text-xs font-medium text-neutral-700 transition-colors hover:bg-neutral-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} strokeWidth={1.6} />
          刷新
        </button>
      </div>

      {/* Uniform Metric Row (Numbers Only, Tabular Figures) */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-xl border border-neutral-200 bg-white p-4">
          <div className="flex items-center justify-between text-xs text-neutral-500">
            <span>实训场次与调用数</span>
            <Database className="h-4 w-4 text-neutral-400" strokeWidth={1.6} />
          </div>
          <div className="mt-2 font-mono text-2xl font-semibold tabular-nums text-neutral-900">
            {data.session_count} / {data.api_calls_count}
          </div>
          <div className="mt-1 text-xs tabular-nums text-neutral-500">
            累计 {data.total_tokens} Tokens · ¥{data.total_cost_cny}
          </div>
        </div>

        <div className="rounded-xl border border-neutral-200 bg-white p-4">
          <div className="flex items-center justify-between text-xs text-neutral-500">
            <span>前缀缓存命中率</span>
            <TrendingDown className="h-4 w-4 text-neutral-400" strokeWidth={1.6} />
          </div>
          <div className="mt-2 font-mono text-2xl font-semibold tabular-nums text-neutral-900">
            {cachePct}%
          </div>
          <div className="mt-1 text-xs tabular-nums text-neutral-500">
            命中静态前缀 {data.cache_hit_tokens} Tokens
          </div>
        </div>

        <div className="rounded-xl border border-neutral-200 bg-white p-4">
          <div className="flex items-center justify-between text-xs text-neutral-500">
            <span>0 词元门禁拦截省下</span>
            <ShieldCheck className="h-4 w-4 text-neutral-400" strokeWidth={1.6} />
          </div>
          <div className="mt-2 font-mono text-2xl font-semibold tabular-nums text-neutral-900">
            {data.saved_gate_tokens}
          </div>
          <div className="mt-1 text-xs tabular-nums text-neutral-500">
            约节省无效推理 ¥{data.saved_gate_cny}
          </div>
        </div>

        <div className="rounded-xl border border-neutral-200 bg-white p-4">
          <div className="flex items-center justify-between text-xs text-neutral-500">
            <span>单人带教边际成本对比</span>
            <Coins className="h-4 w-4 text-neutral-400" strokeWidth={1.6} />
          </div>
          <div className="mt-2 font-mono text-2xl font-semibold tabular-nums text-neutral-900">
            ¥{roi.ai_sandbox_cny_per_intern}{" "}
            <span className="text-xs font-normal text-neutral-400 line-through">
              ¥{roi.traditional_mentoring_cny_per_intern}
            </span>
          </div>
          <div className="mt-1 text-xs tabular-nums text-neutral-500">
            人工耗时 {roi.traditional_hours_per_intern}h vs {roi.ai_hours_per_intern}h 抽查
          </div>
        </div>
      </div>

      {/* Main Chart (2/3) + Architecture Summary List (1/3) */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <div className="rounded-xl border border-neutral-200 bg-white p-5 lg:col-span-8">
          <div className="mb-3 flex items-center justify-between">
            <h3 className="text-sm font-semibold text-neutral-900">
              高频缺陷规范分布
            </h3>
            <span className="text-xs text-neutral-500">
              来源：本地 SQLite 真实提交库
            </span>
          </div>
          <div className="h-72 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.weakness_heatmap || []}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e5e5e5" vertical={false} />
                <XAxis dataKey="rule_code" tick={{ fontSize: 12, fill: "#525252" }} axisLine={false} tickLine={false} />
                <YAxis allowDecimals={false} tick={{ fontSize: 12, fill: "#737373" }} axisLine={false} tickLine={false} />
                <Tooltip />
                <Bar dataKey="count" name="触发次数" fill="#171717" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="space-y-3 rounded-xl border border-neutral-200 bg-white p-5 lg:col-span-4">
          <h3 className="text-sm font-semibold text-neutral-900">
            三层词元降本机制
          </h3>
          <div className="space-y-2.5 text-xs">
            <div className="rounded-lg border border-neutral-200 bg-neutral-50 p-3">
              <div className="font-medium text-neutral-900">
                1. 0 词元前置门禁
              </div>
              <p className="mt-1 leading-relaxed text-neutral-600">
                语法错、禁用调用、硬编码密钥与缺省函数签名在本地 AST 直接拦截，零词元开销。
              </p>
            </div>
            <div className="rounded-lg border border-neutral-200 bg-neutral-50 p-3">
              <div className="font-medium text-neutral-900">
                2. Diff 切片与前缀缓存
              </div>
              <p className="mt-1 leading-relaxed text-neutral-600">
                仅送审变更 Unified Diff 与行号；规范库从 Token 0 起固定，多轮复用缓存单价骤降。
              </p>
            </div>
            <div className="rounded-lg border border-neutral-200 bg-neutral-50 p-3">
              <div className="font-medium text-neutral-900">
                3. 分级路由与预算熔断
              </div>
              <p className="mt-1 leading-relaxed text-neutral-600">
                轻量对话走{" "}
                <code className="rounded border border-neutral-200 bg-white px-1 py-0.5 font-mono text-[11px] text-neutral-900">
                  deepseek-chat
                </code>
                ，深度仲裁与追问走{" "}
                <code className="rounded border border-neutral-200 bg-white px-1 py-0.5 font-mono text-[11px] text-neutral-900">
                  deepseek-reasoner
                </code>
                ，并支持接入人民词元工厂网关。
              </p>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
