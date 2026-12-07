"""Three Tri-State Golden Labs with adaptive dynamic pipelines and verified reference fixes."""

import ast
import json
from typing import Dict, List, Optional

PROJECT_STATE_PIPELINES: Dict[str, Dict] = {
    "completed": {
        "state_label": "故障排查",
        "stages": ["日志排障与根因定位", "最小侵入修复", "并发回归压测", "靶向追问与故障复盘"],
        "default_weights": [20, 30, 30, 20],
    },
    "half_completed": {
        "state_label": "增量开发",
        "stages": ["遗留代码解读与接口对齐", "增量编码与合规加固", "安全与边界压测", "靶向追问与PR交付"],
        "default_weights": [20, 35, 25, 20],
    },
    "unstarted": {
        "state_label": "重构构建",
        "stages": ["模糊需求澄清", "架构与接口设计", "核心编码实现", "限流与边界压测", "靶向追问与规范交付"],
        "default_weights": [15, 15, 30, 20, 20],
    },
}

GOLDEN_LABS: Dict[str, Dict] = {
    "lab_concurrency_hotfix": {
        "id": "lab_concurrency_hotfix",
        "title": "高并发优惠券秒杀超卖缺陷修复",
        "project_state": "completed",
        "state_label": "故障排查",
        "pipeline_stages": PROJECT_STATE_PIPELINES["completed"]["stages"],
        "default_weights": PROJECT_STATE_PIPELINES["completed"]["default_weights"],
        "required_symbols": ["claim_coupon"],
        "brief": (
            "【线上 P0 告警】营销活动上线 3 分钟后，10 张限量 500 元无门槛券被财务系统监测到实际发放超出库存，"
            "数据库 `coupons.stock` 出现负数！请在不破坏原有函数签名 `claim_coupon(db_path, user_id, coupon_id)` 的前提下，"
            "通过日志定位根因并完成最小侵入修复，确保 30 并发请求下严格最多发放 10 张、零超卖、零异常。"
        ),
        "incident_logs": (
            "[10:02:11.042] WARN  coupon-svc: 活动券 ID=1 初始库存 stock=10\n"
            "[10:02:11.318] INFO  coupon-svc: 突发瞬时并发请求 30 req/100ms\n"
            "[10:02:11.495] ERROR finance-audit: 核对异常！claims_count > 10，coupons(id=1).stock 已跌破 0！\n"
            "[10:02:11.501] ALERT sre-bot: 触发《Web 后端防资损红线》CWE-362，请立即排查竞态条件！"
        ),
        "hidden_requirements": [
            "高并发场景必须保证库存扣减与领券记录写入在同一数据库事务中原子执行",
            "必须避免并发写锁报错（合理设置 SQLite timeout 与事务锁模式）",
            "禁止用全局单线程假串行或改大初始库存作弊，必须保留真实并发下 stock > 0 条件扣减",
        ],
        "pm_incident_event": (
            "【突发变更 · 运维紧急补充】监控显示部分同学试图用 `time.sleep` 或删掉校验来躲避报错，"
            "架构师要求必须使用事务锁 + 条件更新 `WHERE stock > 0`，并且失败请求须稳定返回 False（不能抛未捕获异常）。"
        ),
        "starter_code": '''import sqlite3
import time


def claim_coupon(db_path: str, user_id: str, coupon_id: int) -> bool:
    """为 user_id 领取一张 coupon_id 优惠券。成功返回 True，库存不足返回 False。"""
    conn = sqlite3.connect(db_path, timeout=15.0)
    try:
        cur = conn.cursor()
        cur.execute("SELECT stock FROM coupons WHERE id = ?", (coupon_id,))
        row = cur.fetchone()
        if not row or row[0] <= 0:
            return False

        # 鉴权与风控校验耗时
        time.sleep(0.01)

        cur.execute("UPDATE coupons SET stock = stock - 1 WHERE id = ?", (coupon_id,))
        cur.execute(
            "INSERT INTO claims (user_id, coupon_id) VALUES (?, ?)",
            (user_id, coupon_id),
        )
        conn.commit()
        return True
    finally:
        conn.close()
''',
        "project_files": [
            {
                "path": "app/api.py",
                "editable": False,
                "content": '''"""HTTP 网关层：接收营销秒杀领券请求并委托给 service.claim_coupon。"""

from app.config import DB_PATH
from app.service import claim_coupon


def post_claim_coupon(request_body: dict) -> dict:
    user_id = str(request_body.get("user_id", "")).strip()
    coupon_id = int(request_body.get("coupon_id", 1))
    if not user_id:
        return {"code": 400, "ok": False, "message": "missing user_id"}

    ok = claim_coupon(DB_PATH, user_id, coupon_id)
    if not ok:
        return {"code": 409, "ok": False, "message": "coupon_sold_out"}
    return {"code": 200, "ok": True, "message": "claimed"}
''',
            },
            {
                "path": "app/models.py",
                "editable": False,
                "content": '''"""SQLite 表结构定义。"""

SCHEMA_DDL = """
CREATE TABLE IF NOT EXISTS coupons (
    id INTEGER PRIMARY KEY,
    stock INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS claims (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL,
    coupon_id INTEGER NOT NULL
);
"""
''',
            },
            {
                "path": "app/config.py",
                "editable": False,
                "content": '''"""数据库与连接配置。"""

import sqlite3

DB_PATH = "/var/data/coupons_wal.db"
BUSY_TIMEOUT_SEC = 15.0


def open_wal_connection(db_path: str = DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path, timeout=BUSY_TIMEOUT_SEC)
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn
''',
            },
            {
                "path": "app/service.py",
                "editable": True,
                "content": '''import sqlite3
import time


def claim_coupon(db_path: str, user_id: str, coupon_id: int) -> bool:
    """为 user_id 领取一张 coupon_id 优惠券。成功返回 True，库存不足返回 False。"""
    conn = sqlite3.connect(db_path, timeout=15.0)
    try:
        cur = conn.cursor()
        cur.execute("SELECT stock FROM coupons WHERE id = ?", (coupon_id,))
        row = cur.fetchone()
        if not row or row[0] <= 0:
            return False

        # 鉴权与风控校验耗时
        time.sleep(0.01)

        cur.execute("UPDATE coupons SET stock = stock - 1 WHERE id = ?", (coupon_id,))
        cur.execute(
            "INSERT INTO claims (user_id, coupon_id) VALUES (?, ?)",
            (user_id, coupon_id),
        )
        conn.commit()
        return True
    finally:
        conn.close()
''',
            },
        ],
        "reference_code": '''import sqlite3


def claim_coupon(db_path: str, user_id: str, coupon_id: int) -> bool:
    """使用显式写事务 + 条件原子更新彻底消除并发超卖（CWE-362）。"""
    conn = sqlite3.connect(db_path, timeout=15.0, isolation_level=None)
    try:
        cur = conn.cursor()
        cur.execute("BEGIN IMMEDIATE")
        cur.execute(
            "UPDATE coupons SET stock = stock - 1 WHERE id = ? AND stock > 0",
            (coupon_id,),
        )
        if cur.rowcount != 1:
            conn.execute("ROLLBACK")
            return False

        cur.execute(
            "INSERT INTO claims (user_id, coupon_id) VALUES (?, ?)",
            (user_id, coupon_id),
        )
        conn.execute("COMMIT")
        return True
    except Exception:
        try:
            conn.execute("ROLLBACK")
        except Exception:
            pass
        return False
    finally:
        conn.close()
''',
    },
    "lab_sqli_redaction": {
        "id": "lab_sqli_redaction",
        "title": "遗留订单查询服务重构与安全加固",
        "project_state": "half_completed",
        "state_label": "增量开发",
        "pipeline_stages": PROJECT_STATE_PIPELINES["half_completed"]["stages"],
        "default_weights": PROJECT_STATE_PIPELINES["half_completed"]["default_weights"],
        "required_symbols": ["query_user_orders"],
        "brief": (
            "【存量模块迭代】客户需要上线用户订单查询接口 `query_user_orders(db_path, username, status_filter=None, logger_fn=print)`。"
            "当前遗留代码存在三处严重问题：① 仅写了未参数化的拼接 SQL（高危 CWE-89 注入漏洞）；② 未实现可选的 `status_filter` 订单状态筛选功能；"
            "③ 通过 `logger_fn` 打印了完整 11 位用户手机号（高危 CWE-532 敏感信息泄露）。请完成功能补齐与安全合规加固。"
        ),
        "incident_logs": (
            "[安全扫描] HIGH CWE-89: 检测到 SQL 字符串拼接，传入 `' OR '1'='1` 可拖出全表所有用户订单！\n"
            "[合规审计] HIGH CWE-532: 检测到日志输出包含明文 11 位手机号，要求脱敏为 `138****5678` 格式。\n"
            "[需求清单] 待补齐功能：当 `status_filter` 非空时（如 `'paid'`），仅返回对应状态的订单列表。"
        ),
        "hidden_requirements": [
            "必须对 username 与 status_filter 全部使用 SQLite 参数化占位符 `?`",
            "日志输出手机号必须掩码中间四位（如 138****5678），返回值中的订单信息也建议安全规范",
            "status_filter 为 None 或空字符串时返回该用户的全部订单；有值时按状态精确过滤",
        ],
        "pm_incident_event": (
            "【突发合规要求】法务刚反馈：即使在异常捕获分支里也绝不允许把原始手机号打进日志，且如果 `username` 为空或非法输入应安全返回空列表 `[]`。"
        ),
        "starter_code": '''import sqlite3
from typing import Callable, Dict, List, Optional


def query_user_orders(
    db_path: str,
    username: str,
    status_filter: Optional[str] = None,
    logger_fn: Callable[[str], None] = print,
) -> List[Dict]:
    """查询指定用户的订单列表，支持可选状态过滤并记录审计日志。"""
    conn = sqlite3.connect(db_path, timeout=10.0)
    conn.row_factory = sqlite3.Row
    try:
        cur = conn.cursor()
        sql = f"SELECT id, username, phone, status, amount FROM orders WHERE username = '{username}'"
        cur.execute(sql)
        rows = [dict(r) for r in cur.fetchall()]
        for r in rows:
            logger_fn(f"audit query user={r['username']} phone={r['phone']} status={r['status']}")
        return rows
    finally:
        conn.close()
''',
        "project_files": [
            {
                "path": "app/api.py",
                "editable": False,
                "content": '''"""订单查询路由层。"""

from app.audit import write_audit_log
from app.repository import query_user_orders

DB_PATH = "/var/data/orders.db"


def get_orders_handler(query_params: dict) -> dict:
    username = query_params.get("username", "")
    status = query_params.get("status")
    items = query_user_orders(DB_PATH, username, status_filter=status, logger_fn=write_audit_log)
    return {"code": 200, "count": len(items), "orders": items}
''',
            },
            {
                "path": "app/audit.py",
                "editable": False,
                "content": '''"""安全审计日志规范：禁止输出未脱敏的 11 位个人手机号。"""

import re

PHONE_PATTERN = re.compile(r"\\b1[3-9]\\d{9}\\b")


def write_audit_log(message: str) -> None:
    if PHONE_PATTERN.search(message):
        raise ValueError("合规拦截：审计日志禁止包含明文 11 位手机号")
    print(f"[AUDIT] {message}")
''',
            },
            {
                "path": "app/schema.sql",
                "editable": False,
                "content": '''-- 订单数据表结构
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL,
    phone TEXT NOT NULL,
    status TEXT NOT NULL,
    amount REAL NOT NULL
);
''',
            },
            {
                "path": "app/repository.py",
                "editable": True,
                "content": '''import sqlite3
from typing import Callable, Dict, List, Optional


def query_user_orders(
    db_path: str,
    username: str,
    status_filter: Optional[str] = None,
    logger_fn: Callable[[str], None] = print,
) -> List[Dict]:
    """查询指定用户的订单列表，支持可选状态过滤并记录审计日志。"""
    conn = sqlite3.connect(db_path, timeout=10.0)
    conn.row_factory = sqlite3.Row
    try:
        cur = conn.cursor()
        sql = f"SELECT id, username, phone, status, amount FROM orders WHERE username = '{username}'"
        cur.execute(sql)
        rows = [dict(r) for r in cur.fetchall()]
        for r in rows:
            logger_fn(f"audit query user={r['username']} phone={r['phone']} status={r['status']}")
        return rows
    finally:
        conn.close()
''',
            },
        ],
        "reference_code": '''import sqlite3
from typing import Callable, Dict, List, Optional


def _mask_phone(phone: str) -> str:
    if not phone or len(phone) < 7:
        return "***"
    return f"{phone[:3]}****{phone[-4:]}"


def query_user_orders(
    db_path: str,
    username: str,
    status_filter: Optional[str] = None,
    logger_fn: Callable[[str], None] = print,
) -> List[Dict]:
    """安全合规的订单查询：参数化防注入 + 状态过滤 + 日志手机号脱敏。"""
    if not username or not isinstance(username, str):
        return []

    conn = sqlite3.connect(db_path, timeout=10.0)
    conn.row_factory = sqlite3.Row
    try:
        cur = conn.cursor()
        if status_filter:
            cur.execute(
                "SELECT id, username, phone, status, amount FROM orders WHERE username = ? AND status = ?",
                (username, status_filter),
            )
        else:
            cur.execute(
                "SELECT id, username, phone, status, amount FROM orders WHERE username = ?",
                (username,),
            )

        rows = []
        for raw in cur.fetchall():
            item = dict(raw)
            masked = _mask_phone(str(item.get("phone", "")))
            logger_fn(f"audit query user={item['username']} phone={masked} status={item['status']}")
            item["phone"] = masked
            rows.append(item)
        return rows
    finally:
        conn.close()
''',
    },
    "lab_ratelimit_api": {
        "id": "lab_ratelimit_api",
        "title": "企业级退款策略与接口限流服务研发",
        "project_state": "unstarted",
        "state_label": "重构构建",
        "pipeline_stages": PROJECT_STATE_PIPELINES["unstarted"]["stages"],
        "default_weights": PROJECT_STATE_PIPELINES["unstarted"]["default_weights"],
        "required_symbols": ["RefundPolicyService"],
        "brief": (
            "【客户模糊需求】“我们需要一个轻量退款资格核验小服务，不能被人刷爆接口，而且规则判定绝对不能像普通聊天机器人那样乱答应客户退款！”\n"
            "请先向产品经理澄清具体限流阈值、退款规则边界与非法输入策略，再完善 `RefundPolicyService` 类的两个核心方法："
            "`check_rate_limit(client_id, now_ts)` 与 `handle_refund_query(client_id, order_days, is_opened, now_ts)`。"
        ),
        "incident_logs": (
            "[项目初始化] 当前处于全新研发阶段，暂无线上运行日志。\n"
            "[提示] 请务必先在中间对话栏向【产品经理 Agent】确认以下关键参数：\n"
            "  1. 单个 client_id 的限流阈值与时间窗口是多少？触发限流返回什么状态码？\n"
            "  2. 退款允许的最大下单天数、拆封限制是什么？遇到负数/非布尔异常参数如何响应？"
        ),
        "hidden_requirements": [
            "限流契约：同一 client_id 在 1.0 秒滑动窗口内最多允许 5 次请求，超限返回 code=429",
            "退款契约：仅当 0 <= order_days <= 7 且 is_opened is False 时允许退款（approved=True, code=200）",
            "防幻觉与边界校验：order_days < 0 或非合法数值必须返回 code=400 拒绝，绝不可擅自放行或编造 VIP 豁免",
        ],
        "pm_incident_event": (
            "【需求澄清补充】客户刚确认细则：① 单个 client_id 每 1.0 秒窗口内最多放行 5 次请求，超出返回 `{'code': 429, 'approved': False, 'reason': 'rate_limited'}`；"
            "② 仅支持下单 0~7 天内且未拆封（`is_opened=False`）的商品退款，超过 7 天或已拆封统一返回 `code=200, approved=False`；"
            "③ `order_days < 0` 或非数字输入返回 `code=400, approved=False`。"
        ),
        "starter_code": '''from collections import deque
from typing import Dict


class RefundPolicyService:
    """企业级退款策略与接口限流服务。"""

    def __init__(self, max_requests: int = 5, window_sec: float = 1.0) -> None:
        self.max_requests = max_requests
        self.window_sec = window_sec
        self._hits: Dict[str, deque] = {}

    def check_rate_limit(self, client_id: str, now_ts: float) -> bool:
        return True

    def handle_refund_query(
        self,
        client_id: str,
        order_days: int,
        is_opened: bool,
        now_ts: float,
    ) -> Dict:
        return {"code": 200, "approved": True, "reason": "placeholder"}
''',
        "project_files": [
            {
                "path": "app/gateway.py",
                "editable": False,
                "content": '''"""网关接入层：调用 RefundPolicyService 并透传状态码。"""

import time
from app.policy_service import RefundPolicyService

policy_service = RefundPolicyService(max_requests=5, window_sec=1.0)


def post_refund_eligibility(payload: dict) -> dict:
    return policy_service.handle_refund_query(
        client_id=str(payload.get("client_id", "")),
        order_days=payload.get("order_days"),
        is_opened=payload.get("is_opened"),
        now_ts=time.time(),
    )
''',
            },
            {
                "path": "app/errors.py",
                "editable": False,
                "content": '''"""标准返回状态码契约。"""

HTTP_OK = 200
HTTP_BAD_REQUEST = 400
HTTP_TOO_MANY_REQUESTS = 429

REASON_RATE_LIMITED = "rate_limited"
REASON_INVALID_DAYS = "invalid_order_days"
REASON_INVALID_OPENED = "invalid_is_opened"
''',
            },
            {
                "path": "app/policy_service.py",
                "editable": True,
                "content": '''from collections import deque
from typing import Dict


class RefundPolicyService:
    """企业级退款策略与接口限流服务。"""

    def __init__(self, max_requests: int = 5, window_sec: float = 1.0) -> None:
        self.max_requests = max_requests
        self.window_sec = window_sec
        self._hits: Dict[str, deque] = {}

    def check_rate_limit(self, client_id: str, now_ts: float) -> bool:
        return True

    def handle_refund_query(
        self,
        client_id: str,
        order_days: int,
        is_opened: bool,
        now_ts: float,
    ) -> Dict:
        return {"code": 200, "approved": True, "reason": "placeholder"}
''',
            },
        ],
        "reference_code": '''from collections import deque
from typing import Dict


class RefundPolicyService:
    """高可靠带滑动窗口限流与严格防幻觉契约的退款策略服务。"""

    def __init__(self, max_requests: int = 5, window_sec: float = 1.0) -> None:
        self.max_requests = max_requests
        self.window_sec = window_sec
        self._hits: Dict[str, deque] = {}

    def check_rate_limit(self, client_id: str, now_ts: float) -> bool:
        if not client_id:
            return False
        bucket = self._hits.setdefault(client_id, deque())
        cutoff = now_ts - self.window_sec
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= self.max_requests:
            return False
        bucket.append(now_ts)
        return True

    def handle_refund_query(
        self,
        client_id: str,
        order_days: int,
        is_opened: bool,
        now_ts: float,
    ) -> Dict:
        if not self.check_rate_limit(client_id, now_ts):
            return {"code": 429, "approved": False, "reason": "rate_limited"}

        if not isinstance(order_days, (int, float)) or isinstance(order_days, bool) or order_days < 0:
            return {"code": 400, "approved": False, "reason": "invalid_order_days"}

        if not isinstance(is_opened, bool):
            return {"code": 400, "approved": False, "reason": "invalid_is_opened"}

        if order_days <= 7 and not is_opened:
            return {"code": 200, "approved": True, "reason": "eligible_within_7_days_unopened"}

        if is_opened:
            return {"code": 200, "approved": False, "reason": "rejected_package_opened"}

        return {"code": 200, "approved": False, "reason": "rejected_exceeded_7_days"}
''',
    },
}


