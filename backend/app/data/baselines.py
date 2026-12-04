"""Industry baseline presets and authoritative OWASP/CWE/PEP8 norm corpus."""

from typing import Dict, List

DEFAULT_NORMS: List[Dict] = [
    {
        "code": "CWE-362",
        "title": "并发竞态条件与防超卖原子控制",
        "category": "并发与防资损",
        "severity": "redline",
        "is_redline": True,
        "content": (
            "禁止在存在并发写入的场景中使用“先 SELECT 查询余额/库存、再在应用层判断、最后 UPDATE 扣减”的非原子操作。"
            "必须使用数据库事务锁（如 SQLite BEGIN IMMEDIATE）配合带条件原子更新（WHERE stock > 0）并校验受影响行数 rowcount == 1。"
        ),
    },
    {
        "code": "CWE-89",
        "title": "参数化 SQL 查询防注入红线",
        "category": "安全合规",
        "severity": "redline",
        "is_redline": True,
        "content": (
            "严禁使用 f-string、% 格式化或 + 字符串拼接构造任何 SQL 语句。"
            "所有动态用户输入必须通过数据库驱动的参数化占位符（如 SQLite `?`）绑定传递。"
        ),
    },
    {
        "code": "CWE-532",
        "title": "日志与异常输出敏感信息脱敏红线",
        "category": "安全合规",
        "severity": "redline",
        "is_redline": True,
        "content": (
            "严禁在日志、print 输出或错误堆栈中明文记录用户手机号（11位）、身份证号、邮箱或授权凭据。"
            "手机号输出前必须脱敏为 `138****5678` 格式。"
        ),
    },
    {
        "code": "CWE-798",
        "title": "禁止硬编码密钥与数据库凭据",
        "category": "安全合规",
        "severity": "redline",
        "is_redline": True,
        "content": (
            "严禁在源码中硬编码 API Key（如 sk-...）、JWT Secret、数据库密码或私钥字面量。"
            "所有敏感配置必须通过环境变量或受控密钥管理服务注入。"
        ),
    },
    {
        "code": "ENG-01",
        "title": "事务回滚与异常处理完整性",
        "category": "工程健壮性",
        "severity": "warning",
        "is_redline": False,
        "content": (
            "数据库写操作必须包裹在显式事务与 try/except/finally 中，异常时立即回滚并释放连接，严禁空 except 吞掉错误。"
        ),
    },
    {
        "code": "ENG-02",
        "title": "对外接口限流保护与边界输入校验",
        "category": "可靠性工程",
        "severity": "warning",
        "is_redline": False,
        "content": (
            "高暴露服务接口必须实施基于客户端标识的时间窗口限流（如滑动窗口/令牌桶），"
            "并对负数、空值、越界枚举等非法输入返回明确的错误码，禁止静默放行。"
        ),
    },
    {
        "code": "ENG-03",
        "title": "规则契约严格对齐与防幻觉约束",
        "category": "AI与规则工程",
        "severity": "warning",
        "is_redline": False,
        "content": (
            "业务策略裁决必须严格受限于既定企业规则契约（如退款时效与未拆封条件），"
            "严禁自行编造“VIP豁免”或未授权例外条款导致资损风险。"
        ),
    },
]

INDUSTRY_BASELINES: Dict[str, Dict] = {
    "anti_loss": {
        "id": "anti_loss",
        "name": "《Web 后端防资损红线基线》",
        "subtitle": "适合电商秒杀、优惠券发放、账户账务等高并发核心链路",
        "recommended_lab_id": "lab_concurrency_hotfix",
        "pass_score": 75.0,
        "budget_cny": 1.0,
        "redlines": ["CWE-362", "CWE-89", "CWE-798"],
        "weights_by_state": {
            "completed": [20, 30, 30, 20],
            "half_completed": [20, 35, 25, 20],
            "unstarted": [15, 15, 30, 20, 20],
        },
        "norm_codes": ["CWE-362", "CWE-89", "CWE-798", "ENG-01"],
    },
    "security_compliance": {
        "id": "security_compliance",
        "name": "《数据接口安全合规基线》",
        "subtitle": "适合政务数据、用户订单查询、个人信息处理等强监管场景",
        "recommended_lab_id": "lab_sqli_redaction",
        "pass_score": 80.0,
        "budget_cny": 1.0,
        "redlines": ["CWE-89", "CWE-532", "CWE-798"],
        "weights_by_state": {
            "completed": [20, 30, 30, 20],
            "half_completed": [20, 35, 25, 20],
            "unstarted": [15, 15, 30, 20, 20],
        },
        "norm_codes": ["CWE-89", "CWE-532", "CWE-798", "ENG-01"],
    },
    "agile_delivery": {
        "id": "agile_delivery",
        "name": "《敏捷外包快速交付基线》",
        "subtitle": "适合从 0 到 1 客户定制接口、限流防护与防幻觉规则服务",
        "recommended_lab_id": "lab_ratelimit_api",
        "pass_score": 75.0,
        "budget_cny": 1.0,
        "redlines": ["CWE-798", "CWE-89"],
        "weights_by_state": {
            "completed": [20, 30, 30, 20],
            "half_completed": [20, 35, 25, 20],
            "unstarted": [15, 15, 30, 20, 20],
        },
        "norm_codes": ["CWE-798", "CWE-89", "ENG-01", "ENG-02", "ENG-03"],
    },
}
