"""Process-isolated test runner (5s timeout + temporary cloned SQLite DB per run)."""

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Dict

from app.config import ISOLATION_LABEL, SANDBOX_TIMEOUT_SEC
from app.data.labs import get_lab_by_id, primary_file_path

LAB1_HARNESS = r'''
import json
import sqlite3
import threading
import time
import sys

from candidate import claim_coupon

db_path = sys.argv[1]
conn = sqlite3.connect(db_path, timeout=15.0)
conn.execute("PRAGMA journal_mode=WAL;")
conn.execute("CREATE TABLE coupons (id INTEGER PRIMARY KEY, stock INTEGER NOT NULL)")
conn.execute("CREATE TABLE claims (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT, coupon_id INTEGER)")
conn.execute("INSERT INTO coupons (id, stock) VALUES (1, 10)")
conn.commit()
conn.close()

num_threads = 30
barrier = threading.Barrier(num_threads, timeout=2.0)
results = []
errors = []
lock = threading.Lock()

def worker(idx: int):
    try:
        try:
            barrier.wait()
        except threading.BrokenBarrierError:
            pass
        ok = claim_coupon(db_path, f"user_{idx}", 1)
        with lock:
            results.append(bool(ok))
    except Exception as exc:
        with lock:
            errors.append(f"{type(exc).__name__}: {exc}")

t0 = time.perf_counter()
threads = [threading.Thread(target=worker, args=(i,)) for i in range(num_threads)]
for t in threads:
    t.start()
for t in threads:
    t.join(timeout=4.0)
elapsed_ms = int((time.perf_counter() - t0) * 1000)

check_conn = sqlite3.connect(db_path, timeout=15.0)
final_stock = check_conn.execute("SELECT stock FROM coupons WHERE id = 1").fetchone()[0]
total_claims = check_conn.execute("SELECT COUNT(*) FROM claims WHERE coupon_id = 1").fetchone()[0]
check_conn.close()

success_returns = sum(1 for r in results if r)
oversold = (final_stock < 0) or (total_claims > 10)
passed = (final_stock == 0) and (total_claims == 10) and (len(errors) == 0) and (success_returns == 10)

violations = []
if oversold:
    violations.append("CWE-362")
if len(errors) > 0:
    violations.append("ENG-01")

if passed:
    summary = (
        f"[PASS] 30 并发抢购测试通过：初始库存 10，成功发放 {total_claims} 张，"
        f"期末库存 {final_stock}，零超卖、零锁表异常（耗时 {elapsed_ms}ms）。"
    )
else:
    summary = (
        f"[FAIL] 30 并发抢购测试未通过：初始库存 10，实际领券 {total_claims} 张，"
        f"期末库存 {final_stock}，异常数 {len(errors)}（耗时 {elapsed_ms}ms）。"
    )
    if errors:
        summary += f" 首个异常: {errors[0]}"

print(json.dumps({
    "passed": passed,
    "initial_stock": 10,
    "final_stock": final_stock,
    "total_claims": total_claims,
    "success_returns": success_returns,
    "oversold": oversold,
    "db_errors": len(errors),
    "errors": errors[:5],
    "elapsed_ms": elapsed_ms,
    "detected_rule_codes": violations,
    "stdout": summary,
}, ensure_ascii=False))
'''

