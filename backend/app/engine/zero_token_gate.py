"""0-Token Gatekeeper: local AST syntax/security check + secret scan + signature check."""

import ast
import re
from typing import Dict, List, Optional

FORBIDDEN_MODULES = {"subprocess", "shutil", "socket", "ctypes", "http", "urllib", "requests", "ftplib", "pickle"}
FORBIDDEN_OS_ATTRS = {"system", "popen", "spawn", "exec", "execl", "execv", "remove", "unlink", "rmdir"}
FORBIDDEN_CALLS = {"eval", "exec", "__import__", "compile"}

SECRET_PATTERNS = [
    ("硬编码 API Key", re.compile(r"""['"]sk-[A-Za-z0-9_-]{8,}['"]""")),
    ("硬编码密码字面量", re.compile(r"""(?i)\b[a-z0-9_]*(?:password|passwd|db_pass|secret_key|api_key)\s*=\s*['"][^'"]{4,}['"]""")),
]

ESTIMATED_SAVED_TOKENS_PER_BLOCK = 2800


def run_zero_token_gate(code: str, required_symbols: Optional[List[str]] = None) -> Dict:
    """Validate syntax, AST safety, hardcoded secrets, and required symbols with 0 LLM tokens."""
    issues: List[Dict] = []
    lines = code.splitlines()

    if not code or not code.strip():
        issues.append(
            {
                "line": 1,
                "rule_code": "SYNTAX-00",
                "severity": "redline",
                "title": "提交代码为空",
                "plain_explanation": "请先在左侧编辑器编写或修改代码后再提交验证。",
            }
        )
        return {"passed": False, "issues": issues, "estimated_saved_tokens": ESTIMATED_SAVED_TOKENS_PER_BLOCK}

    # 1. Regex hardcoded secret scan (CWE-798)
    for idx, raw_line in enumerate(lines, start=1):
        stripped = raw_line.strip()
        if stripped.startswith("#"):
            continue
        for label, pattern in SECRET_PATTERNS:
            if pattern.search(raw_line):
                issues.append(
                    {
                        "line": idx,
                        "rule_code": "CWE-798",
                        "severity": "redline",
                        "title": f"检测到{label}",
                        "plain_explanation": "禁止在代码中硬编码密钥或密码字面量，请改用环境变量或删除测试调试密钥。",
                    }
                )

    # 2. AST parse check
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        issues.append(
            {
                "line": exc.lineno or 1,
                "rule_code": "SYNTAX-01",
                "severity": "redline",
                "title": f"Python 语法错误：{exc.msg}",
                "plain_explanation": f"第 {exc.lineno or 1} 行存在语法错误（{exc.msg}），本地 0 词元直接打回修复。",
            }
        )
        return {"passed": False, "issues": issues, "estimated_saved_tokens": ESTIMATED_SAVED_TOKENS_PER_BLOCK}

    # 3. AST security scan & symbol discovery
    defined_symbols = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            defined_symbols.add(node.name)

        elif isinstance(node, ast.Import):
            for alias in node.names:
                root_mod = alias.name.split(".")[0]
                if root_mod in FORBIDDEN_MODULES:
                    issues.append(
                        {
                            "line": node.lineno,
                            "rule_code": "SEC-AST-01",
                            "severity": "redline",
                            "title": f"禁止导入受限系统/网络模块 `{alias.name}`",
                            "plain_explanation": "实训靶场隔离运行环境禁止导入系统命令执行或网络外联模块。",
                        }
                    )

        elif isinstance(node, ast.ImportFrom):
            root_mod = (node.module or "").split(".")[0]
            if root_mod in FORBIDDEN_MODULES:
                issues.append(
                    {
                        "line": node.lineno,
                        "rule_code": "SEC-AST-01",
                        "severity": "redline",
                        "title": f"禁止从受限模块 `{node.module}` 导入",
                        "plain_explanation": "实训靶场隔离运行环境禁止导入系统命令执行或网络外联模块。",
                    }
                )

        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_CALLS:
                issues.append(
                    {
                        "line": node.lineno,
                        "rule_code": "SEC-AST-02",
                        "severity": "redline",
                        "title": f"禁止调用危险动态执行函数 `{node.func.id}()`",
                        "plain_explanation": "禁止使用 eval/exec/__import__/compile 等高危动态代码执行接口。",
                    }
                )
            elif isinstance(node.func, ast.Attribute):
                if (
                    isinstance(node.func.value, ast.Name)
                    and node.func.value.id == "os"
                    and node.func.attr in FORBIDDEN_OS_ATTRS
                ):
                    issues.append(
                        {
                            "line": node.lineno,
                            "rule_code": "SEC-AST-03",
                            "severity": "redline",
                            "title": f"禁止调用危险系统方法 `os.{node.func.attr}()`",
                            "plain_explanation": "禁止通过 os 模块执行外部命令或破坏文件系统。",
                        }
                    )

    # 4. Required function / class symbol check
    if required_symbols:
        for sym in required_symbols:
            if sym not in defined_symbols:
                issues.append(
                    {
                        "line": 1,
                        "rule_code": "CONTRACT-01",
                        "severity": "redline",
                        "title": f"缺少必要接口定义 `{sym}`",
                        "plain_explanation": f"企业契约要求保留并实现 `{sym}` 接口，请勿修改函数/类名。",
                    }
                )

    passed = len(issues) == 0
    return {
        "passed": passed,
        "issues": issues,
        "estimated_saved_tokens": 0 if passed else ESTIMATED_SAVED_TOKENS_PER_BLOCK,
    }