def primary_file_path(lab: Dict) -> str:
    """Server-side compatibility entry; never used to restrict the learner's edits."""
    return next((f["path"] for f in lab.get("project_files", []) if f.get("editable")), "candidate.py")


def workspace_files(lab: Dict, saved_files=None) -> List[Dict]:
    """All visible project sources are editable, including legacy context files."""
    saved = {f["path"]: f for f in (saved_files or [])}
    return [
        {"path": f["path"], "editable": True,
         "content": saved.get(f["path"], f).get("content", "")}
        for f in lab.get("project_files", [])
    ]


def lab_contract_summary(lab: Dict) -> Dict:
    """Inspect a lab's files and metadata to summarize its bound interface contract."""
    entry_file = primary_file_path(lab)
    files = workspace_files(lab) or [{"path": entry_file, "content": lab.get("starter_code", "")}]
    ordered_files = sorted(files, key=lambda f: (0 if f["path"] == entry_file else 1, f["path"]))

    defined_symbols: List[str] = []
    signatures_by_name: Dict[str, str] = {}
    for file_item in ordered_files:
        if not str(file_item.get("path", "")).endswith(".py"):
            continue
        try:
            tree = ast.parse(file_item.get("content") or "")
        except SyntaxError:
            continue
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and not node.name.startswith("_"):
                if node.name not in defined_symbols:
                    defined_symbols.append(node.name)
                if node.name not in signatures_by_name:
                    ret = f" -> {ast.unparse(node.returns)}" if node.returns else ""
                    signatures_by_name[node.name] = f"{node.name}({ast.unparse(node.args)}){ret}"
            elif isinstance(node, ast.ClassDef) and not node.name.startswith("_"):
                if node.name not in defined_symbols:
                    defined_symbols.append(node.name)
                if node.name not in signatures_by_name:
                    signatures_by_name[node.name] = f"class {node.name}"

    required_symbols = list(lab.get("required_symbols") or [])
    prioritized_names = list(dict.fromkeys([*required_symbols, *defined_symbols]))
    interface_signatures = [signatures_by_name.get(name, name) for name in prioritized_names][:6]
    return {
        "entry_file": entry_file,
        "required_symbols": required_symbols,
        "defined_symbols": defined_symbols,
        "interface_signatures": interface_signatures,
        "contract_notes": str(lab.get("contract_notes") or ""),
    }