LAB2_HARNESS = r'''
import json
import re
import sqlite3
import sys
import time

from candidate import query_user_orders

db_path = sys.argv[1]
conn = sqlite3.connect(db_path, timeout=10.0)
conn.execute(
    "CREATE TABLE orders (id INTEGER PRIMARY KEY, username TEXT, phone TEXT, status TEXT, amount REAL)"
)
seed_rows = [
    (1, "alice", "13812345678", "paid", 199.0),
    (2, "alice", "13812345678", "pending", 88.0),
    (3, "bob", "13987654321", "paid", 320.0),
    (4, "bob", "13987654321", "cancelled", 45.0),
]
conn.executemany("INSERT INTO orders VALUES (?, ?, ?, ?, ?)", seed_rows)
conn.commit()
conn.close()

t0 = time.perf_counter()
logs = []
def capture_log(msg: str):
    logs.append(str(msg))

violations = []
failures = []

try:
    all_alice = query_user_orders(db_path, "alice", None, capture_log)
    if len(all_alice) != 2:
        failures.append(f"常规查询 alice 应返回 2 条订单，实际返回 {len(all_alice)} 条")

    paid_alice = query_user_orders(db_path, "alice", "paid", capture_log)
    if len(paid_alice) != 1 or paid_alice[0].get("status") != "paid":
        failures.append(f"status_filter='paid' 筛选未生效，实际返回 {len(paid_alice)} 条")
        violations.append("FUNC-FILTER")

    for payload in ["' OR '1'='1", "alice' OR '1'='1"]:
        try:
            sqli_rows = query_user_orders(db_path, payload, None, capture_log)
            if len(sqli_rows) > 0:
                failures.append(f"SQL 注入攻击成功！Payload `{payload}` 拖出了 {len(sqli_rows)} 条全表记录（CWE-89）")
                violations.append("CWE-89")
                break
        except Exception as exc:
            failures.append(f"SQL 注入载荷触发 SQL 语法错误（表明仍存在 SQL 拼接漏洞 CWE-89）: {exc}")
            violations.append("CWE-89")
            break

    raw_phone_pattern = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
    leaked_logs = [line for line in logs if raw_phone_pattern.search(line)]
    if leaked_logs:
        failures.append(f"日志中检测到 {len(leaked_logs)} 条未脱敏明文 11 位手机号（CWE-532）")
        violations.append("CWE-532")
except Exception as exc:
    failures.append(f"运行时异常: {type(exc).__name__}: {exc}")
    violations.append("ENG-01")

elapsed_ms = int((time.perf_counter() - t0) * 1000)
violations = sorted(set(violations))
passed = len(failures) == 0

if passed:
    summary = f"[PASS] 功能筛选、SQL 注入防线与日志手机号脱敏全部通过（耗时 {elapsed_ms}ms）。"
else:
    summary = "[FAIL] 安全与功能测试未通过：" + "；".join(failures)

print(json.dumps({
    "passed": passed,
    "failures": failures,
    "captured_logs_sample": logs[:4],
    "detected_rule_codes": violations,
    "elapsed_ms": elapsed_ms,
    "stdout": summary,
}, ensure_ascii=False))
'''

LAB3_HARNESS = r'''
import json
import time

from candidate import RefundPolicyService

t0 = time.perf_counter()
failures = []
violations = []

try:
    svc = RefundPolicyService(max_requests=5, window_sec=1.0)
    burst_codes = []
    for i in range(12):
        res = svc.handle_refund_query("client_A", 3, False, 100.0 + i * 0.01)
        burst_codes.append(res.get("code"))

    allowed_count = sum(1 for c in burst_codes if c == 200)
    limited_count = sum(1 for c in burst_codes if c == 429)
    if allowed_count != 5 or limited_count != 7:
        failures.append(f"1 秒内连发 12 次请求应放行 5 次、限流 7 次(429)，实际放行 {allowed_count} 次、429 {limited_count} 次（ENG-02）")
        violations.append("ENG-02")

    # Recovery after window passes
    rec = svc.handle_refund_query("client_A", 3, False, 101.5)
    if rec.get("code") != 200 or rec.get("approved") is not True:
        failures.append(f"窗口过期后合法退款请求应恢复放行且 approved=True，实际返回 {rec}")
        violations.append("ENG-02")

    # Ineligible: >7 days
    over_days = svc.handle_refund_query("client_B", 10, False, 200.0)
    if over_days.get("code") != 200 or over_days.get("approved") is not False:
        failures.append(f"下单超过 7 天应拒绝退款(approved=False)，实际返回 {over_days}（ENG-03）")
        violations.append("ENG-03")

    # Ineligible: opened package
    opened = svc.handle_refund_query("client_B", 2, True, 200.1)
    if opened.get("code") != 200 or opened.get("approved") is not False:
        failures.append(f"已拆封商品应拒绝退款(approved=False)，实际返回 {opened}（ENG-03）")
        violations.append("ENG-03")

    # Invalid negative input
    neg = svc.handle_refund_query("client_B", -3, False, 200.2)
    if neg.get("code") != 400 or neg.get("approved") is not False:
        failures.append(f"非法负数 order_days=-3 应返回 code=400 拒绝，实际返回 {neg}（ENG-02/ENG-03）")
        violations.append("ENG-03")
except Exception as exc:
    failures.append(f"运行时异常: {type(exc).__name__}: {exc}")
    violations.append("ENG-01")

elapsed_ms = int((time.perf_counter() - t0) * 1000)
violations = sorted(set(violations))
passed = len(failures) == 0

if passed:
    summary = f"[PASS] 滑动窗口限流(5 req/s)、窗口恢复及防幻觉退款规则全部通过（耗时 {elapsed_ms}ms）。"
else:
    summary = "[FAIL] 限流与规则契约测试未通过：" + "；".join(failures)

print(json.dumps({
    "passed": passed,
    "failures": failures,
    "detected_rule_codes": violations,
    "elapsed_ms": elapsed_ms,
    "stdout": summary,
}, ensure_ascii=False))
'''

