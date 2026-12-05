# 职境工坊（DevSandbox）— 个性化学习、岗位实训与就业匹配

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

## 五、教育与就业的完整路径

学生端“成长与岗位”连接：目标方向 → 六题基础测评 → 按差距安排学习计划 → 进入实训 → 代码与追问验证 → 交付证据 → 职业发展建议与岗位要求匹配。

- 个性化学习：选择岗位方向和每周时间；推荐基于待验证能力、初测与最近实训证据更新。计划可保存为数据库快照，初测不计入岗位符合度。
- 职业规划：按建立起点、定向实训、独立核验、岗位评估显示下一步。没有证据时标记待验证，不推断学生不具备能力。
- 岗位匹配：3份默认能力模板明确标注为演示，企业可另行发布自己的岗位职责和能力阈值。符合度按各项最近实训分数与阈值等权计算，未验证项不贡献分数，不代表录用概率。
- 证据等级：训练或离线评价只作参考。独立考核、有效主管签批、当前代码追问及实际检查均满足要求，并排除离线评价后，才计入已复核项；需求文档使用离线评价时也不计入独立核验项。
- 展示授权：学生默认不进入企业人才列表，可主动授权或撤回用于岗位评估的能力与作品展示。原有主管终审权限继续适用于其管理的实训记录。

### 老师提出的四工位如何落地

| 工位 | 现有基础 | 本次增强 |
|---|---|---|
| 客户代表 P-01 | 产品经理对话、需求澄清、突发需求变更 | 会话级验收标准快照、版本哈希与来源记录 |
| 生产者 M-01 | 学生实现、分级提示、训练与考核隔离 | 明确学生为生产主体，提交版本和检查证据关联 |
| 质检员 Q-01 | 静态门禁、独立沙箱、三领域评审与仲裁、代码追问 | 四工位状态展示，追问/签批绑定当前提交，避免复用过期证据 |
| 档案员 D-01 | 提交、词元账本、主管复核、三层记忆与 SOP | 材料/引用确定性校验，导出包含契约、代码、差异、验证、追问和来源事件的 JSON 证据包 |

这是对现有实训产品的职责与证据流整合，不宣称实现了 ACP/DSH 通用自主开发产线。档案员是确定性归档逻辑；生产者主要是学生，未让智能体替学生自动完成考核。证据包不是自动上线的生产技能，也不是正式职业资质。

新增记录保存在 `learning_profiles`、`career_jobs`、`learning_plan_runs`、`training_contracts` 和 `training_events`，与原有业务及记忆共用数据库。本项目仍为单企业参赛原型，未接入外部招聘渠道。