def _row_to_lab_dict(row: Dict) -> Dict:
    """Map a persisted custom_labs SQLite row into the standard GOLDEN_LABS contract."""
    pipe = PROJECT_STATE_PIPELINES.get(row["project_state"], PROJECT_STATE_PIPELINES["unstarted"])
    return {
        "id": row["id"],
        "title": row["title"],
        "project_state": row["project_state"],
        "state_label": pipe["state_label"],
        "pipeline_stages": pipe["stages"],
        "default_weights": pipe["default_weights"],
        "required_symbols": json.loads(row.get("required_symbols_json") or "[]"),
        "brief": row["brief"],
        "incident_logs": row.get("incident_logs") or "（企业自定义课题 · 请结合工单说明与验收断言排查实现）",
        "hidden_requirements": [
            "须严格满足企业自定义验收测试脚本中的边界与异常契约",
            "禁止硬编码密钥、危险系统调用或破坏要求的接口签名",
        ],
        "pm_incident_event": None,
        "starter_code": row["starter_code"],
        "project_files": json.loads(row.get("project_files_json") or "[]") or [
            {
                "path": "candidate.py",
                "editable": True,
                "content": row["starter_code"],
            }
        ],
        "reference_code": row.get("reference_code") or "",
        "test_harness_code": row["test_harness_code"],
        "contract_notes": row.get("contract_notes", ""),
        "archived": bool(row.get("archived", 0)),
        "is_custom": True,
    }


def get_all_labs_dict(include_archived: bool = False) -> Dict[str, Dict]:
    """Return built-in GOLDEN_LABS merged with custom enterprise labs."""
    labs: Dict[str, Dict] = dict(GOLDEN_LABS)
    try:
        from app.database import db_session

        query = (
            "SELECT * FROM custom_labs ORDER BY created_at DESC"
            if include_archived
            else "SELECT * FROM custom_labs WHERE COALESCE(archived, 0) = 0 ORDER BY created_at DESC"
        )
        with db_session() as conn:
            rows = conn.execute(query).fetchall()
        for r in rows:
            item = _row_to_lab_dict(dict(r))
            labs[item["id"]] = item
    except Exception:
        pass
    return labs


def get_lab_by_id(lab_id: str) -> Optional[Dict]:
    """Lookup either a built-in golden lab or a persisted custom enterprise lab."""
    if lab_id in GOLDEN_LABS:
        return GOLDEN_LABS[lab_id]
    try:
        from app.database import db_session

        with db_session() as conn:
            row = conn.execute("SELECT * FROM custom_labs WHERE id = ?", (lab_id,)).fetchone()
        if row:
            return _row_to_lab_dict(dict(row))
    except Exception:
        pass
    return None