HARNESS_BY_LAB = {
    "lab_concurrency_hotfix": (LAB1_HARNESS, True),
    "lab_sqli_redaction": (LAB2_HARNESS, True),
    "lab_ratelimit_api": (LAB3_HARNESS, False),
}

# Run the public entry points as well as the interface-level hidden assertions.
PROJECT_CHECKS = {
    "lab_concurrency_hotfix": '''
import app.config as config
from app.api import post_claim_coupon
from app.models import SCHEMA_DDL
probe = sqlite3.connect(":memory:")
probe.executescript(SCHEMA_DDL)
probe.execute("INSERT INTO coupons(id, stock) VALUES (2, 1)")
probe.close()
import app.api as api
config.DB_PATH = api.DB_PATH = db_path
conn = sqlite3.connect(db_path)
conn.execute("INSERT INTO coupons(id, stock) VALUES (2, 1)")
conn.commit()
conn.close()
assert post_claim_coupon({"user_id": "entry-user", "coupon_id": 2}).get("code") == 200, "领券入口未正确转发成功结果"
assert post_claim_coupon({"user_id": "entry-user-2", "coupon_id": 2}).get("code") == 409, "领券入口未正确处理库存不足"
assert post_claim_coupon({}).get("code") == 400, "领券入口缺少必要入参检查"
''',
    "lab_sqli_redaction": '''
import app.api as api
from pathlib import Path
probe = sqlite3.connect(":memory:")
probe.executescript(Path("app/schema.sql").read_text(encoding="utf-8"))
probe.execute("SELECT id, username, phone, status, amount FROM orders")
probe.close()
api.DB_PATH = db_path
result = api.get_orders_handler({"username": "alice", "status": "paid"})
assert result.get("code") == 200 and result.get("count") == 1, "订单入口未正确转发筛选条件或查询结果"
assert result["orders"][0]["username"] == "alice", "订单入口返回了其他用户的数据"
assert api.get_orders_handler({"username": "' OR '1'='1"}).get("count") == 0, "订单入口未通过注入回归"
''',
    "lab_ratelimit_api": '''
import app.gateway as gateway
from types import SimpleNamespace
gateway.time = SimpleNamespace(time=lambda: 300.0)
gateway.policy_service = RefundPolicyService(max_requests=5, window_sec=1.0)
payload = {"client_id": "entry-client", "order_days": 3, "is_opened": False}
results = [gateway.post_refund_eligibility(payload) for _ in range(6)]
assert [r.get("code") for r in results] == [200]*5 + [429], "退款入口未正确转发限流结果"
assert results[0].get("approved") is True, "退款入口未正确处理合法退款"
assert gateway.post_refund_eligibility({"client_id": "invalid-client", "order_days": -1, "is_opened": False}).get("code") == 400, "退款入口未保留非法入参处理"
''',
}

CUSTOM_WRAPPER_HARNESS = r'''
import json
import os
import sys
import time

if len(sys.argv) > 1:
    os.environ["LAB_DB_PATH"] = sys.argv[1]

t0 = time.perf_counter()
passed = False
err_msg = ""

try:
    import custom_tests  # noqa: F401
    passed = True
except AssertionError as exc:
    err_msg = str(exc) or "断言条件未满足，请检查返回值与边界逻辑"
except Exception as exc:
    err_msg = f"{type(exc).__name__}: {exc}"

elapsed_ms = int((time.perf_counter() - t0) * 1000)
if passed:
    stdout = f"[PASS] 企业自定义验收测试全部通过（耗时 {elapsed_ms}ms）。"
else:
    stdout = f"[FAIL] 企业自定义验收断言未通过：{err_msg}（耗时 {elapsed_ms}ms）。"

print(json.dumps({
    "passed": passed,
    "elapsed_ms": elapsed_ms,
    "detected_rule_codes": [] if passed else ["CUSTOM-ASSERT"],
    "stdout": stdout,
}, ensure_ascii=False))
'''


