"""Three Tri-State Golden Labs with adaptive dynamic pipelines and verified reference fixes."""

from typing import Dict, List

PROJECT_STATE_PIPELINES: Dict[str, Dict] = {
    "completed": {
        "state_label": "已完成态 · 线上救火",
        "stages": ["日志排障与根因定位", "最小侵入修复", "并发回归压测", "靶向追问与故障复盘"],
        "default_weights": [20, 30, 30, 20],
    },
    "half_completed": {
        "state_label": "半完成态 · 接手二开",
        "stages": ["遗留代码解读与接口对齐", "增量编码与合规加固", "安全与边界压测", "靶向追问与PR交付"],
        "default_weights": [20, 35, 25, 20],
    },
    "unstarted": {
        "state_label": "未完成态 · 0→1 新建",
        "stages": ["模糊需求澄清", "架构与接口设计", "核心编码实现", "限流与边界压测", "靶向追问与规范交付"],
        "default_weights": [15, 15, 30, 20, 20],
    },
}

GOLDEN_LABS: Dict[str, Dict] = {
    "lab_concurrency_hotfix": {
        "id": "lab_concurrency_hotfix",
        "title": "高并发优惠券秒杀超卖故障排障",
        "project_state": "completed",
        "state_label": "已完成态 · 线上救火",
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
    """尝试为 user_id 领取一张 coupon_id 优惠券。成功返回 True，库存不足返回 False。"""
    conn = sqlite3.connect(db_path, timeout=15.0)
    try:
        cur = conn.cursor()
        # 1. 先查询当前剩余库存
        cur.execute("SELECT stock FROM coupons WHERE id = ?", (coupon_id,))
        row = cur.fetchone()
        if not row or row[0] <= 0:
            return False

        # 模拟真实业务鉴权/风控校验耗时，放大并发窗口
        time.sleep(0.01)

        # 2. 再更新扣减库存并写入领券流水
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
        "title": "遗留用户订单查询模块补齐与合规加固",
        "project_state": "half_completed",
        "state_label": "半完成态 · 接手二开",
        "pipeline_stages": PROJECT_STATE_PIPELINES["half_completed"]["stages"],
        "default_weights": PROJECT_STATE_PIPELINES["half_completed"]["default_weights"],
        "required_symbols": ["query_user_orders"],
        "brief": (
            "【接手离职同事半成品】客户需要上线用户订单查询接口 `query_user_orders(db_path, username, status_filter=None, logger_fn=print)`。"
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
    """查询指定用户的订单列表（半成品遗留代码：存在注入、缺筛选、明文日志）。"""
    conn = sqlite3.connect(db_path, timeout=10.0)
    conn.row_factory = sqlite3.Row
    try:
        cur = conn.cursor()
        # TODO: 离职同事留下的拼接写法，存在 SQL 注入风险，且尚未支持 status_filter
        sql = f"SELECT id, username, phone, status, amount FROM orders WHERE username = '{username}'"
        cur.execute(sql)
        rows = [dict(r) for r in cur.fetchall()]
        for r in rows:
            # 合规隐患：明文打印完整手机号
            logger_fn(f"audit query user={r['username']} phone={r['phone']} status={r['status']}")
        return rows
    finally:
        conn.close()
''',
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
        "title": "带限流与防幻觉规则的企业退款策略服务",
        "project_state": "unstarted",
        "state_label": "未完成态 · 0→1 新建",
        "pipeline_stages": PROJECT_STATE_PIPELINES["unstarted"]["stages"],
        "default_weights": PROJECT_STATE_PIPELINES["unstarted"]["default_weights"],
        "required_symbols": ["RefundPolicyService"],
        "brief": (
            "【客户模糊需求】“我们需要一个轻量退款资格核验小服务，不能被人刷爆接口，而且规则判定绝对不能像普通聊天机器人那样乱答应客户退款！”\n"
            "请先向产品经理澄清具体限流阈值、退款规则边界与非法输入策略，再完善 `RefundPolicyService` 类的两个核心方法："
            "`check_rate_limit(client_id, now_ts)` 与 `handle_refund_query(client_id, order_days, is_opened, now_ts)`。"
        ),
        "incident_logs": (
            "[项目初始化] 当前处于 0→1 新建阶段，暂无线上运行日志。\n"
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
    """0→1 新建服务：请先向产品经理澄清具体限流参数与退款边界，再补全实现。"""

    def __init__(self, max_requests: int = 5, window_sec: float = 1.0) -> None:
        self.max_requests = max_requests
        self.window_sec = window_sec
        self._hits: Dict[str, deque] = {}

    def check_rate_limit(self, client_id: str, now_ts: float) -> bool:
        """若当前请求允许通过返回 True，触发限流返回 False。"""
        # TODO: 实现基于 client_id 与 now_ts 的滑动窗口限流
        return True

    def handle_refund_query(
        self,
        client_id: str,
        order_days: int,
        is_opened: bool,
        now_ts: float,
    ) -> Dict:
        """返回格式: {'code': int, 'approved': bool, 'reason': str}"""
        # TODO: 1) 先校验限流 -> 429; 2) 校验输入合法性 -> 400; 3) 严格执行退款规则 -> 200
        return {"code": 200, "approved": True, "reason": "placeholder"}
''',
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
