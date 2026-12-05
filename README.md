# 职境工坊（DevSandbox）— 企业工单实训与交付能力验证

> 第二届全国人工智能应用创新大赛 · 人民数据 OPC 创业专项赛（教育与就业）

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

## 四、工程记忆的更新与验证

提交、交付、复核、词元账本与三层记忆统一保存于当前 SQLite 数据库。数据库位置可由 `DEVSANDBOX_DB_PATH` 指定；本次改动不申请云资源或永久磁盘，也不代表已迁移到独立数据库服务。

### 已实现的流程

1. 提交与主管复核自动记录到 `memory_episodes`，原始实训记录仅主管可查，学生仍可查看本人的实训会话。
2. 最新提交通过静态检查、沙箱验证，并获得绑定该提交的主管批准后，点击“发布修复经验与 SOP”。
3. 系统从真实前后代码、失败输出、验收断言和终审意见生成脱敏案例，保存于 `memory_case_studies`；同时写入关系图和有序 SOP。重复发布同一提交不会产生重复条目。
4. 已发布经验立即参与查询，也可按旧代码中的实际变更语句在后续带教中唤醒。新提交或撤销批准会撤回当前经验、图谱关系和 SOP，历史记录保留。依赖的规范更新后，关联案例标记为待复核，需按新规重新提交、验证与批准。

提炼使用本地 AST、代码差异及规则，未使用大模型自动推导通用定律；通过当前验收脚本的案例不能直接视为所有项目的强制规范。通用规范默认全员可读、主管维护，受限工程资料维持主管阅读范围。本原型采用单企业角色范围，未实现多企业租户和项目成员 ACL。演示账号保留用于评委体验。

### 规范更新与权限

- 不同编号即使主题相近也不会自动废止对方。预检返回相关条目，由主管决定是否并存。
- 同编号修订会升版；替代其他编号需通过 `supersedes_codes` 明确指定，目标不存在或已失效时拒绝写入。历史规范保留，当前图谱同步跟随明确替代关系。
- 规范列表和知识查询均按登录身份过滤；请求中的 `role` 不会提升权限。普通账号不能编辑规范。
- 新注册主管需要服务端 `ENTERPRISE_INVITE_CODE` 与用户填写值匹配；留空时禁止新增主管注册，已存在的演示主管仍可登录。

### 测试与公平评测

```powershell
.\backend\.venv\Scripts\python.exe -m pytest backend/tests -q
.\backend\.venv\Scripts\python.exe backend/scripts/run_memory_benchmark.py --units 10000 --repetitions 2
```

测试使用临时数据库并关闭模型调用，不修改比赛业务数据。检索评测让关键词基线与三层记忆使用相同资料、权限和评分标准，双方均提供引用；不再把“返回了引用”标为“引用准确”。

报告分别列出证据检索成功率、引用覆盖率、来源原文一致率、标注引用相关率，以及万级合成数据上的平均/P95耗时。逐题返回来源与预标注来源均写入 `backend/memory_benchmark_results.json`，说明见 `backend/memory_benchmark_report.md`。这仍是25个人工案例与本机顺序检索评测，不代表生成答案准确率、线上并发性能或完整向量 RAG 对比。

## 五、围绕真实工单收缩产品主线

产品流程为：领取企业任务 → 澄清需求与实现 → 分级辅导 → 独立检查与代码追问 → 主管验收 → 交付证据与工程经验沉淀。

- 学生直接从实训工作台领取任务；工作台内的“训练反馈与下一步”根据实际提交、运行检查和追问推荐练习，不再设置独立职业规划、岗位匹配或人才列表。
- 个性化辅导依据最近实训表现与可选训练重点；无证据项标记为待验证，不按零能力评价。六题改为折叠的可选热身，可跳过、只答部分题目，且不计入实训评分、主管验收或能力证据分数。
- 练习建议可保存为数据库快照；能力反馈与证据包在工作台内查看。训练提示、独立考核、主管复核和四工位流程继续保留。
- 已移除岗位模板生成、招聘要求发布、匹配计算与人才授权展示接口。旧数据库中的历史字段和记录保留但不读取或展示，避免部署时清空业务数据。

### 老师提出的四工位如何落地

| 工位 | 现有基础 | 本次增强 |
|---|---|---|
| 客户代表 P-01 | 产品经理对话、需求澄清、突发需求变更 | 会话级验收标准快照、版本哈希与来源记录 |
| 生产者 M-01 | 学生实现、分级提示、训练与考核隔离 | 明确学生为生产主体，提交版本和检查证据关联 |
| 质检员 Q-01 | 静态门禁、独立沙箱、三领域评审与仲裁、代码追问 | 四工位状态展示，追问/签批绑定当前提交，避免复用过期证据 |
| 档案员 D-01 | 提交、词元账本、主管复核、三层记忆与 SOP | 材料/引用确定性校验，导出包含契约、代码、差异、验证、追问和来源事件的 JSON 证据包 |

这是对现有实训产品的职责与证据流整合，不宣称实现了 ACP/DSH 通用自主开发产线。档案员是确定性归档逻辑；生产者主要是学生，未让智能体替学生自动完成考核。证据包不是自动上线的生产技能，也不是正式职业资质。

训练偏好、可选热身、练习建议与四工位记录保存在 `learning_profiles`、`learning_plan_runs`、`training_contracts` 和 `training_events`，与原有业务及记忆共用数据库。岗位与人才相关表不再创建或使用。

### 排障工作区与训练提示

- 项目目录不按“只读 / 可编辑”区分预设故障位置，所有可见源码均可修改。默认按目录顺序打开文件，需求与定位阶段也可浏览各模块源码及行号。
- 学生接口不预先返回参考答案或单独的目标文件代码；取消一键填入参考实现，排障报告仅提供写作提纲而不直接填写根因。含修复结论的历史经验在主动请求辅导后才展示，保留分级提示，考核模式继续锁定提示。
- 提交保存全部文件，逐个检查 Python 源码，SQL 文件按 SQL 运行验证。内置课题实际导入提交的项目，并验证核心接口、网关入口和配套文件；跨模块修复可通过，破坏入口的改动会失败。旧版单文件提交也需通过项目回归。
- 验收脚本由服务端维护，不属于学生项目目录。自定义课题原有文件标记仅用于兼容接口入口，不再限制学生编辑；老师需提供充分的业务断言，系统不能凭空验证未写出的验收条件。