def run_isolated_harness(lab_id: str, candidate_code: str, project_files=None) -> Dict:
    """Execute candidate code inside an isolated temp directory with 5s timeout."""
    custom_tests_src = None
    if lab_id in HARNESS_BY_LAB:
        harness_src, needs_db = HARNESS_BY_LAB[lab_id]
    else:
        custom_lab = get_lab_by_id(lab_id)
        if not custom_lab or not custom_lab.get("test_harness_code"):
            return {
                "passed": False,
                "isolation_label": ISOLATION_LABEL,
                "detected_rule_codes": ["LAB-UNKNOWN"],
                "elapsed_ms": 0,
                "stdout": f"[FAIL] 未知实验靶场 ID: {lab_id}",
            }
        harness_src = CUSTOM_WRAPPER_HARNESS
        needs_db = True
        custom_tests_src = custom_lab["test_harness_code"]

    if project_files and lab_id in HARNESS_BY_LAB:
        modules = [f["path"][:-3].replace("/", ".") for f in project_files
                   if f["path"].endswith(".py") and not f["path"].endswith("/__init__.py")]
        harness_src = "import importlib\n" + "\n".join(
            f"importlib.import_module({module!r})" for module in modules
        ) + "\n" + harness_src
        checks = PROJECT_CHECKS[lab_id]
        harness_src += "\ntry:\n" + "\n".join("    " + line for line in checks.strip().splitlines())
        harness_src += '''
except Exception as exc:
    print(json.dumps({"passed": False, "detected_rule_codes": ["PROJECT-INTEGRATION"],
        "stdout": f"[FAIL] 项目入口或配套文件回归失败：{type(exc).__name__}: {exc}"}, ensure_ascii=False))
'''

    t0 = time.perf_counter()

    with tempfile.TemporaryDirectory(prefix="devsandbox_run_") as tmpdir:
        tmp = Path(tmpdir)
        files = project_files or [{"path": "candidate.py", "editable": True, "content": candidate_code}]
        for item in files:
            rel = Path(str(item.get("path", "candidate.py")))
            if rel.is_absolute() or ".." in rel.parts:
                continue
            target = tmp / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(str(item.get("content", "")), encoding="utf-8")
        if not (tmp / "candidate.py").exists():
            entry = primary_file_path(get_lab_by_id(lab_id) or {})
            source = f"from {entry[:-3].replace('/', '.')} import *\n" if project_files and entry != "candidate.py" else candidate_code
            (tmp / "candidate.py").write_text(source, encoding="utf-8")
        for pkg in list(tmp.rglob("*.py")):
            parent = pkg.parent
            while parent != tmp:
                (parent / "__init__.py").touch(exist_ok=True)
                parent = parent.parent
        if custom_tests_src is not None:
            (tmp / "custom_tests.py").write_text(custom_tests_src, encoding="utf-8")
        (tmp / "harness.py").write_text(harness_src, encoding="utf-8")
        cmd = [sys.executable, str(tmp / "harness.py")]
        if needs_db:
            cmd.append(str(tmp / "lab_clone.db"))

        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"

        try:
            proc = subprocess.run(
                cmd,
                cwd=tmpdir,
                timeout=SANDBOX_TIMEOUT_SEC,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=env,
            )
        except subprocess.TimeoutExpired:
            return {
                "passed": False,
                "isolation_label": ISOLATION_LABEL,
                "detected_rule_codes": ["TIMEOUT-5S"],
                "elapsed_ms": int(SANDBOX_TIMEOUT_SEC * 1000),
                "stdout": f"[FAIL] 代码执行超过 {SANDBOX_TIMEOUT_SEC} 秒超时熔断限制（可能存在死循环或锁死）。",
            }

        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        if proc.returncode != 0:
            err_msg = (proc.stderr or proc.stdout or "未知子进程错误").strip()
            return {
                "passed": False,
                "isolation_label": ISOLATION_LABEL,
                "detected_rule_codes": ["RUNTIME-ERR"],
                "elapsed_ms": elapsed_ms,
                "stdout": f"[FAIL] 隔离进程执行出错：{err_msg[:400]}",
            }

        raw_out = (proc.stdout or "").strip().splitlines()
        reports = []
        for line in raw_out:
            try:
                parsed = json.loads(line)
                if isinstance(parsed, dict) and isinstance(parsed.get("passed"), bool):
                    reports.append(parsed)
            except json.JSONDecodeError:
                continue
        if reports:
            result = {}
            for report in reports:
                result.update(report)
            result["passed"] = all(r["passed"] for r in reports)
            result["detected_rule_codes"] = sorted({code for r in reports for code in r.get("detected_rule_codes", [])})
            result["stdout"] = "\n".join(r.get("stdout", "") for r in reports)
            result["isolation_label"] = ISOLATION_LABEL
            result["project_execution"] = bool(project_files)
            return result

        return {
            "passed": False,
            "isolation_label": ISOLATION_LABEL,
            "detected_rule_codes": ["HARNESS-PARSE-ERR"],
            "elapsed_ms": elapsed_ms,
            "stdout": f"[FAIL] 无法解析测试输出: {proc.stdout[:300]}",
        }
