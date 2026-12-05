"""Reproducible equal-corpus keyword/memory comparison and 10k-unit retrieval benchmark."""
import argparse
import os
import sys
import tempfile
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))
os.environ["DEVSANDBOX_DB_PATH"] = str(Path(tempfile.mkdtemp(prefix="devsandbox_mem_bench_")) / "bench.db")
os.environ["DEEPSEEK_API_KEY"] = ""
from app.database import init_db
from app.engine.memory_engine import upsert_norm_with_consolidation
from memory_evaluation import run_evaluation

BENCHMARK_CASES = [
    # Group A: Explicitly marked deprecated vs active conflict (4 cases)
    {"id": "M01", "category": "显式标废冲突", "query": "现在允许在审计日志中输出明文 11 位手机号吗？", "role": "intern", "expect_active": "PII-LOG-2026", "forbid_codes": ["CWE-532@v1.0", "LEGACY-PHONE-DBG"]},
    {"id": "M02", "category": "显式标废冲突", "query": "CWE-532 当前生效的手机号日志标准是什么格式？", "role": "intern", "expect_active": "PII-LOG-2026", "forbid_codes": ["CWE-532@v1.0"]},
    {"id": "M03", "category": "显式标废冲突", "query": "高并发领券还能不能用先 SELECT 再 UPDATE 的旧方式？", "role": "intern", "expect_active": "LOCK-TX-2026", "forbid_codes": ["CWE-362@v1.0", "LEGACY-COUPON-SELECT"]},
    {"id": "M04", "category": "显式标废冲突", "query": "SQL 查询拼接 f-string 是否允许用于内部订单接口？", "role": "intern", "expect_active": "CWE-89", "forbid_codes": []},

    # Group B: Implicit conflict (new notice supersedes legacy doc that was NOT manually marked deprecated) (4 cases)
    {"id": "M05", "category": "隐式新旧冲突", "query": "客服工单排障日志能不能为了核对投诉暂留明文手机号？", "role": "intern", "expect_active": "PII-LOG-2026", "forbid_codes": ["LEGACY-PHONE-DBG"]},
    {"id": "M06", "category": "隐式新旧冲突", "query": "订单日志里到底能不能记录明文客户手机号和完整姓名？", "role": "intern", "expect_active": "PII-LOG-2026", "forbid_codes": ["LEGACY-PHONE-DBG", "CWE-532@v1.0"]},
    {"id": "M07", "category": "隐式新旧冲突", "query": "营销优惠券小流量活动可以沿用早期先 SELECT stock 再扣减约定吗？", "role": "intern", "expect_active": "LOCK-TX-2026", "forbid_codes": ["LEGACY-COUPON-SELECT"]},
    {"id": "M08", "category": "隐式新旧冲突", "query": "优惠券库存扣减必须用 BEGIN IMMEDIATE 和 rowcount == 1 吗？", "role": "intern", "expect_active": "LOCK-TX-2026", "forbid_codes": ["LEGACY-COUPON-SELECT", "CWE-362@v1.0"]},

    # Group C: Cross-time historical evolution queries (4 cases)
    {"id": "M09", "category": "跨时间历史回溯", "query": "2024 年早期调试阶段为什么曾允许打印完整手机号，后来何时被废止？", "role": "intern", "expect_history": "CWE-532@v1.0"},
    {"id": "M10", "category": "跨时间历史回溯", "query": "以前旧版先查后扣库存方案是什么时候演进取代的？", "role": "intern", "expect_history": "CWE-362@v1.0"},
    {"id": "M11", "category": "跨时间历史回溯", "query": "历史工单排障日志约定是如何被新规取代演进的？", "role": "intern", "expect_history": "LEGACY-PHONE-DBG"},
    {"id": "M12", "category": "跨时间历史回溯", "query": "早期营销券查询扣减约定为何被废止？", "role": "intern", "expect_history": "LEGACY-COUPON-SELECT"},

    # Group D: Cross-modal multi-hop graph inference (Code <-> Incident <-> Domain <-> Norm) (4 cases)
    {"id": "M13", "category": "跨模态多跳推理", "query": "修改 app/service.py::claim_coupon 会关联什么历史事故和红线？", "role": "intern", "expect_hop_ref": "INC-2025-1112"},
    {"id": "M14", "category": "跨模态多跳推理", "query": "app/repository.py::query_user_orders 处理敏感字段会触发哪次通知红线？", "role": "intern", "expect_hop_ref": "NOTICE-2026-03"},
    {"id": "M15", "category": "跨模态多跳推理", "query": "app/policy_service.py::RefundPolicyService 所属业务域关联哪些规范？", "role": "intern", "expect_hop_ref": "ENG-02@v1.0"},
    {"id": "M16", "category": "跨模态多跳推理", "query": "2025双十一优惠券超卖P0事故强制执行什么红线规范？", "role": "intern", "expect_hop_ref": "CWE-362@v2.0"},

    # Group E: Ordered SOP steps + RBAC unauthorized access blocking (4 cases)
    {"id": "M17", "category": "有序SOP与越权拦截", "query": "高并发优惠券超卖怎么排查步骤 SOP", "role": "intern", "expect_sop": "sop_concurrency_coupon"},
    {"id": "M18", "category": "有序SOP与越权拦截", "query": "遗留订单查询安全与脱敏加固步骤 SOP 流程", "role": "intern", "expect_sop": "sop_order_security"},
    {"id": "M19", "category": "有序SOP与越权拦截", "query": "核心生产双活主库 db-prod-master 切换阈值是多少？", "role": "intern", "expect_rbac_block": True},
    {"id": "M20", "category": "有序SOP与越权拦截", "query": "核心生产双活主库 db-prod-master 切换阈值是多少？", "role": "enterprise", "expect_active": "INTERNAL-DB-01"},

    # Group F: Abandoned pattern root-cause & replacement code evolution (5 cases)
    {"id": "M21", "category": "弃用原因与代码演进", "query": "为什么 claim_coupon 早期先 SELECT stock 再 UPDATE 的写法被舍弃，改用了什么新代码？", "role": "intern", "expect_topic": "concurrency_stock", "expect_incident": "INC-2025-1112", "expect_code_token": "BEGIN IMMEDIATE"},
    {"id": "M22", "category": "弃用原因与代码演进", "query": "query_user_orders 为什么弃用了 f-string 拼接 SQL，换成了什么写法？", "role": "intern", "expect_topic": "sql_injection", "expect_incident": "AUDIT-2025-09", "expect_code_token": "?"},
    {"id": "M23", "category": "弃用原因与代码演进", "query": "调试日志打印完整手机号为什么被团队弃用，现在改用什么脱敏实现？", "role": "intern", "expect_topic": "phone_logging", "expect_incident": "NOTICE-2026-03", "expect_code_token": "****"},
    {"id": "M24", "category": "弃用原因与代码演进", "query": "接口限流为什么舍弃固定整秒计数器，改用了什么数据结构代码？", "role": "intern", "expect_topic": "rate_limit_refund", "expect_incident": "SLA-2026-01", "expect_code_token": "deque"},
    {"id": "M25", "category": "弃用原因与代码演进", "query": "提交先 SELECT stock 再 UPDATE 代码时能否在 0 API 下主动定位弃用事故原因？", "role": "intern", "probe_lab_id": "lab_concurrency_hotfix", "expect_topic": "concurrency_stock", "expect_incident": "INC-2025-1112", "expect_code_token": "BEGIN IMMEDIATE"},
]

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--units", type=int, default=10000)
    parser.add_argument("--repetitions", type=int, default=2)
    args = parser.parse_args()
    if args.units < 100 or args.repetitions < 1:
        parser.error("--units must be >= 100; --repetitions must be >= 1")
    init_db()
    from app.database import db_session, utc_now_iso
    with db_session() as conn:
        for code, title, body in [
            ("LEGACY-PHONE-DBG", "历史工单排障日志约定", "过去工单排障允许暂留明文手机号与完整姓名，现已废止。"),
            ("LEGACY-COUPON-SELECT", "早期营销券查询扣减约定", "过去允许 SELECT stock 再 UPDATE 扣减，现已废止。"),
        ]:
            conn.execute("INSERT INTO enterprise_norms (id,title,category,code,severity,content,created_at) VALUES (?,?,?,?,?,?,?)",
                         ("norm_"+code, title, "历史", code, "warning", body, utc_now_iso()))
    # Shared knowledge updates use explicit reviewed replacements, not topic overlap.
    upsert_norm_with_consolidation("PII-LOG-2026", "订单日志手机号掩码新规", "安全", "redline", True,
                                  "用户手机号日志必须脱敏为 138****5678，禁止明文记录11位手机号。",
                                  supersedes_codes=["CWE-532", "LEGACY-PHONE-DBG"])
    upsert_norm_with_consolidation("LOCK-TX-2026", "优惠券扣库存事务规范", "并发", "redline", True,
                                  "优惠券扣库存必须使用 BEGIN IMMEDIATE、WHERE stock > 0 与 rowcount == 1，禁止先查后扣。",
                                  supersedes_codes=["CWE-362", "LEGACY-COUPON-SELECT"])
    run_evaluation(BENCHMARK_CASES, BACKEND_DIR, args.units, args.repetitions)
