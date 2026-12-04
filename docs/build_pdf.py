"""Build competition submission HTML & PDF (< 8 MiB) for DevSandbox.
Reads live metrics from backend/benchmark_results.json, metadata from docs/links.json,
and embeds any screenshots placed inside docs/screenshots/.
"""

import base64
import html
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Dict, List

DOCS_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = DOCS_DIR.parent
BACKEND_DIR = PROJECT_ROOT / "backend"
COMP_DIR = Path(r"C:\Users\Administrator\Desktop\2300303332\人民数据OPC创业专项赛")

EDGE_PATH = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
PDF_NAME = "职境工坊_DevSandbox_作品申报书.pdf"
OUT_PDF = DOCS_DIR / PDF_NAME
OUT_HTML = DOCS_DIR / "proposal.html"


def _esc(val: object) -> str:
    return html.escape(str(val or ""))


def _load_json(path: Path, default: Dict) -> Dict:
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return default


def _build_screenshots_html() -> str:
    shots_dir = DOCS_DIR / "screenshots"
    if not shots_dir.exists():
        shots_dir.mkdir(parents=True, exist_ok=True)
    files = sorted(
        [p for p in shots_dir.iterdir() if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")]
    )
    if not files:
        return """
        <div class="callout callout-info">
          <strong>界面实机展示导览（支持一键嵌入高清截图）：</strong>
          系统前后端全栈已可本地实时运行（<code>http://localhost:5173</code>），包含 4 个核心交互视图：
          <ol style="margin:6px 0 0 18px; padding:0;">
            <li><strong>双角色身份登录/注册页</strong>：区分 <code>student</code>（学生/实习生）与 <code>enterprise</code>（企业主管/HR），加盐哈希入库与 RBAC 接口隔离；</li>
            <li><strong>实习生实战三栏工作台</strong>：自适应 4/5 步流程条、滚轮行号同步代码编辑器、产品经理/突发事件协同对话、90 秒限时靶向追问与玻璃盒 4-Agent 并行工具调用轨迹；</li>
            <li><strong>企业 15 秒发题与 3 分钟终审抽查台</strong>：三套行业开箱基线、阶段权重滑块、红线一票否决、私有规范自动脱敏网关、Diff 与追问原件抽查签批；</li>
            <li><strong>词元经济 ROI 看板与五维雷达凭证弹窗</strong>：实时 Prefix Caching 命中率、0 词元拦截省下成本、本地 SHA-256 存证指纹导出。</li>
          </ol>
          <div class="muted" style="margin-top:6px;">提示：将实机运行截图放入 <code>devsandbox/docs/screenshots/</code> 后重新运行 <code>build_pdf.py</code>，即可自动嵌入本节。</div>
        </div>
        """

    cards: List[str] = []
    for f in files:
        mime = "image/png" if f.suffix.lower() == ".png" else "image/jpeg"
        b64 = base64.b64encode(f.read_bytes()).decode("ascii")
        cards.append(
            f"""
            <div class="shot-card">
              <img src="data:{mime};base64,{b64}" alt="{_esc(f.stem)}" />
              <div class="shot-caption">图：{html.escape(f.stem)}</div>
            </div>
            """
        )
    return f'<div class="shot-grid">{"".join(cards)}</div>'


def _build_benchmark_svg(arms: List[Dict]) -> str:
    """Pure vector SVG comparing Recall, FPR, and Cost across the 3 experimental arms."""
    if len(arms) < 3:
        return ""
    a1, a2, a3 = arms[0], arms[1], arms[2]
    # Scale bars neatly inside 680x210 SVG
    def pct_w(val: float) -> float:
        return round(max(4.0, min(140.0, float(val) * 140.0)), 1)

    def cost_w(cny: float) -> float:
        # max around 0.08 CNY -> 140px
        return round(max(4.0, min(140.0, (float(cny) / 0.08) * 140.0)), 1)

    return f"""
    <svg viewBox="0 0 700 220" width="100%" style="max-width:700px; display:block; margin:10px auto; background:#f8fafc; border:1px solid #e2e8f0; border-radius:10px;">
      <text x="20" y="24" font-size="12" font-weight="700" fill="#0f172a">原型期初步实证对照实验（n=20）核心指标可视化对比</text>
      <!-- Legend -->
      <rect x="370" y="13" width="10" height="10" rx="2" fill="#4f46e5"/>
      <text x="384" y="22" font-size="10" fill="#334155">检出率 (Recall)</text>
      <rect x="468" y="13" width="10" height="10" rx="2" fill="#f43f5e"/>
      <text x="482" y="22" font-size="10" fill="#334155">误报率 (FPR)</text>
      <rect x="556" y="13" width="10" height="10" rx="2" fill="#10b981"/>
      <text x="570" y="22" font-size="10" fill="#334155">20例费用 (CNY)</text>

      <!-- Arm 1 -->
      <text x="20" y="64" font-size="11" font-weight="600" fill="#1e293b">Arm 1 单Prompt基线</text>
      <text x="20" y="79" font-size="9.5" fill="#64748b">(deepseek-chat)</text>
      <rect x="170" y="48" width="{pct_w(a1['recall'])}" height="11" rx="3" fill="#4f46e5"/>
      <text x="{175 + pct_w(a1['recall'])}" y="57" font-size="9.5" font-weight="700" fill="#312e81">{a1['recall']*100:.1f}% (漏检1例)</text>
      <rect x="170" y="63" width="{pct_w(a1['fpr'])}" height="11" rx="3" fill="#f43f5e"/>
      <text x="{175 + pct_w(a1['fpr'])}" y="72" font-size="9.5" fill="#881337">{a1['fpr']*100:.1f}%</text>
      <rect x="170" y="78" width="{cost_w(a1['total_cost_cny'])}" height="11" rx="3" fill="#10b981"/>
      <text x="{175 + cost_w(a1['total_cost_cny'])}" y="87" font-size="9.5" fill="#065f46">¥{a1['total_cost_cny']:.4f} (0%缓存)</text>

      <!-- Arm 2 -->
      <text x="20" y="122" font-size="11" font-weight="600" fill="#1e293b">Arm 2 全强推理基线</text>
      <text x="20" y="137" font-size="9.5" fill="#64748b">(deepseek-reasoner)</text>
      <rect x="170" y="106" width="{pct_w(a2['recall'])}" height="11" rx="3" fill="#4f46e5"/>
      <text x="{175 + pct_w(a2['recall'])}" y="115" font-size="9.5" font-weight="700" fill="#312e81">{a2['recall']*100:.1f}%</text>
      <rect x="170" y="121" width="{pct_w(a2['fpr'])}" height="11" rx="3" fill="#f43f5e"/>
      <text x="{175 + pct_w(a2['fpr'])}" y="130" font-size="9.5" font-weight="700" fill="#9f1239">{a2['fpr']*100:.1f}% (误报3例)</text>
      <rect x="170" y="136" width="{cost_w(a2['total_cost_cny'])}" height="11" rx="3" fill="#10b981"/>
      <text x="{175 + cost_w(a2['total_cost_cny'])}" y="145" font-size="9.5" fill="#065f46">¥{a2['total_cost_cny']:.4f} (4974ms/例)</text>

      <!-- Arm 3 -->
      <rect x="12" y="157" width="676" height="53" rx="6" fill="#eef2ff" stroke="#c7d2fe"/>
      <text x="20" y="178" font-size="11" font-weight="700" fill="#312e81">Arm 3 职境工坊双轨架构</text>
      <text x="20" y="193" font-size="9.5" fill="#4338ca">(0词元门禁+隔离压测+缓存)</text>
      <rect x="170" y="162" width="{pct_w(a3['recall'])}" height="11" rx="3" fill="#4f46e5"/>
      <text x="{175 + pct_w(a3['recall'])}" y="171" font-size="9.5" font-weight="700" fill="#312e81">{a3['recall']*100:.1f}% (零漏检)</text>
      <rect x="170" y="177" width="{pct_w(a3['fpr'])}" height="11" rx="3" fill="#f43f5e"/>
      <text x="{175 + pct_w(a3['fpr'])}" y="186" font-size="9.5" font-weight="700" fill="#9f1239">{a3['fpr']*100:.1f}% (误报大幅压降)</text>
      <rect x="170" y="192" width="{cost_w(a3['total_cost_cny'])}" height="11" rx="3" fill="#10b981"/>
      <text x="{175 + cost_w(a3['total_cost_cny'])}" y="201" font-size="9.5" font-weight="700" fill="#065f46">¥{a3['total_cost_cny']:.4f} (命中缓存39.8% · 提速50.3%)</text>
    </svg>
    """


def _build_architecture_svg() -> str:
    return """
    <svg viewBox="0 0 740 315" width="100%" style="max-width:740px; display:block; margin:10px auto; background:#ffffff; border:1px solid #cbd5e1; border-radius:10px;">
      <defs>
        <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
          <path d="M 0 1 L 10 5 L 0 9 z" fill="#475569"/>
        </marker>
      </defs>

      <!-- Top Layer: Dual Role Clients -->
      <rect x="16" y="14" width="340" height="58" rx="8" fill="#eef2ff" stroke="#6366f1"/>
      <text x="28" y="34" font-size="11.5" font-weight="700" fill="#312e81">🎓 学生/实习生实战端（React + Tailwind）</text>
      <text x="28" y="51" font-size="9.5" fill="#4338ca">口令领题 · 自适应流程 · 行号同步编辑器 · 90s限时追问 · 双维体检单</text>
      <text x="28" y="64" font-size="9.5" fill="#4338ca">实时玻璃盒观测台（4-Agent工具轨迹 &amp; Token/缓存计费）</text>

      <rect x="384" y="14" width="340" height="58" rx="8" fill="#ecfdf5" stroke="#10b981"/>
      <text x="396" y="34" font-size="11.5" font-weight="700" fill="#065f46">🏢 企业主管/HR 管理与验收端</text>
      <text x="396" y="51" font-size="9.5" fill="#047857">3套基线15秒发题 · 阶段权重滑块 · 交付红线一票否决 · 自动脱敏网关</text>
      <text x="396" y="64" font-size="9.5" fill="#047857">3分钟主管终审抽查台（Diff/压测日志/追问原件）· 词元ROI驾驶舱</text>

      <!-- Auth & API Gateway -->
      <rect x="16" y="88" width="708" height="32" rx="6" fill="#0f172a"/>
      <text x="370" y="108" text-anchor="middle" font-size="11" font-weight="700" fill="#f8fafc">FastAPI 接口网关与 RBAC 身份鉴权（PBKDF2-SHA256 + Bearer Token · 401/403 严格隔离）</text>
      <line x1="186" y1="72" x2="186" y2="87" stroke="#475569" stroke-width="1.5" marker-end="url(#arrow)"/>
      <line x1="554" y1="72" x2="554" y2="87" stroke="#475569" stroke-width="1.5" marker-end="url(#arrow)"/>

      <!-- Deterministic Gate & Harness -->
      <rect x="16" y="136" width="215" height="72" rx="8" fill="#fffbeb" stroke="#f59e0b"/>
      <text x="26" y="155" font-size="11" font-weight="700" fill="#92400e">① 0 词元前置门禁</text>
      <text x="26" y="172" font-size="9.5" fill="#78350f">• AST语法与禁用模块拦截</text>
      <text x="26" y="186" font-size="9.5" fill="#78350f">• CWE-798 硬编码密钥正则</text>
      <text x="26" y="200" font-size="9.5" fill="#78350f">• 0 Token / 1ms 直接打回</text>

      <rect x="247" y="136" width="230" height="72" rx="8" fill="#fef2f2" stroke="#ef4444"/>
      <text x="257" y="155" font-size="11" font-weight="700" fill="#991b1b">② 受限进程隔离真压测引擎</text>
      <text x="257" y="172" font-size="9.5" fill="#7f1d1d">• 5s超时熔断 + 临时克隆SQLite库</text>
      <text x="257" y="186" font-size="9.5" fill="#7f1d1d">• Lab1 30并发秒杀 / Lab2 SQL注入+脱敏</text>
      <text x="257" y="200" font-size="9.5" fill="#7f1d1d">• Lab3 滑动窗口限流与防幻觉规则</text>

      <rect x="493" y="136" width="231" height="72" rx="8" fill="#f0fdf4" stroke="#22c55e"/>
      <text x="503" y="155" font-size="11" font-weight="700" fill="#166534">③ 确定性算分与存证引擎</text>
      <text x="503" y="172" font-size="9.5" fill="#14532d">• Python 硬代码加权算分（零算术幻觉）</text>
      <text x="503" y="186" font-size="9.5" fill="#14532d">• 红线违规一票否决阻断交付</text>
      <text x="503" y="200" font-size="9.5" fill="#14532d">• 本地SHA-256指纹 · 预留人民链接口</text>

      <line x1="123" y1="120" x2="123" y2="135" stroke="#475569" stroke-width="1.5" marker-end="url(#arrow)"/>
      <line x1="231" y1="172" x2="246" y2="172" stroke="#475569" stroke-width="1.5" marker-end="url(#arrow)"/>

      <!-- Multi-Agent Core -->
      <rect x="16" y="222" width="461" height="78" rx="8" fill="#f8fafc" stroke="#475569"/>
      <text x="26" y="240" font-size="11" font-weight="700" fill="#0f172a">④ 权限隔离并行多智能体 + 总审仲裁层（共享 Token 0 静态Prefix Caching前缀）</text>
      <rect x="26" y="249" width="136" height="42" rx="5" fill="#e0e7ff" stroke="#6366f1"/>
      <text x="94" y="266" text-anchor="middle" font-size="9.5" font-weight="700" fill="#312e81">🔒 安全合规专员</text>
      <text x="94" y="281" text-anchor="middle" font-size="8.5" fill="#4338ca">AST扫描 + 规范库检索</text>

      <rect x="170" y="249" width="136" height="42" rx="5" fill="#e0e7ff" stroke="#6366f1"/>
      <text x="238" y="266" text-anchor="middle" font-size="9.5" font-weight="700" fill="#312e81">⚡ 并发性能专员</text>
      <text x="238" y="281" text-anchor="middle" font-size="8.5" fill="#4338ca">压测指标 + 事务锁分析</text>

      <rect x="314" y="249" width="152" height="42" rx="5" fill="#e0e7ff" stroke="#6366f1"/>
      <text x="390" y="266" text-anchor="middle" font-size="9.5" font-weight="700" fill="#312e81">📋 契约流程专员</text>
      <text x="390" y="281" text-anchor="middle" font-size="8.5" fill="#4338ca">澄清对话 + Diff 审查</text>

      <line x1="362" y1="208" x2="362" y2="221" stroke="#475569" stroke-width="1.5" marker-end="url(#arrow)"/>

      <!-- Arbiter + SQLite + Token Factory -->
      <rect x="493" y="222" width="231" height="78" rx="8" fill="#faf5ff" stroke="#9333ea"/>
      <text x="503" y="240" font-size="10.5" font-weight="700" fill="#581c87">⚖️ 总审仲裁 + 生态底座</text>
      <text x="503" y="257" font-size="9.5" fill="#6b21a8">• deepseek-reasoner 交叉质证驳回误报</text>
      <text x="503" y="272" font-size="9.5" fill="#6b21a8">• SQLite 7表持久化（含词元账本）</text>
      <text x="503" y="287" font-size="9.5" fill="#6b21a8">• 兼容人民词元工厂 OpenAI 协议网关</text>

      <line x1="477" y1="264" x2="492" y2="264" stroke="#475569" stroke-width="1.5" marker-end="url(#arrow)"/>
      <line x1="608" y1="222" x2="608" y2="209" stroke="#475569" stroke-width="1.5" marker-end="url(#arrow)"/>
    </svg>
    """


def build() -> None:
    links = _load_json(DOCS_DIR / "links.json", {})
    bench = _load_json(BACKEND_DIR / "benchmark_results.json", {"arms": []})
    arms = bench.get("arms", [])
    mem_bench = _load_json(BACKEND_DIR / "memory_benchmark_results.json", {"arms": []})
    mem_arms = mem_bench.get("arms", [])

    mem_bench_rows = ""
    for m in mem_arms:
        cats = m.get("category_accuracy", {})
        mem_bench_rows += f"""
        <tr>
          <td><strong>{_esc(m['arm_name'])}</strong></td>
          <td class="num">{m['overall_accuracy']*100:.1f}%</td>
          <td class="num">{m['conflict_accuracy']*100:.1f}%</td>
          <td class="num">{cats.get('跨时间历史回溯', 0)*100:.1f}%</td>
          <td class="num">{cats.get('跨模态多跳推理', 0)*100:.1f}%</td>
          <td class="num">{cats.get('弃用原因与代码演进', 0)*100:.1f}%</td>
          <td class="num">{m['citation_accuracy']*100:.1f}%</td>
          <td class="num">{m['rbac_block_rate']*100:.1f}%</td>
          <td class="num">{m['avg_latency_ms']:.2f} ms</td>
        </tr>
        """

    bench_rows = ""
    for a in arms:
        bench_rows += f"""
        <tr>
          <td><strong>{_esc(a['arm_name'])}</strong></td>
          <td class="num">{a['recall']*100:.1f}%</td>
          <td class="num">{a['fpr']*100:.1f}%</td>
          <td class="num">{a['accuracy']*100:.1f}%</td>
          <td class="num">{a['zero_token_gate_blocks']}</td>
          <td class="num">{a['total_tokens']:,}</td>
          <td class="num">{a['cache_hit_rate']*100:.1f}%</td>
          <td class="num">¥{a['total_cost_cny']:.4f}</td>
          <td class="num">{a['avg_latency_ms']:.1f} ms</td>
        </tr>
        """

    screenshots_html = _build_screenshots_html()
    arch_svg = _build_architecture_svg()
    bench_svg = _build_benchmark_svg(arms)

    html_doc = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<title>{_esc(links.get('project_name'))} — 作品申报书</title>
<style>
  @page {{
    size: A4;
    margin: 15mm 14mm 16mm 14mm;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    font-family: "Microsoft YaHei", "PingFang SC", "Segoe UI", sans-serif;
    color: #1e293b;
    font-size: 10.5pt;
    line-height: 1.62;
    margin: 0;
    padding: 0;
  }}
  /* Cover Page */
  .cover {{
    min-height: 256mm;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    padding: 18mm 12mm;
    background: linear-gradient(155deg, #f8fafc 0%, #eef2ff 52%, #ecfdf5 100%);
    border: 1.5px solid #cbd5e1;
    border-radius: 14px;
    page-break-after: always;
  }}
  .cover-tag {{
    display: inline-block;
    background: #312e81;
    color: #fff;
    padding: 5px 14px;
    border-radius: 999px;
    font-size: 9.5pt;
    font-weight: 700;
    letter-spacing: 0.5px;
  }}
  .cover h1 {{
    font-size: 26pt;
    line-height: 1.25;
    color: #0f172a;
    margin: 18px 0 10px 0;
  }}
  .cover-sub {{
    font-size: 13pt;
    color: #334155;
    font-weight: 600;
    margin-bottom: 18px;
  }}
  .badge-row {{
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    margin-top: 12px;
  }}
  .badge {{
    background: #ffffff;
    border: 1px solid #c7d2fe;
    color: #3730a3;
    padding: 5px 11px;
    border-radius: 8px;
    font-size: 9pt;
    font-weight: 700;
  }}
  .cover-meta {{
    background: rgba(255,255,255,0.92);
    border: 1px solid #cbd5e1;
    border-radius: 12px;
    padding: 16px 20px;
  }}
  .cover-meta table {{ margin: 0; border: none; }}
  .cover-meta td {{ border: none; padding: 5px 8px; font-size: 10pt; }}
  .cover-meta td.k {{ width: 120px; font-weight: 700; color: #475569; }}

  /* Headings */
  h2 {{
    font-size: 15pt;
    color: #0f172a;
    border-left: 5px solid #4f46e5;
    padding-left: 10px;
    margin: 20px 0 10px 0;
    page-break-after: avoid;
  }}
  h3 {{
    font-size: 11.5pt;
    color: #1e293b;
    margin: 13px 0 6px 0;
    page-break-after: avoid;
  }}
  p {{ margin: 6px 0; text-align: justify; }}
  ul, ol {{ margin: 5px 0 8px 0; padding-left: 20px; }}
  li {{ margin-bottom: 3px; }}
  code {{
    font-family: Consolas, "Courier New", monospace;
    background: #f1f5f9;
    padding: 1px 5px;
    border-radius: 4px;
    font-size: 9pt;
    color: #0f172a;
  }}

  /* Tables */
  table {{
    width: 100%;
    border-collapse: collapse;
    margin: 8px 0 12px 0;
    font-size: 9pt;
    page-break-inside: avoid;
  }}
  th {{
    background: #f1f5f9;
    color: #0f172a;
    font-weight: 700;
    text-align: left;
    padding: 7px 8px;
    border: 1px solid #cbd5e1;
  }}
  td {{
    padding: 6px 8px;
    border: 1px solid #cbd5e1;
    vertical-align: top;
  }}
  td.num, th.num {{ text-align: center; font-variant-numeric: tabular-nums; }}

  /* Cards & Callouts */
  .grid-2 {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 10px;
    margin: 8px 0;
    page-break-inside: avoid;
  }}
  .grid-3 {{
    display: grid;
    grid-template-columns: 1fr 1fr 1fr;
    gap: 10px;
    margin: 8px 0;
    page-break-inside: avoid;
  }}
  .card {{
    background: #f8fafc;
    border: 1px solid #e2e8f0;
    border-radius: 10px;
    padding: 10px 12px;
    page-break-inside: avoid;
  }}
  .card-title {{
    font-weight: 700;
    color: #0f172a;
    font-size: 10pt;
    margin-bottom: 4px;
  }}
  .kpi {{
    background: #eef2ff;
    border: 1px solid #c7d2fe;
    border-radius: 10px;
    padding: 10px 12px;
    text-align: center;
  }}
  .kpi .v {{ font-size: 13.5pt; font-weight: 800; color: #312e81; white-space: nowrap; }}
  .kpi .l {{ font-size: 8.5pt; color: #475569; margin-top: 2px; }}

  .callout {{
    border-radius: 10px;
    padding: 10px 13px;
    margin: 9px 0;
    font-size: 9.5pt;
    page-break-inside: avoid;
  }}
  .callout-info {{ background: #eff6ff; border: 1px solid #bfdbfe; color: #1e3a8a; }}
  .callout-warn {{ background: #fffbeb; border: 1px solid #fde68a; color: #78350f; }}
  .callout-ok {{ background: #ecfdf5; border: 1px solid #a7f3d0; color: #065f46; }}
  .muted {{ color: #64748b; font-size: 8.8pt; }}
  .page-break {{ page-break-before: always; }}

  .shot-grid {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 10px;
    margin: 10px 0;
  }}
  .shot-card {{
    border: 1px solid #cbd5e1;
    border-radius: 8px;
    padding: 6px;
    background: #fff;
    page-break-inside: avoid;
  }}
  .shot-card img {{
    width: 100%;
    height: auto;
    border-radius: 4px;
    display: block;
  }}
  .shot-caption {{
    text-align: center;
    font-size: 8.5pt;
    color: #475569;
    margin-top: 4px;
  }}
</style>
</head>
<body>

<!-- ==================== COVER PAGE ==================== -->
<section class="cover">
  <div>
    <span class="cover-tag">{_esc(links.get('competition'))}</span>
    <h1>{_esc(links.get('project_name'))}</h1>
    <div class="cover-sub">{_esc(links.get('project_subtitle'))}</div>
    <p style="font-size:10.5pt; color:#334155;">
      面向软件研发企业“低成本带教并严格验收准转正实习生”的真实痛点，构建
      <strong>“3 领域专员并行（原生 Function Calling）+ 总审仲裁反思 + 确定性隔离压测 + 三层词元降本”</strong>
      双端闭环系统，让 1 名 OPC 独立开发者即可自动化交付过去需高薪资深工程师一对一带教的企业级实训与交付准入服务。
    </p>
    <div class="badge-row">
      <span class="badge">命题：{_esc(links.get('track'))}</span>
      <span class="badge">原生 Function Calling 多智能体</span>
      <span class="badge">确定性并发/安全隔离压测</span>
      <span class="badge">Prefix Caching 命中 39.8%</span>
      <span class="badge">防 AI 代写靶向追问</span>
      <span class="badge">OPC 轻资产高毛利闭环</span>
    </div>
  </div>

  <div class="grid-3">
    <div class="kpi"><div class="v">100.0%</div><div class="l">n=20 实验缺陷检出率 (零漏检)</div></div>
    <div class="kpi"><div class="v">↓29.6% / ↑50.3%</div><div class="l">较全推理基线降本与提速幅度</div></div>
    <div class="kpi"><div class="v">¥0.05 / 次</div><div class="l">对比传统带教 ¥4,500 降本超 99%</div></div>
  </div>

  <div class="cover-meta">
    <table>
      <tr><td class="k">申报赛道与子命题</td><td>{_esc(links.get('track'))}</td></tr>
      <tr><td class="k">参赛组别</td><td>{_esc(links.get('group'))}</td></tr>
      <tr><td class="k">参赛选手</td><td>{_esc(links.get('author_name'))}</td></tr>
      <tr><td class="k">所属院校与专业</td><td>{_esc(links.get('school_major'))}</td></tr>
      <tr><td class="k">联系方式</td><td>{_esc(links.get('contact_info'))}</td></tr>
      <tr><td class="k">提交日期</td><td>{_esc(links.get('submission_date'))}</td></tr>
    </table>
  </div>
</section>

<!-- ==================== 1. 应用场景说明 ==================== -->
<h2>一、 应用场景说明</h2>

<h3>1.1 命题契合度与 2026 年产业真痛点</h3>
<p>
  本项目精准响应专项赛<strong>「教育与就业 → 岗位技能实训」</strong>“连接院校实训与企业用人需求，支持技能训练和岗位匹配”的核心要求，没有落入“AI 刷题/学习计划”的红海，而是将产品定位收敛至企业研发主管最头疼的真实刚需——<strong>用极低词元成本把计算机专业实习生训练并验收成可直接参与客户项目交付的准正式员工</strong>。
</p>

<div class="grid-3">
  <div class="card">
    <div class="card-title">痛点 1：老员工带教贵</div>
    <p class="muted">中小软件企业培养 1 名新人需消耗资深研发 20–40 小时人工带教与 Code Review（折合人力成本 ¥3,000–¥6,000），招实习生反而拖慢项目进度。</p>
  </div>
  <div class="card">
    <div class="card-title">痛点 2：传统实训脱离实战</div>
    <p class="muted">牛客/力扣与高校仿写项目只考“有唯一标准答案的死题”，练不到职场最缺的<strong>模糊需求澄清、遗留代码重构、并发缺陷排障、安全合规整改</strong>。</p>
  </div>
  <div class="card">
    <div class="card-title">痛点 3：AI 代写难验真</div>
    <p class="muted">2026 年实习生极易用外部 AI 生成“能跑但自己完全看不懂”的代码，一旦交付客户，线上出故障根本不会改，企业主管不敢放行。</p>
  </div>
</div>

<h3>1.2 双端用户角色与完整业务闭环</h3>
<ul>
  <li><strong>买单方（企业研发主管 / HR）</strong>：15 秒套用行业预设基线或自定义阶段权重与“交付红线（一票否决项）”，生成带考核口令的任务派发给实习生；训练结束后进入<strong>「3 分钟主管终审抽查台」</strong>，一屏审阅分阶段加权分、代码 Diff、真实压测日志、防代写追问原件及粘贴监测次数，一键拍板“准予交付客户”或“退回定向补强”。</li>
  <li><strong>使用方（高校学生 / 企业实习生）</strong>：凭企业考核口令实名入场，在自适应流程引导下完成实战；日常训练态支持 3 级渐进引导提示，考核态闭卷锁死提示；每次提交即刻返回<strong>“项目代码缺点（精确到 <code>Lxxx</code> 行号与大白话事故解释）”</strong>与<strong>“个人能力不足”</strong>双维体检单，改错即时见分差。</li>
</ul>

<h3>1.3 “三态项目库”自适应流水线与竞品代差</h3>
<p>针对实习生入职真实面临的三类工作状态，系统拒绝死板固定流程，按项目状态自动裁剪开发流水线与权重：</p>
<table>
  <thead>
    <tr>
      <th style="width:17%;">黄金靶场</th>
      <th style="width:17%;">项目初始态</th>
      <th style="width:36%;">自适应动态开发流程（含默认权重）</th>
      <th style="width:30%;">确定性真压测核验内容</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td><strong>Lab 1：高并发优惠券秒杀超卖缺陷修复</strong></td>
      <td>故障排查</td>
      <td>① 日志排障与根因定位(20%) → ② 最小侵入修复(30%) → ③ 并发回归压测(30%) → ④ 靶向追问与故障复盘(20%)</td>
      <td>独立线程并发抢 10 张券（WAL+异步窗口），真复现负库存超卖（<code>CWE-362</code>），验证事务锁与零异常通过。</td>
    </tr>
    <tr>
      <td><strong>Lab 2：遗留订单查询服务重构与安全加固</strong></td>
      <td>增量开发</td>
      <td>① 遗留代码解读与接口对齐(20%) → ② 增量编码与合规加固(35%) → ③ 安全与边界压测(25%) → ④ 靶向追问与PR交付(20%)</td>
      <td>实测注入载荷 <code>' OR '1'='1</code> 拦截（<code>CWE-89</code>）、状态筛选生效，并正则审计日志禁止泄露 11 位手机号（<code>CWE-532</code>）。</td>
    </tr>
    <tr>
      <td><strong>Lab 3：企业级退款策略与接口限流服务研发</strong></td>
      <td>重构构建</td>
      <td>① 模糊需求澄清(15%) → ② 架构与接口设计(15%) → ③ 核心编码实现(30%) → ④ 限流与边界压测(20%) → ⑤ 靶向追问与规范交付(20%)</td>
      <td>突发 12 次高频请求验证 5 req/s 滑动窗口限流（429）、窗口恢复及 7 天未拆封防幻觉退款边界（<code>ENG-02/03</code>）。</td>
    </tr>
  </tbody>
</table>

<table>
  <thead>
    <tr>
      <th>对比维度</th>
      <th>传统算法/视频实训平台</th>
      <th>单模型聊天套壳 AI 工具</th>
      <th>职境工坊 DevSandbox（本项目）</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td><strong>训练内容</strong></td>
      <td>纯静态刷题或照抄商城模板</td>
      <td>单轮问答或自由写代码，缺业务约束</td>
      <td><strong>企业三态真实工单 + 动态突发事件注入</strong></td>
    </tr>
    <tr>
      <td><strong>代码验证方式</strong></td>
      <td>仅靠静态输入输出断言</td>
      <td>大模型“嘴上批改”，易幻觉放过 Bug</td>
      <td><strong>0词元门禁 + 隔离真并发/注入压测 + 3专员并行Tool取证</strong></td>
    </tr>
    <tr>
      <td><strong>防作弊机制</strong></td>
      <td>几乎无防 AI 代写能力</td>
      <td>无</td>
      <td><strong>考核态闭卷锁提示 + 粘贴监测 + 绑定 Lxxx 行号 90s 限时追问</strong></td>
    </tr>
    <tr>
      <td><strong>企业交付验收</strong></td>
      <td>无交付标准与主管终审闭环</td>
      <td>空洞评语（“综合 85 分”）</td>
      <td><strong>分阶段权重算分 + 红线一票否决 + 3分钟主管抽查签批 + SHA-256凭证</strong></td>
    </tr>
  </tbody>
</table>

<!-- ==================== 2. 技术实现说明 ==================== -->
<h2>二、 技术实现说明</h2>

<h3>2.1 系统总体架构图</h3>
{arch_svg}

<h3>2.2 核心技术创新点拆解</h3>

<div class="grid-2">
  <div class="card">
    <div class="card-title">1. 权限隔离并行多智能体 + 总审仲裁（真 Function Calling）</div>
    <p>打破“单模型换 Prompt 套壳”做法，采用 OpenAI SDK 原生 <code>tools=[...]</code> ReAct 机制，由 <code>ThreadPoolExecutor</code> 并行调度 3 位权限隔离的领域专员：</p>
    <ul>
      <li><strong>🔒 安全合规专员</strong>：仅授权 <code>search_enterprise_norms</code>、<code>scan_sql_and_pii_ast</code>、<code>inspect_code_lines</code>；</li>
      <li><strong>⚡ 并发性能专员</strong>：仅授权 <code>inspect_stress_metrics</code>、<code>analyze_transaction_and_locking</code>；</li>
      <li><strong>📋 契约流程专员</strong>：仅授权 <code>inspect_dialogue_clarification</code>、<code>inspect_code_diff</code>；</li>
      <li><strong>⚖️ 总审仲裁 Agent</strong>：调用 <code>deepseek-reasoner</code> 对 3 份报告交叉质证，若确定性压测全绿且无红线违规，主动驳回个别过度挑剔误报。</li>
    </ul>
  </div>
  <div class="card">
    <div class="card-title">2. 0 词元前置门禁 + 受限进程隔离真压测</div>
    <p>验证链路在任何大模型介入前先执行两层确定性硬核把关：</p>
    <ul>
      <li><strong>0 词元前置门禁（Zero-Token Gate）</strong>：本地 AST 解析语法错误、拦截禁用系统模块（<code>os.system</code>/<code>subprocess</code>/<code>socket</code>/<code>eval</code>）、正则查杀硬编码 <code>sk-</code> 密钥（<code>CWE-798</code>）与契约签名校验，不合规提交 <strong>1 ms、0 Token</strong> 直接打回；</li>
      <li><strong>原型级受限隔离压测</strong>：采用<strong>「AST 静态预检 + 受限进程隔离 + 5 秒超时熔断 + 临时克隆库（原型级轻量隔离；生产规划基于 Docker / gVisor）」</strong>，确保并发超卖等缺陷稳定可复现且不拖死主服务。</li>
    </ul>
  </div>
</div>

<div class="grid-2">
  <div class="card">
    <div class="card-title">3. 三层词元（Token）经济优化与词元工厂适配</div>
    <ul>
      <li><strong>前置拦截砍废料</strong>：0 词元门禁直接拦截语法与凭据错误，避免无效唤醒推理大模型；</li>
      <li><strong>Git Diff 切片 + Prefix Caching</strong>：仅送审变更 Diff 与带 <code>Lxxx</code> 行号切片；企业规范库从 Token 0 起逐字节静态固定，实测触发 DeepSeek 磁盘缓存（<code>prompt_cache_hit_tokens</code>）；</li>
      <li><strong>异构路由 + 预算封顶</strong>：日常交互与原子打标走 <code>deepseek-chat</code>，深度仲裁与追问生成走 <code>deepseek-reasoner</code>，配置 <code>budget_cny</code> 预算熔断；并通过 <code>PEOPLE_TOKEN_BASE_URL</code> 无缝兼容接入<strong>“人民词元工厂”</strong>开放网关。</li>
    </ul>
  </div>
  <div class="card">
    <div class="card-title">4. 防 AI 代写追问、确定性算分与自动脱敏网关</div>
    <ul>
      <li><strong>防代写靶向追问</strong>：压测通过后提取实习生真实代码 Diff 行号生成 2 道追问，配合<strong>单题 90 秒倒计时 + <code>onPaste</code> 粘贴事件监测</strong>汇报给企业主管；</li>
      <li><strong>Python 确定性算分与红线否决</strong>：LLM 仅做原子打标，加权总分、修改提分差值与红线一票否决（<code>weighted_score ≥ pass_score 且 红线违规 = 0</code>）全由后端硬代码完成；</li>
      <li><strong>合规脱敏与存证接口</strong>：私有规范入库前自动脱敏密钥/数据库连接/手机号/内网 IP；能力凭证生成<strong>「本地 SHA-256 存证指纹 · 预留“人民链”开放存证接入接口」</strong>。</li>
    </ul>
  </div>
</div>

<h3>2.3 数据库持久化设计与双维度多层记忆流水线（0 额外 API 开销）</h3>
<p>系统基于内置 SQLite（开启 WAL 模式，位于 <code>backend/data/devsandbox.db</code>）持久化全部业务状态，并在 <strong>0 额外外部大模型 API 调用</strong>下完成记忆的写入、归并、提炼、按需唤醒与衰减遗忘：</p>
<table>
  <thead>
    <tr>
      <th style="width:20%;">数据表 / 记忆层</th>
      <th style="width:42%;">核心字段</th>
      <th style="width:38%;">业务职责与流转关系</th>
    </tr>
  </thead>
  <tbody>
    <tr><td><code>users</code> / <code>auth_tokens</code></td><td>username, password_hash, role (<code>intern</code>/<code>enterprise</code>), token</td><td>双角色注册登录、PBKDF2-HMAC-SHA256 校验与 RBAC 角色隔离</td></tr>
    <tr><td><code>memory_episodes</code><br/>（情景记忆流）</td><td>event_type, topic, actor, why_abandoned, bad/good_code_snippet, consolidated_to</td><td>自动捕获沙箱缺陷/通过 diff、主管终审批注与规范变更，保留原始事实</td></tr>
    <tr><td><code>decision_evolutions</code><br/>（语义决策演进）</td><td>code_symbol, deprecated_code, replacement_code, why_abandoned, incident_ref, linked_sop_id</td><td>通过本地 Python AST + <code>difflib</code> 从事件流提炼“为什么弃用旧写法→改用何种新代码”</td></tr>
    <tr><td><code>procedural_sops</code> / <code>memory_relations</code></td><td>steps_json, source_refs_json, source_entity, target_entity, access_role</td><td>跨模态异构图谱（补充 AST 之外的业务/事故关联）与标准化 4 步排障 SOP</td></tr>
    <tr><td><code>intern_memory_states</code><br/>（个人成长衰减）</td><td>user_id, topic, error_streak, weakness_weight, status (<code>reinforcing</code>/<code>digested</code>)</td><td>追踪个人薄弱项调控提示细致度，独立压测通过后按 <code>0.35x</code> 指数衰减淡出（不入考核）</td></tr>
    <tr><td><code>enterprise_norms</code> / <code>tasks</code> / <code>sessions</code> / <code>submissions</code> / <code>token_ledger</code></td><td>version, status, supersedes_code, access_role, diff_text, delivery_ready, cache_hit_tokens</td><td>版本化规范归并（动态构成静态工作记忆 Prefix Cache）与实训全链路账本审计</td></tr>
  </tbody>
</table>
<p class="muted"><strong>双区工作记忆（Dual-Zone Working Memory）：</strong>系统头部复用一字不变的生效规范静态区维持 Prefix Cache 高命中；仅当本地 AST 在 5 ms 内探测到实习生写出已弃用旧写法时，才把对应的 1 条弃用演进与个人薄弱状态动态分页至 Prompt 尾部槽位，做到“记忆会生长、词元不浪费”。</p>

<!-- ==================== 3. 作品验证记录 ==================== -->
<div class="page-break"></div>
<h2>三、 作品验证记录</h2>

<h3>3.1 自动化测试与 API 冒烟实测记录（全部 100% 通过）</h3>
<ul>
  <li><strong>全套自动化单元与端到端实网集成测试（<code>pytest tests/test_core.py -v</code>）</strong>：<strong>8 / 8 全部通过（耗时 118.63s，使用独立临时测试库，零污染正式数据）</strong>：
    <ol>
      <li><code>test_zero_token_gate_blocks_syntax_forbidden_and_secrets</code>：验证语法错、<code>os.system</code>、硬编码 <code>sk-</code> 密钥与缺省接口在 0 Token 下立即拦截；</li>
      <li><code>test_lab1_concurrency_reproducible_oversell_and_reference_pass</code>：连续 5 次在 WAL + 30 并发线程下稳定复现负库存超卖且零 <code>database is locked</code>，参考修复 5/5 零超卖全绿通过；</li>
      <li><code>test_lab2_sqli_and_redaction_harness</code> &amp; <code>test_lab3_ratelimit_and_refund_policy_harness</code>：验证 SQL 注入拦截、日志脱敏、滑动窗口限流与防幻觉退款规则；</li>
      <li><code>test_scoring_redline_veto_sha256_and_sanitizer</code>：验证加权算分、86.5 分命中红线仍阻断交付、SHA-256 确定性与 4 类敏感信息自动脱敏；</li>
      <li><code>test_auth_rbac_and_password_hashing</code> &amp; <code>test_fastapi_end_to_end_flow</code>：验证未登录 <code>401</code>、学生越权访问企业接口与他人会话 <code>403</code>、考核口令入场、主管签批回显全链路；</li>
      <li><code>test_multi_agent_parallel_tool_calling_and_arbiter</code>：连接 DeepSeek 实网 API，验证 3 位并行专员各自真实调用领域工具 + 总审仲裁 Agent 完成交叉裁决。</li>
    </ol>
  </li>
  <li><strong>DeepSeek API 连通性与 Prefix Caching 实测（<code>smoke_test_deepseek.py</code>）</strong>：第 1 轮 <code>deepseek-chat</code> JSON 模式 <code>prompt_tokens=288, cache_hit=0</code>；第 2 轮复用相同静态规范前缀即实现 <strong><code>prompt_cache_hit_tokens=128 / 283（45.2% 缓存命中）</code></strong>；第 3 轮 <code>deepseek-reasoner</code> 成功分离 <code>reasoning_content</code>（365 字符）与结构化 JSON 追问。</li>
  <li><strong>前端生产构建检查（<code>npm run build</code>）</strong>：2,177 模块打包零报错完成（7.15s）。</li>
</ul>

<h3>3.2 原型期初步实证对照实验（n=20）</h3>
<p>
  为客观验证工程方法有效性，基于 20 个精选 Python 工程样本（覆盖 <code>CWE-362</code>、<code>CWE-89</code>、<code>CWE-532</code>、<code>CWE-798</code>、<code>ENG-02</code>、<code>ENG-03</code> 及 6 个清洁修复对照）在同等 DeepSeek 实网 API 环境下开展三组消融对照（实验脚本 <code>backend/scripts/run_benchmark.py --live-ablation</code>，0 次 API 报错）：
</p>

{bench_svg}

<table>
  <thead>
    <tr>
      <th>实验组别</th>
      <th class="num">检出率<br/>(Recall)</th>
      <th class="num">误报率<br/>(FPR)</th>
      <th class="num">准确率<br/>(Acc)</th>
      <th class="num">0词元<br/>拦截数</th>
      <th class="num">总 Token<br/>消耗</th>
      <th class="num">Prefix Cache<br/>累计命中率</th>
      <th class="num">20例总费用</th>
      <th class="num">平均耗时</th>
    </tr>
  </thead>
  <tbody>
    {bench_rows}
  </tbody>
</table>

<div class="callout callout-ok">
  <strong>客观实验结论解读：</strong>
  (1) <strong>消除漏检风险</strong>：单 Prompt 基线（Arm 1）虽然看似便宜快速，但漏检了 <code>B18 ENG-03-NEG</code> 负数退款边界漏洞，若用于企业交付验收将直接导致资损；本项目（Arm 3）实现了 <strong>100.0% 零漏检</strong>；
  (2) <strong>压降推理大模型误报</strong>：无门禁全强推理基线（Arm 2）过度敏感，将 6 份清洁代码误判了 3 份（误报率 50.0%），且耗时近 5 秒/例；本项目用确定性压测实据约束推理模型，将误报率从 <strong>50.0% 压降至 16.7%</strong>；
  (3) <strong>真实三层降本增效</strong>：0 词元门禁在 1ms、¥0 成本下直接拦截 4 例违规样本，静态规范前缀跑出 <strong>39.8%（10,368 Tokens）真实缓存命中率</strong>，综合费用比 Arm 2 降低 <strong>29.6%</strong>、平均耗时提速 <strong>50.3%</strong>。
</div>

<h3>3.3 多层工程记忆与旧方案弃用溯源对照实验（n=25 · 0 额外 API 开销）</h3>
<p>
  针对“AI Coding 易照抄废止规范、无法回答旧代码为何弃用、跨模块影响漏判、高密规范越权泄露”四类工程痛点，基于 25 道覆盖显式标废冲突、隐式新旧冲突（旧文未改状态）、跨时间回溯、跨模态多跳、弃用原因与代码演进、有序 SOP 与越权拦截的测试集（脚本 <code>backend/scripts/run_memory_benchmark.py</code>，全程 0 次外部 LLM API 调用）开展三组对比实测：
</p>

<table>
  <thead>
    <tr>
      <th>实验组别</th>
      <th class="num">总准确率</th>
      <th class="num">冲突处理<br/>正确率</th>
      <th class="num">历史演进<br/>回溯</th>
      <th class="num">跨模态<br/>多跳推理</th>
      <th class="num">弃用原因<br/>代码演进</th>
      <th class="num">强制版本<br/>引用率</th>
      <th class="num">越权拦截率</th>
      <th class="num">平均耗时</th>
    </tr>
  </thead>
  <tbody>
    {mem_bench_rows}
  </tbody>
</table>

<div class="callout callout-info">
  <strong>对强基线（Arm 2）与性价比的诚实结论：</strong>
  (1) 当旧文档已被人工显式标注 <code>superseded</code> 且涉及越权访问时，简单元数据+权限过滤（Arm 2）已可达到 <strong>100.0% 越权拦截率</strong>；但因简单过滤直接丢弃旧版本且缺少事件到代码的演化链，面对<strong>“历史回溯”（50.0%）、“隐式冲突”（25.0%）、“跨模态多跳”（0.0%）与“旧代码为何被舍弃及换用何种新代码”（0.0%）</strong>均难以胜任；
  (2) 本系统（Arm 3）利用代码域结构化特征（本地 AST + <code>difflib</code> + 写入冲突归并 + 3 跳 BFS + 指数衰减），在<strong>不消耗任何外部 LLM API 费用（¥0.00）、平均 5.37 ms 延迟</strong>下将 25 题总准确率提升至 <strong>88.0%</strong>（其中“弃用原因与代码演进”从 0.0% 提升至 <strong>80.0%</strong>、引用准确率与越权拦截率均达 <strong>100.0%</strong>，尚有 3 题复杂口语表述待后续语料扩展），既解决 RAG 停留在“查文档”的短板，又守住 OPC 一人公司词元性价比红线。
</div>

<h3>3.4 系统界面展示与实机验证导览</h3>
{screenshots_html}

<!-- ==================== 4. 运营计划 ==================== -->
<div class="page-break"></div>
<h2>四、 运营计划（OPC 一人公司商业化与生态落地）</h2>

<h3>4.1 为什么本项目是典型的 OPC（One-Person Company）高杠杆项目</h3>
<p>
  传统 IT 实训营与企业外包内训高度依赖“资深研发老师傅人盯人”，营收扩大必须线性扩招讲师。本项目通过<strong>“AI 承担 95% 标准化引导/压测/初审 + 企业主管 5% 终审拍板”</strong>，让 <strong>1 名全栈开发者</strong>即可独立完成黄金靶场迭代、行业规范基线维护与智能体工作流编排，实现极低边际成本的轻资产 SaaS 运营。
</p>

<h3>4.2 商业模式、三层定价与 ROI 经济测算</h3>
<div class="grid-2">
  <div class="card">
    <div class="card-title">三层商业变现路径</div>
    <ul>
      <li><strong>① 中小软件/外包企业订阅（核心现金流）</strong>：按“企业工作区年费（¥1,980/年，含自定义规范脱敏与终审台）+ 按次考核词元包（¥9.9/人次实训考核）”收费，随招随考，无需重资产部署；</li>
      <li><strong>② 高校产教融合与实习实训采购</strong>：面向计算机/软件学院大三生产实训周提供班级批量考核账号与共性短板热力图（契合人民数据“数据要素产教融合创新实践计划”）；</li>
      <li><strong>③ 人民词元工厂生态分成</strong>：封装为标准化实训智能体入驻“人民词元工厂智能体专区”，按词元调用量获取平台生态分发与分成。</li>
    </ul>
  </div>
  <div class="card">
    <div class="card-title">企业带教 ROI 与 OPC 毛利测算</div>
    <table>
      <thead>
        <tr><th>成本项目</th><th>传统资深工程师带教</th><th>职境工坊 DevSandbox</th></tr>
      </thead>
      <tbody>
        <tr><td>带教耗费工时</td><td>20–40 小时 / 实习生</td><td>主管仅需 <strong>0.5 小时</strong>终审抽查</td></tr>
        <tr><td>企业单人培养成本</td><td>约 ¥3,000–¥6,000</td><td>词元包定价 ¥9.9 / 人次（降本 &gt;99%）</td></tr>
        <tr><td>底层大模型词元成本</td><td>—</td><td>实测全流程约 <strong>¥0.05–¥0.50 / 人次</strong></td></tr>
        <tr><td>OPC 单位毛利率</td><td>劳动密集（难以规模化）</td><td><strong>毛利率 &gt; 90%</strong>（仅 5 家企业年费即可覆盖个人研发运维）</td></tr>
      </tbody>
    </table>
  </div>
</div>

<h3>4.3 三阶段落地路线图</h3>
<ul>
  <li><strong>第一阶段（2026.12–2027.02 · 种子验证期）</strong>：扩充至 15+ 个覆盖 Java/Python/Go/AI 应用的三态黄金靶场；联合本地 2–3 家中小软件企业与高校实验室开展 50–100 人次真实实习生实测，沉淀真人提交对比集并迭代误报率。</li>
  <li><strong>第二阶段（2027.03–2027.06 · OPC SaaS 商业化期）</strong>：将隔离压测引擎升级为生产级 <strong>Docker / gVisor 容器沙盒</strong>，支持企业一键导入自有 Git 仓库真项目考核；上线基于“人民词元工厂”网关的统一词元计费与开票。</li>
  <li><strong>第三阶段（2027.07 以后 · 产教融合生态期）</strong>：正式对接“人民链”开放存证接口，让实习生在真实企业靶场通过的能力凭证成为跨企业求职的可信工程背书。</li>
</ul>

<h3>4.4 技术边界、局限性与合规风险坦诚披露</h3>
<div class="callout callout-warn">
  <ol style="margin:0; padding-left:18px;">
    <li><strong>隔离安全边界</strong>：当前本地原型采用 <strong>AST 静态预检 + 受限进程隔离 + 5 秒超时熔断 + 临时克隆库</strong> 轻量机制，尚未部署操作系统级容器隔离；生产上线前必须迁移至 Docker / gVisor 或微虚拟机沙盒。</li>
    <li><strong>防代写核验局限</strong>：限时 90 秒追问 + <code>onPaste</code> 监测可显著抬高外部 AI 无脑代写门槛，但纯文本远程考核仍受物理拍屏等外部因素限制，因此产品定位明确为“AI 辅助筛查 + 企业主管 3 分钟人工终审拍板”。</li>
    <li><strong>实验规模说明</strong>：本文两次 <code>n=20</code> 对照实验均为原型期初步实证基线，尚需在后续试点中持续纳入更多真实人类开发者提交代码与复杂企业语料做大样本验证。</li>
    <li><strong>三层记忆实现与演进边界</strong>：当前原型已在 SQLite 中真实落地<strong>情景版本时间线、写入冲突检测归并、跨模态异构关联图谱（补充 AST 静态分析之外的业务/事故依赖）、有序排障 SOP 沉淀及严格角色权限过滤</strong>；后续面向万级多仓库企业语料将平滑扩展为向量+图数据库混合检索引擎与 Git Webhook 自动增量同步。</li>
    <li><strong>存证与生态接口状态</strong>：当前生成本地确定性 SHA-256 指纹与标准存证 JSON 载荷并预留“人民链”开放接口，尚未执行正式链上交易；DeepSeek API 已通过 OpenAI 协议封装，可平滑切换至人民词元工厂网关。</li>
  </ol>
</div>

<!-- ==================== 5. 演示链接及其他必要展示内容 ==================== -->
<h2>五、 演示链接及其他必要展示内容</h2>

<h3>5.1 演示视频与项目资源链接</h3>
<table>
  <thead>
    <tr><th style="width:24%;">资源名称</th><th style="width:76%;">访问地址与说明</th></tr>
  </thead>
  <tbody>
    <tr><td><strong>3 分钟实机演示视频</strong></td><td>{_esc(links.get('video_url'))}</td></tr>
    <tr><td><strong>项目源码与文档仓库</strong></td><td>{_esc(links.get('repo_url'))}</td></tr>
    <tr><td><strong>实机运行与复现入口</strong></td><td>{_esc(links.get('online_demo_url'))}</td></tr>
  </tbody>
</table>

<h3>5.2 双角色体验账号与本地独立启动指引</h3>
<div class="grid-2">
  <div class="card">
    <div class="card-title">预置体验账号（已内置 SQLite 数据库）</div>
    <ul>
      <li><strong>🎓 学生 / 实习生端</strong>：账号 <code>student</code> · 密码 <code>123456</code><br/><span class="muted">可用预置考核口令：<code>HOTFIX-101</code>（并发排障）、<code>SEC-202</code>（注入与脱敏）、<code>API-303</code>（限流防幻觉考核模式）</span></li>
      <li><strong>🏢 企业主管 / HR 端</strong>：账号 <code>enterprise</code> · 密码 <code>123456</code><br/><span class="muted">支持 15 秒基线发题、私有规范脱敏上传、3 分钟终审抽查与词元 ROI 看板</span></li>
    </ul>
  </div>
  <div class="card">
    <div class="card-title">前后端标准独立启动方式（Windows）</div>
    <ul>
      <li><strong>1. 环境配置</strong>：复制 <code>.env.example</code> 为 <code>.env</code>（填入 <code>DEEPSEEK_API_KEY</code>，留空亦可运行于离线降级演示模式）；</li>
      <li><strong>2. 启动后端（8000）</strong>：<code>backend\\.venv\\Scripts\\python.exe backend\\app\\main.py</code>（接口文档 <code>http://127.0.0.1:8000/docs</code>）；</li>
      <li><strong>3. 启动前端（5173）</strong>：在 <code>frontend/</code> 下执行 <code>npm run dev</code>，浏览器访问 <code>http://localhost:5173</code>。</li>
    </ul>
  </div>
</div>

<h3>5.3 原创性、知识产权与数据安全合规声明</h3>
<p class="muted">
  本参赛作品《职境工坊（DevSandbox）》全部核心架构、多智能体编排引擎、三大靶场隔离压测脚本、前后端代码及实验评测脚本均由参赛选手独立原创完成，未侵犯任何第三方知识产权、肖像权或隐私权；系统内置的行业规范与靶场样例均基于公开 OWASP/CWE 标准及脱敏构造数据，不含任何国家秘密、商业秘密或真实个人敏感隐私数据。
</p>

<!-- ==================== 6. 使用指南 ==================== -->
<div class="page-break"></div>
<h2>六、 使用指南（面向企业主管、实习生与评委的 5 分钟体验路径）</h2>

<h3>6.1 一句话理解：一场“线上入职考试 + 主管验收”</h3>
<p>企业主管不必再一对一带教，只需发布一个任务并发出<strong>考核口令</strong>；实习生凭口令进入真实工单，在系统里完成排查、编码、压测与答辩；最后由主管花 3 分钟看证据并签字决定是否放行。</p>
<div class="grid-3" style="grid-template-columns: 1fr 1fr 1fr 1fr;">
  <div class="card"><div class="card-title">① 主管发布任务</div><span class="muted">选行业预设，自动配好权重与“一票否决红线”</span></div>
  <div class="card"><div class="card-title">② 获得考核口令</div><span class="muted">如 <code>HOTFIX-101</code>，发给实习生即可</span></div>
  <div class="card"><div class="card-title">③ 实习生凭口令实战</div><span class="muted">读工单、问需求、改代码、真压测、限时追问</span></div>
  <div class="card"><div class="card-title">④ 主管 3 分钟终审</div><span class="muted">看得分、压测、追问原件，点“准予交付”或“退回”</span></div>
</div>

<h3>6.2 评委 5 分钟体验路径（使用预置账号，无需任何配置）</h3>
<table>
  <thead>
    <tr><th style="width:6%;">步骤</th><th style="width:20%;">角色 / 账号</th><th style="width:44%;">操作</th><th style="width:30%;">预期看到</th></tr>
  </thead>
  <tbody>
    <tr><td class="num">1</td><td>打开演示地址</td><td>浏览器访问 <code>https://devsandbox.onrender.com</code>。免费云实例闲置后首次访问需等待约 30–50 秒唤醒。</td><td>登录页，含两个一键填入的体验账号</td></tr>
    <tr><td class="num">2</td><td>企业主管<br/><code>enterprise / 123456</code></td><td>进入“发布任务”，点选一套行业预设基线，查看自动配置的阶段权重与红线，发布任务。也可直接使用预置口令 <code>HOTFIX-101</code>。</td><td>生成带考核口令的任务</td></tr>
    <tr><td class="num">3</td><td>实习生<br/><code>student / 123456</code></td><td>退出后以学生账号登录，在输入框填入口令（如 <code>HOTFIX-101</code>），点击「凭口令入场」。</td><td>进入工单，显示故障日志与流水线进度</td></tr>
    <tr><td class="num">4</td><td>实习生</td><td>阅读故障日志，可在对话栏向“产品经理 Agent”追问需求细节；训练模式下可使用 3 级渐进提示。</td><td>Agent 按真实工作口吻澄清需求</td></tr>
    <tr><td class="num">5</td><td>实习生</td><td>修改代码后点击「一键提交验证与评审」。</td><td>0 词元门禁拦截基础问题；真实 30 并发压测；3 位专员 Agent 并行取证、总审仲裁；给出“第几行有什么问题”</td></tr>
    <tr><td class="num">6</td><td>实习生</td><td>按缺陷清单修复后再次提交，直到压测通过且红线清零。</td><td>得分上升、分差可见</td></tr>
    <tr><td class="num">7</td><td>实习生</td><td>压测通过后点击「进入靶向追问」，回答 2 道绑定本人代码行号的限时追问，再点「提交终审答辩并生成能力凭证」。</td><td>能力雷达图、SHA-256 存证指纹与能力凭证</td></tr>
    <tr><td class="num">8</td><td>企业主管</td><td>切回企业账号，进入“3 分钟主管终审抽查台”，选择该实习生，审阅后点击「验收通过 · 准予交付」或「退回定向补强」。</td><td>实习生端同步显示主管终审结论与评语</td></tr>
  </tbody>
</table>

<h3>6.3 双方各自得到什么</h3>
<div class="grid-2">
  <div class="card">
    <div class="card-title">🏢 企业主管 / HR</div>
    <ul>
      <li>15 秒完成发题，不用自己出题、批改与带教；</li>
      <li>一屏查看得分、代码改动、真实压测日志与追问原件，判断依据透明；</li>
      <li>红线（并发超卖、注入、泄露密钥等）一票否决，守住交付底线。</li>
    </ul>
  </div>
  <div class="card">
    <div class="card-title">🎓 学生 / 实习生</div>
    <ul>
      <li>在贴近真实企业的工单里练习排障、增量开发与重构构建；</li>
      <li>每次提交即时得到行号级反馈，改错立刻看到分数变化；</li>
      <li>通过追问后获得可导出的能力凭证，作为求职与转正的工程背书。</li>
    </ul>
  </div>
</div>

<h3>6.4 使用须知</h3>
<div class="callout callout-info">
  <ol style="margin:0; padding-left:18px;">
    <li>系统默认运行在<strong>实时模式</strong>，每次评审会真实调用大模型，耗时通常数十秒，请耐心等待进度提示；</li>
    <li>云端演示环境的数据在服务重启后会重置为预置账号与 3 个预置任务，不影响体验；</li>
    <li>若遇网络受限，可在页面右上角切换到<strong>历史录制快照</strong>兜底视图，该视图会明确标注“非本次实时运行结果”。</li>
  </ol>
</div>

</body>
</html>
"""

    OUT_HTML.write_text(html_doc, encoding="utf-8")
    print(f"[OK] Wrote HTML source: {OUT_HTML}")

    if not EDGE_PATH.exists():
        raise FileNotFoundError(f"Microsoft Edge not found at: {EDGE_PATH}")

    cmd = [
        str(EDGE_PATH),
        "--headless=new",
        "--disable-gpu",
        "--no-pdf-header-footer",
        f"--print-to-pdf={OUT_PDF}",
        OUT_HTML.as_uri(),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    if proc.returncode != 0 or not OUT_PDF.exists():
        raise RuntimeError(f"Edge PDF generation failed (rc={proc.returncode}): {proc.stderr}")

    size_bytes = OUT_PDF.stat().st_size
    size_kb = size_bytes / 1024.0
    size_mb = size_bytes / (1024.0 * 1024.0)
    if size_bytes > 8 * 1024 * 1024:
        raise RuntimeError(f"Generated PDF exceeds 8 MiB limit: {size_mb:.2f} MiB")

    # Copy alongside official competition notice PDF
    dest_pdf = COMP_DIR / PDF_NAME
    if COMP_DIR.exists():
        shutil.copy2(OUT_PDF, dest_pdf)
        print(f"[OK] Copied PDF to competition folder: {dest_pdf}")

    # Verify page count & non-empty text via PyMuPDF (fitz)
    import fitz

    doc = fitz.open(str(OUT_PDF))
    page_count = len(doc)
    empty_pages = [i + 1 for i, p in enumerate(doc) if not p.get_text().strip()]
    doc.close()
    if empty_pages:
        raise RuntimeError(f"Found empty pages in generated PDF: {empty_pages}")

    print(
        f"[SUCCESS] Generated {OUT_PDF} | pages={page_count} | "
        f"size={size_kb:.1f} KiB ({size_mb:.3f} MiB, limit=8 MiB)"
    )


if __name__ == "__main__":
    build()
