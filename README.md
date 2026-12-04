# 职境工坊（DevSandbox）— 多智能体企业岗位实训与交付验收 OPC 平台

> 第二届全国人工智能应用创新大赛 · 人民数据 OPC 创业专项赛（教育与就业 · 岗位技能实训）

## 一、 标准工程目录结构

```text
devsandbox/
├── backend/                         # Python FastAPI 后端工程
│   ├── app/
│   │   ├── main.py                  # FastAPI 入口、路由挂载与数据库初始化
│   │   ├── config.py                # 环境变量、DeepSeek 定价表与隔离/存证标签配置
│   │   ├── database.py              # SQLite 持久化层与默认任务初始化
│   │   ├── schemas.py               # Pydantic 请求/响应模型
│   │   ├── data/
│   │   │   ├── baselines.py         # 三套行业开箱即用基线与 OWASP/CWE 规范库
│   │   │   ├── labs.py              # 三态黄金靶场（并发超卖 / SQLi脱敏 / 限流防幻觉）
│   │   │   └── snapshots.py         # 显式标注的历史录制兜底快照
│   │   ├── engine/
│   │   │   ├── zero_token_gate.py   # 0 词元前置门禁（AST 安全/语法/硬编码密钥/签名检查）
│   │   │   ├── sandbox.py           # 隔离进程测试与 5 秒超时熔断（3 大靶场真压测）
│   │   │   ├── llm_router.py        # DeepSeek 双模型异构路由、Prefix Cache 统计与预算熔断
│   │   │   ├── agents.py            # 产品经理 / 渐进提示 / 架构评审 / 靶向追问多智能体
│   │   │   ├── scoring.py           # 确定性加权算分、红线一票否决与 SHA-256 存证指纹
│   │   │   └── sanitizer.py         # 企业私有规范与背景敏感信息自动脱敏网关
│   │   └── routers/
│   │       ├── enterprise.py        # 企业端配置、发题、3 分钟终审抽查与 ROI 遥测接口
│   │       ├── intern.py            # 实习生端实训、对话、提示、提交与靶向追问接口
│   │       └── demo.py              # 引擎状态与历史快照接口
│   ├── scripts/
│   │   ├── smoke_test_deepseek.py   # DeepSeek API JSON模式/Reasoner/缓存命中冒烟脚本
│   │   └── run_benchmark.py         # n=20 原型期初步实证对照实验脚本
│   ├── tests/
│   │   └── test_core.py             # 核心引擎与全链路 API 自动化测试
│   └── requirements.txt
├── frontend/                        # React + Vite + Tailwind CSS 前端工程
│   ├── package.json                 # 前端脚本（dev / build / preview）
│   ├── vite.config.js               # Vite 开发服务器与 /api -> 127.0.0.1:8000 反向代理
│   └── src/
│       ├── App.jsx                  # 顶部导航、双端切换与兜底快照切换
│       ├── api.js                   # 后端 API 封装
│       └── components/
│           ├── InternWorkbench.jsx  # 实习生实战端（自适应流程/编辑器/追问/体检单/观测台）
│           ├── EnterprisePortal.jsx # 企业管理端（15秒发题/权重红线/脱敏/3分钟终审抽查台）
│           ├── CertificateModal.jsx # 五维雷达凭证与 SHA-256 存证导出弹窗
│           └── RoiTelemetryView.jsx # 词元经济与企业带教 ROI 核算驾驶舱
├── .env.example                     # 环境变量模板（可复制为 .env 填入 DEEPSEEK_API_KEY）
└── README.md
```

---

## 二、 前后端独立启动与断点调试（推荐 IDEA 图形化操作）

### 方式 A：IntelliJ IDEA 图形化一键运行与断点调试（无需敲终端）
1. **后端（端口 `8000`）**：
   - 首次配置解释器：在 IDEA 设置中将项目 Python SDK 指向 `devsandbox\backend\.venv\Scripts\python.exe`；
   - 打开 `backend/app/main.py`，直接点击右上角或代码行旁的 **绿色 `▶`（运行，带热重载）** 或 **`🐞`（Debug 断点调试）** 即可启动；
   - 接口调试文档：**http://127.0.0.1:8000/docs**。
2. **前端（端口 `5173`）**：
   - 打开 `frontend/package.json`，点击 `"dev": "vite"` 左侧行号旁的 **绿色 `▶` 图标**（或右键 `dev` → `Debug 'dev'`）即可独立启动；
   - 访问网页：**http://localhost:5173**（Vite 自动将 `/api` 代理至 `127.0.0.1:8000`）。

### 方式 B：命令行独立启动
```powershell
# 1. 首次准备环境变量（不填 DEEPSEEK_API_KEY 则自动运行于[离线演示降级模式]）
Copy-Item .env.example .env

# 2. 终端 1 启动后端
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

# 3. 终端 2 启动前端
cd frontend
npm run dev
```

---

## 三、 自动化测试与基准实验

```powershell
# 1. 运行后端核心测试与 E2E 接口测试
.\backend\.venv\Scripts\pytest.exe .\backend\tests\test_core.py -v

# 2. 验证 DeepSeek API 连通性与 Prefix Caching 命中
.\backend\.venv\Scripts\python.exe .\backend\scripts\smoke_test_deepseek.py

# 3. 运行 n=20 原型期初步实证对照实验
.\backend\.venv\Scripts\python.exe .\backend\scripts\run_benchmark.py --offline-gate-check
.\backend\.venv\Scripts\python.exe .\backend\scripts\run_benchmark.py --live-ablation
```
